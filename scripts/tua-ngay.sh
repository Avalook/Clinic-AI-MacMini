#!/usr/bin/env bash
# TUA THỜI GIAN trên database THỬ: "hôm nay" thành tuần sau / tháng sau (22/12/2026).
#
#   ./scripts/tua-ngay.sh 1        # như đã qua 1 tuần
#   ./scripts/tua-ngay.sh 4        # như đã qua 4 tuần
#   ./scripts/tua-ngay.sh -1       # tua ngược lại 1 tuần
#
# Cách làm: không đụng đồng hồ máy (đăng nhập, HTTPS sẽ hỏng) mà LÙI mọi mốc thời
# gian trong database về quá khứ. Khách khám "hôm nay" thành khám tuần trước.
#
# CHỈ TÍNH THEO TUẦN: lịch trực, lịch bác sĩ gắn với thứ trong tuần.
#
# Đích: TUA_CONTAINER (mặc định clinicai_stg_db), TUA_DB (mặc định postgres). Chỉ nhận
# hai container thử có tên dưới đây — container prod bị từ chối, không có cờ bỏ qua.
#
# Không lùi: ngày sinh, ngày cấp chứng chỉ, bảng của đăng nhập (schema auth), ngày nằm
# trong chữ / JSON (nội dung sự kiện, ghi chú). Staging nạp lại từ prod 03:30 mỗi đêm,
# nên mọi lần tua tự mất sau đêm đó.

set -euo pipefail

TUAN="${1:-}"
CONTAINER="${TUA_CONTAINER:-clinicai_stg_db}"
DB="${TUA_DB:-postgres}"

[[ "$TUAN" =~ ^-?[1-9][0-9]?$ ]] || { echo "Dùng: $0 <số tuần, vd 1 hoặc 4 hoặc -1>" >&2; exit 2; }
case "$CONTAINER" in
    clinicai_stg_db|clinicai_thu_db) ;;
    *) echo "TỪ CHỐI: $CONTAINER không phải database thử." >&2; exit 3 ;;
esac

docker exec -i "$CONTAINER" psql -X -q -U postgres -d "$DB" \
    -v ON_ERROR_STOP=1 -v ngay="$((TUAN * 7))" <<'SQL'
BEGIN;
SET LOCAL lock_timeout = '20s';
-- Tắt trigger: sổ bất biến không cho sửa dòng, và không phát tin / sự kiện nào.
SET LOCAL session_replication_role = replica;
SELECT set_config('tua.ngay', :'ngay', true) \g /dev/null
DO $$
DECLARE
    n   constant int := current_setting('tua.ngay')::int;
    xa  constant int := 7 * 5218;  -- ~100 năm, chẵn tuần
    b   record;
    cau text;
    so_bang int := 0;
    so_ca   int := 0;
    tuan_nay constant date :=
        date_trunc('week', now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date;
BEGIN
    FOR b IN
        SELECT c.oid::regclass AS bang,
               array_agg(quote_ident(a.attname) ORDER BY a.attnum) AS cot
          FROM pg_attribute a
          JOIN pg_class c ON c.oid = a.attrelid
          JOIN pg_namespace s ON s.oid = c.relnamespace
         WHERE s.nspname IN ('public', 'app_private')
           AND c.relkind IN ('r', 'p') AND NOT c.relispartition
           AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
           AND a.atttypid IN ('date'::regtype, 'timestamp'::regtype,
                              'timestamptz'::regtype)
           AND a.attname NOT IN ('date_of_birth', 'license_issued_on')
         GROUP BY c.oid
         ORDER BY c.oid
    LOOP
        BEGIN
            SELECT string_agg(format('%1$s = %1$s - make_interval(days => %2$s)', k, n), ', ')
              INTO cau FROM unnest(b.cot) k;
            EXECUTE format('UPDATE %s SET %s', b.bang, cau);
        EXCEPTION WHEN unique_violation OR exclusion_violation THEN
            -- Khoá duy nhất theo ngày: dòng này lùi vào chỗ dòng kia chưa kịp dời.
            -- Dời hết ra xa trước, rồi mới về đích.
            SELECT string_agg(format('%1$s = %1$s - make_interval(days => %2$s)', k, xa), ', ')
              INTO cau FROM unnest(b.cot) k;
            EXECUTE format('UPDATE %s SET %s', b.bang, cau);
            SELECT string_agg(format('%1$s = %1$s + make_interval(days => %2$s)', k, xa - n), ', ')
              INTO cau FROM unnest(b.cot) k;
            EXECUTE format('UPDATE %s SET %s', b.bang, cau);
        END;
        so_bang := so_bang + 1;
    END LOOP;
    -- Tuần mới chưa ai xếp ca thì nhân viên mất quyền vào màn (quyền đi theo lịch
    -- trực) → chép ca của tuần vừa lùi đi sang. Tuần đã có ca thì để nguyên.
    INSERT INTO public.work_roster (week_start, work_date, shift, station, staff_id,
                                    staff_name, sort, status, clinic_id, bac_si_phu_trach_id)
    SELECT r.week_start + n, r.work_date + n, r.shift, r.station, r.staff_id,
           r.staff_name, r.sort, r.status, r.clinic_id, r.bac_si_phu_trach_id
      FROM public.work_roster r
     WHERE r.week_start = tuan_nay - n
       AND NOT EXISTS (SELECT 1 FROM public.work_roster m
                        WHERE m.clinic_id = r.clinic_id AND m.week_start = tuan_nay);
    GET DIAGNOSTICS so_ca = ROW_COUNT;
    INSERT INTO public.roster_week (clinic_id, week_start, applied_by_staff_id, note)
    SELECT w.clinic_id, tuan_nay, w.applied_by_staff_id, w.note
      FROM public.roster_week w WHERE w.week_start = tuan_nay - n
    ON CONFLICT DO NOTHING;
    RAISE NOTICE 'Đã tua % ngày trên % bảng, chép % ca trực sang tuần này.', n, so_bang, so_ca;
END $$;
COMMIT;
SQL
echo "Xong: $CONTAINER/$DB đã tua $TUAN tuần. Tải lại trang để thấy ngày mới."
