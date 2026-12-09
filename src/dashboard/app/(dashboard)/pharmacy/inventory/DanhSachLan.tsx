// Các lần kiểm kê trong một ngày (Tuyền 08/12, 09/12/2026): "Lần kiểm hôm nay: 2 lần kiểm"
// + một hàng chip "Lần 1 · 09:10 · ★ báo cáo" · "Lần 2 · đang đếm" — bấm chip nào mở lần
// đó (thay ô thả xuống "Xem lần"). Kiểm bao nhiêu lần cũng được, từ lần 2 có lý do; lần
// chốt sau cùng là ★ (số báo cáo). Lần thứ mấy, lần nào là ★ do máy chủ xếp sẵn
// (`kiem_ke/danh_sach.xep_lan`); màn chỉ gom theo `goc_id` để vẽ, chọn là mở bản mới nhất
// của lần đó. Không chữ "nháp": "đang đếm".

import ChipLoc from "@/components/ui/ChipLoc";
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

/** Chữ trên chip: "Lần 1 · 09:10 · ★ báo cáo" · "Lần 2 · đang đếm" · phiếu cũ "Ca sáng · Kiểm đầu ca · 07:05". */
function tenChip(ps: TomTat[]): string {
  const g = ps[0];
  const moi = ps[ps.length - 1];
  const dau = g.loai !== "KIEM_KE" ? tenGoc(g) : g.lan_thu === null ? "Lần kiểm kê" : `Lần ${g.lan_thu}`;
  // Lần đếm dở qua đêm, chốt sang hôm sau: ghi cả ngày chốt (staging 09/12: "Lần 2 · 11:56"
  // ở ngày 8/12 mà 11:56 là giờ chốt ngày 9/12).
  const ngayChot = g.chot_luc ? new Date(g.chot_luc).toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" }) : g.ngay;
  const gio = ngayChot === g.ngay ? gioVn(g.chot_luc) : `chốt ${gioVn(g.chot_luc)} ngày ${ngayChot.slice(8, 10)}/${ngayChot.slice(5, 7)}`;
  const luc = moi.trang_thai === "CHOT" ? gio : "đang đếm";
  return [dau, luc, ps.some((p) => p.la_cuoi_ngay) ? "★ báo cáo" : ""].filter(Boolean).join(" · ");
}

export default function DanhSachLan({
  ds,
  dangMo,
  onMo,
  nhan,
}: {
  ds: TomTat[];
  dangMo: string | null;
  onMo: (id: string) => void;
  /** "Lần kiểm hôm nay" / "Lần kiểm ngày 7/12/2026". */
  nhan: string;
}) {
  const nhom = new Map<string, TomTat[]>();
  for (const p of ds) nhom.set(p.goc_id, [...(nhom.get(p.goc_id) ?? []), p]);
  // Lần theo thứ tự trong ngày (lần đang đếm mang số kế tiếp) → phiếu cũ (trước khi gộp).
  const thu = (g: TomTat) => (g.loai !== "KIEM_KE" ? 2000 : (g.lan_thu ?? 1000));
  const lan = [...nhom.values()]
    .map((ps) => ps.sort((a, b) => a.phien_ban - b.phien_ban))
    .sort((a, b) => thu(a[0]) - thu(b[0]) || a[0].tao_luc.localeCompare(b[0].tao_luc));
  const dangChon = lan.find((ps) => ps.some((p) => p.id === dangMo));
  return (
    <div className="flex flex-wrap items-center gap-2 text-body">
      <span className="text-ink-muted">{nhan}:</span>
      <span className="text-ink">{lan.length === 0 ? "Chưa có lần kiểm nào" : `${lan.length} lần kiểm`}</span>
      {lan.length === 0 ? null : (
        <ChipLoc
          nhan="Các lần kiểm kê trong ngày"
          chon={dangChon ? dangChon[dangChon.length - 1].id : ""}
          onChon={onMo}
          muc={lan.map((ps) => {
            const moi = ps[ps.length - 1];
            const nguon = ds.find((x) => x.id === ps[0].chep_tu_id)?.lan_thu;
            const chi = [
              moi.trang_thai === "CHOT" ? `${moi.so_lech} dòng lệch` : "",
              nguon ? `chép số Lần ${nguon}` : "",
              ps.length > 1 ? `đã sửa ${ps.length - 1} lần` : "",
              ps[0].ghi_chu ? `lý do: ${ps[0].ghi_chu}` : "",
            ];
            return { ma: moi.id, nhan: tenChip(ps), title: chi.filter(Boolean).join(" · ") || undefined };
          })}
        />
      )}
    </div>
  );
}
