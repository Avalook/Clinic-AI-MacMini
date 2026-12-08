// Chân phiếu kiểm kê ĐÃ CHỐT (tách khỏi KiemKeCa.tsx 08/12/2026 — trần dòng): giải thích
// số, lệch so với đâu (`lech_so_voi` máy chủ tính), bản sửa cũ, nút "★ Dùng lại số".

import Button from "@/components/ui/Button";
import type { Phieu } from "./kiem-ca-kieu";

export default function ChanPhieuChot({
  phieu,
  soVoi,
  dang,
  onXemBanSau,
  dungLai,
}: {
  phieu: Phieu;
  /** "Lần N-1" khi lần này không phải lần 1 — lần trước chốt đã đưa sổ về số của nó. */
  soVoi: string | null;
  dang: boolean;
  onXemBanSau: (id: string) => void;
  /** Có = người đang xem được "★ Dùng lại số lần này" (cờ máy chủ). */
  dungLai: (() => void) | null;
}) {
  return (
    <div className="space-y-2">
      <p className="text-meta text-ink-muted">
        Sổ lúc đếm là số trong sổ kho tại lúc đếm từng dòng; thuốc giao sau đó không tính là lệch.
        Chốt lúc{" "}
        {phieu.moc_ton_luc
          ? new Date(phieu.moc_ton_luc).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" })
          : "—"}
        {phieu.nguoi_chot ? `, ${phieu.nguoi_chot}` : ""}. Thuốc đã giao mà chưa gắn lô sổ chưa trừ
        nên đã tính riêng: lệch = đếm + đã giao chưa gắn lô − sổ.
        {soVoi
          ? ` ${soVoi} chốt đã đưa sổ về số của nó, nên lệch ở đây là so với ${soVoi}; báo cáo ghi lệch so với sổ.`
          : ""}
      </p>
      {phieu.dieu_chinh_luc ? (
        <p className="text-meta text-ink-muted">
          Điều chỉnh: “{phieu.dieu_chinh_ly_do}”
          {phieu.nguoi_dieu_chinh ? ` — ${phieu.nguoi_dieu_chinh}` : ""}.
        </p>
      ) : null}
      {phieu.ly_do_sua ? (
        <p className="text-meta text-ink-muted">
          Bản sửa {phieu.phien_ban}: {phieu.ly_do_sua}. So với sổ của lần chốt gốc.
        </p>
      ) : null}
      {phieu.phieu_sau_id ? (
        <Button type="button" variant="secondary" disabled={dang}
          onClick={() => onXemBanSau(phieu.phieu_sau_id!)}>
          Xem bản sửa tiếp theo
        </Button>
      ) : null}
      {dungLai ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="primary" disabled={dang} onClick={dungLai}>
            ★ Dùng lại số lần này
          </Button>
          <span className="text-meta text-ink-muted">
            Chép nguyên số lần này sang lần mới, chốt lại thành ★ — số báo cáo.
          </span>
        </div>
      ) : null}
    </div>
  );
}
