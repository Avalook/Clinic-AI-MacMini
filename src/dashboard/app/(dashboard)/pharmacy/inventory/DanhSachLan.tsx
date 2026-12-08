// Các lần kiểm kê trong một ngày (Tuyền 08/12/2026): MỘT ô chọn "Lần 1 · Lần 2 · …" nằm
// cùng hàng với ĐẦU NGÀY / CUỐI NGÀY — chọn lần nào thì hiện lần đó. Kiểm bao nhiêu lần
// cũng được, mỗi lần một lần kiểm có lý do; lần chốt sau cùng là ★ (số báo cáo). Lần thứ
// mấy, lần nào là ★ do máy chủ xếp sẵn (`kiem_ke/danh_sach.xep_lan`); màn chỉ gom theo
// `goc_id` để vẽ, chọn là mở bản mới nhất của lần đó. Không chữ "nháp": "Đang đếm".

import OChon from "@/components/ui/OChon";
import type { Ca, Loai, Phieu, TomTat } from "./kiem-ca-kieu";

const NHAN_CA: Record<Ca, string> = { SANG: "Ca sáng", CHIEU: "Ca chiều", TOI: "Ca tối" };
const NHAN_CU: Record<Exclude<Loai, "KIEM_KE">, string> = {
  DAU: "Kiểm đầu ca",
  CUOI: "Kiểm cuối ca",
  DOT_XUAT: "Kiểm đột xuất",
};

export const gioVn = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleTimeString("vi-VN", {
        timeZone: "Asia/Ho_Chi_Minh",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "";

/** "Lần 2 · ★ Cuối ngày" · "Lần 3 · Đang đếm" · phiếu cũ (trước 08/12) "Ca sáng · Kiểm đầu ca". */
function tenGoc(g: TomTat): string {
  if (g.loai !== "KIEM_KE") return `${NHAN_CA[g.ca]} · ${NHAN_CU[g.loai]}`;
  if (g.lan_thu === null) return "Lần kiểm kê";
  return [`Lần ${g.lan_thu}`, g.nhan_lan].filter(Boolean).join(" · ");
}

/** Tiêu đề của phiếu đang mở, theo lần của nó trong danh sách. */
export function tenPhieu(ds: TomTat[] | null, p: Phieu): string {
  const t = ds?.find((x) => x.id === p.id);
  const g = ds?.find((x) => x.id === t?.goc_id) ?? t;
  const ten = g ? tenGoc(g) : p.loai === "KIEM_KE" ? "Lần kiểm kê" : `${NHAN_CA[p.ca]} · ${NHAN_CU[p.loai]}`;
  return p.phien_ban > 1 ? `${ten} · bản sửa ${p.phien_ban}` : ten;
}

export default function DanhSachLan({
  ds,
  dangMo,
  onMo,
}: {
  ds: TomTat[];
  dangMo: string | null;
  onMo: (id: string) => void;
}) {
  const nhom = new Map<string, TomTat[]>();
  for (const p of ds) nhom.set(p.goc_id, [...(nhom.get(p.goc_id) ?? []), p]);
  // Lần theo thứ tự trong ngày (lần đang đếm mang số kế tiếp) → phiếu cũ (trước khi gộp).
  const thu = (g: TomTat) => (g.loai !== "KIEM_KE" ? 2000 : (g.lan_thu ?? 1000));
  const lan = [...nhom.values()]
    .map((ps) => ps.sort((a, b) => a.phien_ban - b.phien_ban))
    .sort((a, b) => thu(a[0]) - thu(b[0]) || a[0].tao_luc.localeCompare(b[0].tao_luc));
  if (lan.length === 0) return null;
  const dangChon = lan.find((ps) => ps.some((p) => p.id === dangMo));
  return (
    <label className="block">
      <span className="mb-1 block text-meta text-ink-soft">Xem lần</span>
      <OChon
        aria-label="Các lần kiểm kê trong ngày"
        value={dangChon ? dangChon[dangChon.length - 1].id : ""}
        onChange={(e) => e.target.value && onMo(e.target.value)}
      >
        {dangChon ? null : <option value="">Chọn lần…</option>}
        {lan.map((ps) => {
          const moi = ps[ps.length - 1];
          const nguon = ds.find((x) => x.id === ps[0].chep_tu_id)?.lan_thu;
          const chi = [
            tenGoc(ps[0]),
            moi.trang_thai === "CHOT" ? `${gioVn(ps[0].chot_luc)} · ${moi.so_lech} lệch` : "",
            nguon ? `chép số Lần ${nguon}` : "",
            ps.length > 1 ? `đã sửa ${ps.length - 1} lần` : "",
          ];
          return (
            <option key={ps[0].goc_id} value={moi.id}>
              {chi.filter(Boolean).join(" · ")}
            </option>
          );
        })}
      </OChon>
    </label>
  );
}
