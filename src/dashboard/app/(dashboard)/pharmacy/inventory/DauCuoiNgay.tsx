// Màn Kiểm kê — dòng "Lần kiểm kê gần nhất" + chữ ghi chú từng ô đếm (Tuyền 09/12/2026:
// hai ô "đầu ngày" / "cuối ngày" dễ hiểu lầm là ô phải điền → bỏ ô, viết thành câu). "Gần
// nhất" = ★ của ngày gần nhất TRƯỚC ngày đang xem (máy chủ `kiem_ke/lan.nhac_kiem_ke`,
// `nhac.dau_ngay`); các lần của chính ngày đó nằm ở `DanhSachLan` (★ = lên báo cáo).
// Hai lần trong ngày KHÔNG tự thành đầu / cuối. Mọi cờ do máy chủ tính.

import Button from "@/components/ui/Button";
import { homNayVn } from "@/lib/validation";
import { INPUT } from "../../form-ui";
import { soKho } from "./gui-kho";
import { gioVn } from "./DanhSachLan";
import type { Nhac } from "./kiem-ca-kieu";

/** "2026-12-08" → "8/12/2026". */
export const ngayVn = (iso: string) => {
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${Number(d)}/${Number(m)}/${y}`;
};

/** "17:42 ngày 8/12/2026"; lần của ngày 8/12 mà chốt sang hôm sau (lần đếm dở qua đêm) thì
 *  nói rõ "ngày 8/12/2026 (chốt 11:56 ngày 9/12/2026)" — staging 09/12: ghép giờ chốt hôm
 *  nay với ngày hôm qua thành "11:56 ngày 8/12" sai sự thật. */
function tenGanNhat(ngay: string, luc: string | null): string {
  const ngayChot = luc ? new Date(luc).toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" }) : ngay;
  return ngayChot === ngay
    ? `${gioVn(luc)} ngày ${ngayVn(ngay)}`
    : `ngày ${ngayVn(ngay)} (chốt ${gioVn(luc)} ngày ${ngayVn(ngayChot)})`;
}

/** Lần nút "Chép số …" sẽ chép (`nhac.nguon_chep_*`): "09:10 hôm nay" / "17:42 ngày 8/12/2026". */
export function tenNguon(nhac: Nhac | null, ngay: string): string | null {
  if (!nhac?.nguon_chep_luc || !nhac.nguon_chep_ngay) return null;
  const gio = gioVn(nhac.nguon_chep_luc);
  const chotHomNay = new Date(nhac.nguon_chep_luc).toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" }) === ngay;
  return nhac.nguon_chep_ngay === ngay && chotHomNay ? `${gio} hôm nay` : tenGanNhat(nhac.nguon_chep_ngay, nhac.nguon_chep_luc);
}

/** Hàng đầu màn: ô lịch (xem lịch sử ngày khác) · "Về hôm nay" · "Lần kiểm kê gần nhất". */
export default function DauCuoiNgay({ nhac, ngayO, homNay, onDoi }: {
  nhac: Nhac | null;
  ngayO: string;
  homNay: boolean;
  onDoi: (v: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <input type="date" aria-label="Ngày kiểm kê" value={ngayO}
        onChange={(e) => onDoi(e.target.value || homNayVn())} className={`${INPUT} w-auto!`} />
      {homNay ? null : (
        <Button type="button" size="sm" variant="secondary" onClick={() => onDoi(homNayVn())}>
          Về hôm nay
        </Button>
      )}
      {nhac ? (
        <p className="text-body text-ink-muted" title="Lần chốt sau cùng (★) của ngày gần nhất trước đó — tồn đầu ngày.">
          {homNay ? "Lần kiểm kê gần nhất" : "Lần kiểm kê gần nhất trước ngày này"}:{" "}
          <span className="text-ink">{nhac.dau_ngay ? tenGanNhat(nhac.dau_ngay, nhac.dau_ngay_luc) : "chưa có"}</span>
          {nhac.ngay_truoc_chua_kiem ? (
            <span className="text-ink">{` · ${homNay ? "Hôm qua" : "Ngày"} ${ngayVn(nhac.ngay_truoc_chua_kiem)} chưa kiểm kê`}</span>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}

/** Ô số đếm + chữ ghi chú theo cờ máy chủ (09/12: chỉ số KHÁC số chép mới có màu — vàng,
 *  không đỏ; đếm lại ra đúng số chép là khớp, trước đây tô đỏ "11 → 11"). */
export function mauChep(s?: {
  dem?: number | string;
  chep_goc?: number | string | null;
  chep_chua_dem?: boolean;
  chep_khac?: boolean;
}): { lop: string; ghi: string | null } {
  if (!s || s.chep_goc === null || s.chep_goc === undefined) return { lop: "", ghi: null };
  if (s.chep_chua_dem) return { lop: "text-ink-muted", ghi: "chưa đếm lại" };
  // `!`: thắng viền mặc định của ô nhập (INPUT) dù thứ tự lớp CSS sinh ra thế nào.
  if (s.chep_khac) return { lop: "border-warning! text-warning", ghi: `số chép ${soKho(s.chep_goc)} → ${soKho(s.dem)}` };
  return { lop: "", ghi: "khớp số chép" };
}
