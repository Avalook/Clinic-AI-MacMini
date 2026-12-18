-- Đổi tên dịch vụ, giữ tên cũ + mô tả (Tuyền 18/12/2026).
--
-- Mã dịch vụ (`service_code`) là khoá, KHÔNG đổi; tên chỉ là nhãn. Đổi tên trên
-- màn Bảng giá → tên trước dồn vào `ten_cu` (nhiều tên nối bằng "; ") để nhân viên
-- tìm bằng tên cũ vẫn ra. Chỉ định / hoá đơn đã lập giữ tên đã chụp — không sửa.
--
--   1. `service_price.ten_cu`, `service_price.mo_ta` (ghi chú tự do).
--   2. `danh_muc_dich_vu(clinic)` trả thêm hai cột (đổi kiểu trả về → DROP rồi tạo).
--   3. Đồng bộ danh mục từ tệp phòng khám: ghép thêm theo tên cũ; dòng đã đổi tên
--      giữ tên mới (trước đây ghép theo TÊN rồi ghi đè `name` → đổi tên xong chạy
--      đồng bộ là mất tên mới, hoặc sinh dòng trùng nếu không có mã KiotViet).

-- ── 1. Cột ───────────────────────────────────────────────────────────────────
ALTER TABLE public.service_price
    ADD COLUMN IF NOT EXISTS ten_cu text,
    ADD COLUMN IF NOT EXISTS mo_ta text;

ALTER TABLE public.service_price
    DROP CONSTRAINT IF EXISTS service_price_ten_cu_dai,
    ADD CONSTRAINT service_price_ten_cu_dai
        CHECK (ten_cu IS NULL OR char_length(ten_cu) BETWEEN 1 AND 500),
    DROP CONSTRAINT IF EXISTS service_price_mo_ta_dai,
    ADD CONSTRAINT service_price_mo_ta_dai
        CHECK (mo_ta IS NULL OR char_length(mo_ta) BETWEEN 1 AND 2000);

COMMENT ON COLUMN public.service_price.ten_cu IS
'Các tên trước đây của dịch vụ, nối bằng "; " — tự điền khi đổi tên trên Bảng giá, sửa tay được. Chỉ để tìm và hiện "trước đây: …"; khoá là service_code.';
COMMENT ON COLUMN public.service_price.mo_ta IS
'Mô tả / ghi chú tự do của dịch vụ (Bảng giá dịch vụ & phòng).';

-- ── 2. Một chỗ đọc danh mục: thêm tên cũ + mô tả ─────────────────────────────
DROP FUNCTION IF EXISTS public.danh_muc_dich_vu(uuid);

CREATE FUNCTION public.danh_muc_dich_vu(p_clinic_id uuid)
RETURNS TABLE (
    id uuid, service_code text, name text, nhom text, unit_price numeric,
    active boolean, billing_owner text, billing_owner_chon_tay boolean,
    node_code text, ten_nhom_viec text, ma_kiotviet text, gia_tam boolean,
    la_phi_kham boolean, can_phong boolean, gan_rieng boolean, phong jsonb,
    chua_co_phong boolean, ten_cu text, mo_ta text)
LANGUAGE sql
STABLE
AS $fn$
    SELECT sp.id, sp.service_code, sp.name, sp.category, sp.unit_price,
           sp.active, sp.billing_owner, sp.billing_owner_chon_tay,
           sp.node_code, n.name, sp.ma_kiotviet, sp.gia_tam,
           pk.la, cp.can,
           EXISTS (SELECT 1 FROM public.clinic_room_service s
                    WHERE s.clinic_id = sp.clinic_id
                      AND s.service_code = sp.service_code),
           coalesce((
               SELECT jsonb_agg(jsonb_build_object(
                          'id', r.id, 'ten', coalesce(r.name, r.code),
                          'doi_tac', r.la_doi_tac) ORDER BY r.sort, r.code)
                 FROM public.clinic_room r
                WHERE r.clinic_id = sp.clinic_id AND r.is_active
                  AND public.phong_lam_duoc(r.clinic_id, r.id, sp.node_code,
                                            sp.service_code)), '[]'::jsonb),
           sp.active AND cp.can AND NOT EXISTS (
               SELECT 1 FROM public.clinic_room r
                WHERE r.clinic_id = sp.clinic_id AND r.is_active
                  AND NOT r.la_doi_tac
                  AND public.phong_lam_duoc(r.clinic_id, r.id, sp.node_code,
                                            sp.service_code)),
           sp.ten_cu, sp.mo_ta
      FROM public.service_price sp
      LEFT JOIN public.node_definition n
        ON n.clinic_id = sp.clinic_id AND n.code = sp.node_code
     CROSS JOIN LATERAL (
         SELECT sp.node_code IS NULL AND (
                    coalesce(sp.category, '') LIKE 'Phí khám%'
                    OR coalesce(sp.category, '') LIKE 'Tiền khám%'
                    OR sp.service_code LIKE 'KHAM\_%'
                    OR EXISTS (SELECT 1 FROM public.loai_kham_phi l
                                WHERE l.service_price_id = sp.id)) AS la) pk
     CROSS JOIN LATERAL (
         SELECT NOT (sp.doi_tac_lay_mau OR coalesce(n.lam_ben_ngoai, false))
                AS can) cp
     WHERE sp.clinic_id = p_clinic_id AND sp."group" = 'dich_vu'
$fn$;

COMMENT ON FUNCTION public.danh_muc_dich_vu(uuid) IS
'Danh mục dịch vụ + phòng làm được (01/10/2026; 02/10: phí khám cũng cần phòng, chỉ định được; 18/12: thêm ten_cu, mo_ta): la_phi_kham chỉ là NHÃN (phí khám chưa nhóm việc), không lọc. MỘT chỗ cho danh mục chỉ định, Bảng giá dịch vụ & phòng, cảnh báo trang chủ.';

-- ── 3. Đồng bộ danh mục: ghép theo tên cũ, không ghi đè tên đã đổi ─────────
CREATE OR REPLACE FUNCTION public.ghep_danh_muc_dich_vu(p_nguon text)
RETURNS TABLE (clinic_id uuid, thu_tu integer, service_price_id uuid)
LANGUAGE sql
STABLE
AS $fn$
    SELECT DISTINCT ON (sp.clinic_id, x.thu_tu)
           sp.clinic_id, x.thu_tu, sp.id
      FROM public.danh_muc_dich_vu_nguon x
      JOIN public.service_price sp
        ON sp."group" = 'dich_vu'
       AND ((x.ma_kiotviet IS NOT NULL AND sp.ma_kiotviet = x.ma_kiotviet)
            OR public.khoa_ten_dich_vu(sp.name) = public.khoa_ten_dich_vu(x.ten)
            -- Dòng đã đổi tên trên màn: tên trong tệp là một trong các TÊN CŨ.
            OR public.khoa_ten_dich_vu(x.ten) = ANY (
                   SELECT public.khoa_ten_dich_vu(t)
                     FROM unnest(string_to_array(sp.ten_cu, ';')) AS t))
     WHERE x.nguon = p_nguon
     ORDER BY sp.clinic_id, x.thu_tu,
              (x.ma_kiotviet IS NOT NULL AND sp.ma_kiotviet = x.ma_kiotviet) DESC,
              sp.active DESC, (sp.ma_kiotviet IS NOT NULL) DESC, sp.service_code
$fn$;

CREATE OR REPLACE FUNCTION public.dong_bo_danh_muc_dich_vu(
    p_nguon text DEFAULT 'kiot_0110')
RETURNS TABLE (sua integer, them integer, tat integer, gan_thu_thuat integer)
LANGUAGE plpgsql
SET search_path TO 'pg_catalog', 'public'
AS $fn$
DECLARE
    n_sua integer := 0;
    n_them integer := 0;
    n_tat integer := 0;
    n_tt integer := 0;
    n integer := 0;
BEGIN
    -- 4a. Dòng đã có: tên, nhóm, đang bán, bên thu, giá, nhóm việc còn trống.
    WITH g AS (SELECT * FROM public.ghep_danh_muc_dich_vu(p_nguon)),
    moi AS (
        SELECT sp.id, x.ten, x.nhom, x.gia,
               CASE WHEN x.nhom = 'XN thu hộ' AND NOT sp.billing_owner_chon_tay
                    THEN 'EXTERNAL_PARTNER' ELSE sp.billing_owner END AS ben,
               (x.nhom = 'XN thu hộ' AND NOT sp.billing_owner_chon_tay)
                   OR sp.billing_owner_chon_tay AS chon_tay,
               coalesce(sp.node_code,
                        (SELECT n.code FROM public.node_definition n
                          WHERE n.clinic_id = sp.clinic_id AND n.is_active
                            AND n.code = public.nhom_viec_theo_nhom_hang(x.nhom)))
                   AS node
          FROM g
          JOIN public.danh_muc_dich_vu_nguon x
            ON x.nguon = p_nguon AND x.thu_tu = g.thu_tu
          JOIN public.service_price sp ON sp.id = g.service_price_id
    ),
    dich AS (
        SELECT m.*,
               CASE WHEN m.gia > 0 THEN m.gia
                    WHEN m.ben = 'EXTERNAL_PARTNER' THEN m.gia
                    ELSE NULL END AS gia_nap
          FROM moi m
    ),
    sua AS (
        UPDATE public.service_price sp
           -- Đã đổi tên trên màn (có tên cũ) → giữ tên phòng khám đặt.
           SET name = CASE WHEN sp.ten_cu IS NULL THEN d.ten ELSE sp.name END,
               category = d.nhom,
               active = true,
               billing_owner = d.ben,
               billing_owner_chon_tay = d.chon_tay,
               unit_price = coalesce(d.gia_nap, sp.unit_price),
               gia_tam = CASE WHEN d.gia_nap IS NOT NULL THEN false
                              ELSE sp.gia_tam END,
               node_code = d.node,
               updated_at = now()
          FROM dich d
         WHERE sp.id = d.id
           AND (sp.name, sp.category, sp.active, sp.billing_owner,
                sp.billing_owner_chon_tay, sp.unit_price, sp.gia_tam,
                sp.node_code)
               IS DISTINCT FROM
               (CASE WHEN sp.ten_cu IS NULL THEN d.ten ELSE sp.name END,
                d.nhom, true, d.ben, d.chon_tay,
                coalesce(d.gia_nap, sp.unit_price),
                CASE WHEN d.gia_nap IS NOT NULL THEN false ELSE sp.gia_tam END,
                d.node)
        RETURNING 1
    )
    SELECT count(*) INTO n_sua FROM sua;

    -- 4b. Thiếu dòng (trừ Phí khám) → thêm. Chỉ phòng khám đã có bảng giá dịch vụ.
    WITH thieu AS (
        SELECT c.id AS clinic_id, x.*
          FROM public.clinic c
         CROSS JOIN public.danh_muc_dich_vu_nguon x
         WHERE x.nguon = p_nguon AND x.nhom <> 'Phí khám'
           AND EXISTS (SELECT 1 FROM public.service_price p
                        WHERE p.clinic_id = c.id AND p."group" = 'dich_vu')
           AND NOT EXISTS (SELECT 1 FROM public.ghep_danh_muc_dich_vu(p_nguon) g
                            WHERE g.clinic_id = c.id AND g.thu_tu = x.thu_tu)
    ),
    them AS (
        INSERT INTO public.service_price
            (clinic_id, service_code, name, "group", unit_price, active,
             category, node_code, billing_owner, billing_owner_chon_tay)
        SELECT t.clinic_id,
               'DV_' || upper(substr(md5(public.khoa_ten_dich_vu(t.ten)), 1, 10)),
               t.ten, 'dich_vu',
               CASE WHEN t.gia > 0 OR t.nhom = 'XN thu hộ' THEN t.gia END,
               true, t.nhom, n.code,
               CASE WHEN t.nhom = 'XN thu hộ' OR coalesce(n.lam_ben_ngoai, false)
                    THEN 'EXTERNAL_PARTNER' ELSE 'CLINIC' END,
               t.nhom = 'XN thu hộ'
          FROM thieu t
          LEFT JOIN public.node_definition n
            ON n.clinic_id = t.clinic_id AND n.is_active
           AND n.code = public.nhom_viec_theo_nhom_hang(t.nhom)
        ON CONFLICT (clinic_id, "group", service_code) DO NOTHING
        RETURNING 1
    )
    SELECT count(*) INTO n_them FROM them;

    -- 4c. Dịch vụ đang bán ngoài Excel: chỉ gắn NHÓM cho gọn (không đổi giá /
    -- bên thu / phòng). Xét nghiệm nam khoa theo bên thu đang có.
    UPDATE public.service_price sp
       SET category = coalesce(v.nhom, CASE WHEN sp.billing_owner = 'EXTERNAL_PARTNER'
                                            THEN 'XN thu hộ' ELSE 'Xét nghiệm' END),
           updated_at = now()
      FROM (VALUES
            ('CLS_SIEU_AM_3D_SAN_CHAU', 'Siêu âm'),
            ('CLS_GHE_DTT_DAU_CO', 'Dịch vụ khác'),
            ('CLS_GHE_DTT_YEU_CO', 'Dịch vụ khác'),
            ('CLS_BIOFEEDBACK_CO_BAN', 'Dịch vụ khác'),
            ('CLS_BIOFEEDBACK_NANG_CAO', 'Dịch vụ khác'),
            ('CLS_DFI', 'Xét nghiệm'),
            ('CLS_TINH_DICH_DO', 'Xét nghiệm'),
            ('CLS_XET_NGHIEM_MAU', NULL),
            ('CLS_CFTR', NULL),
            ('CLS_Y_MICRODELETION', NULL),
            ('CLS_KARYOTYPE', NULL),
            ('CLS_NUOC_TIEU_SAU_XUAT_TINH', NULL),
            ('CLS_XN_NOI_TIET_NAM', NULL),
            ('CLS_CHUP_MRI_VU', 'Chụp phim ngoài'),
            ('CLS_CHUP_VU_EP', 'Chụp phim ngoài'),
            ('CLS_CHUP_TU_CUNG_VOI_TRUNG', 'Chụp phim ngoài')
           ) AS v(ma, nhom)
     WHERE sp."group" = 'dich_vu' AND sp.service_code = v.ma
       AND sp.category IS DISTINCT FROM coalesce(v.nhom,
               CASE WHEN sp.billing_owner = 'EXTERNAL_PARTNER'
                    THEN 'XN thu hộ' ELSE 'Xét nghiệm' END)
       AND NOT EXISTS (SELECT 1 FROM public.ghep_danh_muc_dich_vu(p_nguon) g
                        WHERE g.service_price_id = sp.id);
    GET DIAGNOSTICS n = ROW_COUNT;
    n_sua := n_sua + n;

    -- 4d. Hai dòng TIÊU ĐỀ phiếu giấy cũ (không có trong Excel, đã ẩn khỏi danh
    -- mục chỉ định từ 27/09): tắt — không xoá; quản lý bật lại được ở Bảng giá.
    UPDATE public.service_price sp
       SET active = false, updated_at = now()
     WHERE sp."group" = 'dich_vu' AND sp.active
       AND sp.service_code IN ('CLS_XET_NGHIEM_DICH_AM_DAO', 'CLS_LASER')
       AND NOT EXISTS (SELECT 1 FROM public.ghep_danh_muc_dich_vu(p_nguon) g
                        WHERE g.service_price_id = sp.id);
    GET DIAGNOSTICS n_tat = ROW_COUNT;

    -- 4e. Loại khám Thủ thuật chọn được mọi dịch vụ nhóm "Thủ thuật".
    INSERT INTO public.loai_kham_phi
        (clinic_id, service_type_id, service_price_id, thu_tu)
    SELECT st.clinic_id, st.id, g.service_price_id,
           100 + x.thu_tu
      FROM public.ghep_danh_muc_dich_vu(p_nguon) g
      JOIN public.danh_muc_dich_vu_nguon x
        ON x.nguon = p_nguon AND x.thu_tu = g.thu_tu AND x.nhom = 'Thủ thuật'
      JOIN public.service_type st
        ON st.clinic_id = g.clinic_id AND st.code = 'THU_THUAT'
     WHERE NOT EXISTS (SELECT 1 FROM public.loai_kham_phi l
                        WHERE l.clinic_id = st.clinic_id
                          AND l.service_type_id = st.id
                          AND l.service_price_id = g.service_price_id)
    ON CONFLICT DO NOTHING;
    GET DIAGNOSTICS n_tt = ROW_COUNT;

    RETURN QUERY SELECT n_sua, n_them, n_tat, n_tt;
END
$fn$;
