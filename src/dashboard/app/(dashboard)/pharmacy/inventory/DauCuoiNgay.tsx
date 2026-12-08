// Hai ô ĐẦU NGÀY / CUỐI NGÀY của màn Kiểm kê (Tuyền 08/12/2026, mô hình hai nút).
// Cuối ngày = lần ★ (lần chốt sau cùng của ngày); đầu ngày = ★ của ngày trước, máy tự
// lấy — không gắn tay. Mọi số do máy chủ trả (`kiem_ke/lan.nhac_kiem_ke`, danh sách lần).

import { soKho } from "./gui-kho";
import { gioVn } from "./DanhSachLan";
import type { Nhac, TomTat } from "./kiem-ca-kieu";

const ngayVn = (iso: string) => iso.slice(0, 10).split("-").reverse().join("/");

const O = "min-w-56 flex-1 rounded-control border border-line bg-surface px-3 py-2";

export default function DauCuoiNgay({ nhac, ds }: { nhac: Nhac | null; ds: TomTat[] | null }) {
  if (!nhac) return null;
  const sao = ds?.find((p) => p.la_cuoi_ngay);
  return (
    <section aria-label="Đầu ngày và cuối ngày" className="flex flex-wrap gap-2">
      <div className={O}>
        <p className="text-meta font-semibold text-ink-soft">ĐẦU NGÀY</p>
        <p className="text-body text-ink">
          {nhac.dau_ngay
            ? `★ ngày ${ngayVn(nhac.dau_ngay)} · chốt ${gioVn(nhac.dau_ngay_luc)}`
            : "Chưa có — ngày trước chưa chốt lần nào"}
        </p>
        <p className="text-meta text-ink-muted">Máy tự lấy lần ★ của ngày trước.</p>
      </div>
      <div className={O}>
        <p className="text-meta font-semibold text-ink-soft">CUỐI NGÀY</p>
        <p className="text-body text-ink">
          {sao ? `★ Lần ${sao.lan_thu} · chốt ${gioVn(sao.chot_luc)}` : "Chưa chốt lần nào"}
        </p>
        <p className="text-meta text-ink-muted">Lần chốt sau cùng trong ngày là ★.</p>
      </div>
    </section>
  );
}

/** Màu ô số đếm theo cờ máy chủ: chép chưa đếm lại = xanh; chép rồi gõ khác = đỏ. */
export function mauChep(s?: {
  dem?: number | string;
  chep_goc?: number | string | null;
  chep_chua_dem?: boolean;
}): { lop: string; ghi: string | null } {
  if (!s || s.chep_goc === null || s.chep_goc === undefined) return { lop: "", ghi: null };
  // `!`: thắng viền mặc định của ô nhập (INPUT) dù thứ tự lớp CSS sinh ra thế nào.
  if (s.chep_chua_dem) return { lop: "border-success! text-success", ghi: "chép, chưa đếm lại" };
  return { lop: "border-danger! text-danger", ghi: `đã sửa: ${soKho(s.chep_goc)} → ${soKho(s.dem)}` };
}
