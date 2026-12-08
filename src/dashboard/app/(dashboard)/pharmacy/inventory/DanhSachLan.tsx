// Các lần kiểm kê trong một ngày (Tuyền 08/12/2026): mỗi lần một toggle, bản sửa nằm
// trong lần của nó — thêm vào, không đè. Lần thứ mấy, lần nào là "★ Cuối ngày" do máy
// chủ xếp sẵn (`kiem_ke/danh_sach.xep_lan`); màn chỉ gom theo `goc_id` để vẽ.

import Button from "@/components/ui/Button";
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

/** "Lần 2 · chốt 14:05 · Cuối ngày" · "Lần đang nháp" · phiếu cũ "Ca sáng · Kiểm đầu ca". */
function tenGoc(g: TomTat): string {
  if (g.loai !== "KIEM_KE") return `${NHAN_CA[g.ca]} · ${NHAN_CU[g.loai]}`;
  if (g.lan_thu === null) return `Lần đang nháp · mở ${gioVn(g.tao_luc)}`;
  return [`Lần ${g.lan_thu}`, `chốt ${gioVn(g.chot_luc)}`, g.nhan_lan].filter(Boolean).join(" · ");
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
  // Lần theo thứ tự trong ngày → lần đang nháp → phiếu cũ (trước khi gộp).
  const thu = (g: TomTat) => (g.loai !== "KIEM_KE" ? 2000 : (g.lan_thu ?? 1000));
  const lan = [...nhom.values()]
    .map((ps) => ps.sort((a, b) => a.phien_ban - b.phien_ban))
    .sort((a, b) => thu(a[0]) - thu(b[0]) || a[0].tao_luc.localeCompare(b[0].tao_luc));
  if (lan.length === 0) {
    return <p className="text-meta text-ink-muted">Ngày này chưa có lần kiểm kê nào.</p>;
  }
  return (
    <ul aria-label="Các lần kiểm kê trong ngày" className="space-y-2">
      {lan.map((ps) => {
        const moi = ps[ps.length - 1];
        const soSua = ps.filter((p) => p.phien_ban > 1).length;
        return (
          <li key={ps[0].goc_id}>
            <details
              open={ps.some((p) => p.id === dangMo)}
              className="rounded-control border border-line bg-surface"
            >
              <summary className="cursor-pointer px-3 py-2 text-body text-ink">
                <span className="font-medium">{tenGoc(ps[0])}</span>
                {moi.trang_thai === "CHOT" ? ` · ${moi.so_lech} lệch` : " · đang nhập — chưa chốt"}
                {ds.find((x) => x.id === ps[0].chep_tu_id && x.lan_thu)
                  ? ` · chép số Lần ${ds.find((x) => x.id === ps[0].chep_tu_id)?.lan_thu}`
                  : ""}
                {soSua ? ` · ${soSua} bản sửa` : ""}
                {moi.so_chua_ap > 0 ? " · còn dòng chưa khớp" : ""}
              </summary>
              <div className="flex flex-wrap gap-2 border-t border-line p-2">
                {ps.map((p) => (
                  <Button
                    key={p.id}
                    type="button"
                    size="sm"
                    className="h-auto! py-1 text-left whitespace-normal!"
                    variant={p.id === dangMo ? "primary" : "secondary"}
                    onClick={() => onMo(p.id)}
                  >
                    {p.phien_ban === 1 ? "Bản gốc" : `Bản sửa ${p.phien_ban}`}
                    {p.trang_thai === "CHOT" ? ` · ${p.so_lech} lệch` : " · nháp"}
                    {p.chi_ghi_so ? " · chỉ ghi số" : ""}
                    {p.hoan_tac_luc ? " · đã hoàn tác" : ""}
                  </Button>
                ))}
              </div>
            </details>
          </li>
        );
      })}
    </ul>
  );
}
