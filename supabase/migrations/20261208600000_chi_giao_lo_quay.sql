-- Chỉ bán / giao lô ĐANG Ở QUẦY (Tuyền chốt 08/12/2026).
--
-- Bỏ luật 16/11 (migration 20261116150000): "quầy không đủ thì lần giao tự chọn lô
-- lấy phần còn lại ở KHO, dòng sổ mang reason 'Quầy không đủ — lấy từ kho'". Từ nay
-- kho còn thì người kho phải chuyển kho → quầy trước, quầy mới bán được. Máy chủ
-- (`thuoc.het_hang.chon_lo_giao`) đã thôi chọn lô KHO; gác này ép cùng luật ở
-- Postgres để không đường nào (code cũ, script) giao từ KHO được nữa.
--
-- Giữ nguyên mọi nhánh khác của 20261202150000:
--   * CHUYEN_VAO lô hết hạn ra quầy → từ chối;
--   * khách trả về đúng lô KHO đã giao (drug_return) → cho phép (lịch sử cũ);
--   * gán lô KHO cho nợ cũ đang mở (`thuoc_giao_no_mo`) → cho phép.
-- Dòng sổ cũ đã giao từ kho giữ nguyên (gác chỉ chạy khi GHI dòng mới).
--
-- Hoàn tác: chạy lại khối "3. Gác bán / giao từ KHO" của
-- 20261202150000_dong_no_cho_gan_lo.sql (đưa nhánh 'Quầy không đủ — lấy từ kho'
-- trở lại) — và trả code `het_hang.chon_lo_giao` về bản trước 08/12.

CREATE OR REPLACE FUNCTION public.gac_ban_tu_quay() RETURNS trigger
LANGUAGE plpgsql SET search_path = public AS $$
DECLARE lo record;
BEGIN
    IF NEW.txn_type NOT IN ('SALE', 'DISPENSE', 'RETURN_RECEIVED', 'CHUYEN_VAO') THEN
        RETURN NEW;
    END IF;
    SELECT noi_chua, expiry_date, drug_catalog_id, unit, location_id INTO lo FROM public.drug_batch
     WHERE id = NEW.drug_batch_id AND clinic_id = NEW.clinic_id;
    -- Không thấy lô (sai phòng khám / không tồn tại): để khoá ngoại và
    -- `inventory_txn_apply` từ chối bằng đúng câu của chúng, không đè bằng câu này.
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    IF NEW.txn_type = 'CHUYEN_VAO' THEN
        IF lo.noi_chua = 'QUAY'
           AND lo.expiry_date < (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date THEN
            RAISE EXCEPTION 'Lô đã hết hạn — không chuyển ra quầy.'
                USING ERRCODE = 'exclusion_violation', CONSTRAINT = 'lo_het_han_quay';
        END IF;
    ELSIF NEW.txn_type = 'RETURN_RECEIVED' AND lo.noi_chua = 'KHO'
          AND NEW.ref_type = 'drug_return'
          AND EXISTS (
            SELECT 1 FROM public.drug_return r
              JOIN public.inventory_txn x
                ON x.id = r.original_dispense_txn_id AND x.clinic_id = r.clinic_id
              JOIN public.prescription p
                ON p.id = r.prescription_id AND p.clinic_id = r.clinic_id
             WHERE r.id = NEW.ref_id AND r.clinic_id = NEW.clinic_id
               AND r.drug_batch_id = NEW.drug_batch_id
               AND r.returned_qty = NEW.quantity
               AND r.returned_qty > 0
               AND x.txn_type = 'DISPENSE' AND x.ref_type = 'prescription'
               AND x.ref_id = p.id AND x.drug_batch_id = NEW.drug_batch_id
               AND -x.quantity >= r.returned_qty
               AND p.drug_catalog_id = lo.drug_catalog_id
               AND coalesce(public.co_so_cua_luot(r.clinic_id, p.visit_id),
                            lo.location_id) = lo.location_id) THEN
        -- Trả về đúng lô đã giao từ kho (trước 08/12), vẫn cách ly qua
        -- drug_return.disposition.
        RETURN NEW;
    ELSIF lo.noi_chua IS DISTINCT FROM 'QUAY'
          AND NOT (NEW.txn_type = 'DISPENSE'
                   AND NEW.ref_type = 'prescription'
                   AND EXISTS (
                       SELECT 1 FROM public.thuoc_giao_no_mo g
                         JOIN public.prescription p
                           ON p.id = g.prescription_id AND p.clinic_id = g.clinic_id
                        WHERE g.clinic_id = NEW.clinic_id
                          AND g.prescription_id = NEW.ref_id
                          AND g.drug_catalog_id = lo.drug_catalog_id
                          -- Dòng bán hộp, lô tính gói: so sau khi quy đổi. Đơn vị chưa
                          -- khai thì so thẳng như cũ. Sai số là phần làm tròn của sổ.
                          AND abs(coalesce(
                                  g.so_luong
                                  * public.he_so_don_vi(g.clinic_id, g.drug_catalog_id, p.unit)
                                  / public.he_so_don_vi(g.clinic_id, g.drug_catalog_id, lo.unit),
                                  g.so_luong) + NEW.quantity) <= 0.06
                          AND coalesce(public.co_so_cua_luot(g.clinic_id, p.visit_id),
                                       lo.location_id) = lo.location_id)) THEN
        RAISE EXCEPTION 'Lô này đang ở KHO — chuyển sang quầy rồi mới bán / giao.'
            USING ERRCODE = 'exclusion_violation', CONSTRAINT = 'lo_o_kho';
    END IF;
    RETURN NEW;
END;
$$;
