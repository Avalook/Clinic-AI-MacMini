// Hai ô ĐẦU NGÀY / CUỐI NGÀY của màn Kiểm kê (Tuyền 08/12/2026), nằm cùng hàng với ô
// chọn lần. Cuối ngày = lần ★ (lần chốt sau cùng của ngày — số lên báo cáo); đầu ngày =
// ★ của ngày trước ("tồn đầu kỳ = tồn cuối kỳ trước"). Hai lần trong ngày KHÔNG tự thành
// đầu / cuối. Mọi số do máy chủ trả (`kiem_ke/lan.nhac_kiem_ke`, danh sách lần).

import { soKho } from "./gui-kho";
import { gioVn } from "./DanhSachLan";
import type { Nhac, TomTat } from "./kiem-ca-kieu";

const ngayVn = (iso: string) => iso.slice(0, 10).split("-").reverse().join("/");

const O = "rounded-control border border-line bg-surface px-3 py-1.5";

export default function DauCuoiNgay({ nhac, ds }: { nhac: Nhac | null; ds: TomTat[] | null }) {
  if (!nhac) return null;
  const sao = ds?.find((p) => p.la_cuoi_ngay);
  return (
    <>
      <div className={O} title="Lần ★ của ngày trước — tồn đầu ngày = tồn cuối ngày trước.">
        <p className="text-meta font-semibold text-ink-soft">ĐẦU NGÀY</p>
        <p className="text-body text-ink">
          {nhac.dau_ngay
            ? `★ ${ngayVn(nhac.dau_ngay)} · ${gioVn(nhac.dau_ngay_luc)}`
            : "Ngày trước chưa chốt"}
        </p>
      </div>
      <div className={O} title="Lần chốt sau cùng trong ngày — số này lên báo cáo.">
        <p className="text-meta font-semibold text-ink-soft">CUỐI NGÀY (BÁO CÁO)</p>
        <p className="text-body text-ink">
          {sao ? `★ Lần ${sao.lan_thu} · ${gioVn(sao.chot_luc)}` : "Chưa chốt lần nào"}
        </p>
      </div>
    </>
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
