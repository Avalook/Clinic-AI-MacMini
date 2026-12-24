// (Client — chỉ `BanXetNghiem.tsx` dùng.) Khung ngay sau khi lấy mẫu thành công.
// Có mã (công tắc "Hiện mã ống" bật — máy chủ trả `ma_mau`) ⇒ mã to để viết / dán lên
// ống. Không mã (tắt, mặc định 09/11) ⇒ chỉ "Đã lấy mẫu · Hẹn trả …". Màn không tự suy:
// có mã hay không là do máy chủ trả. Luôn ghi TÊN người của ống: dán nhầm ống là nhầm người.

import { ngayVN, type Viec } from "./kieu";

/** Khách → lần lấy mẫu hỏng gần nhất, chưa lấy lại được. */
export type LoiMau = Record<string, { cau: string; ids: string[] } | null>;

/** Câu lỗi còn phải hiện: tự hết khi máy chủ báo mọi mẫu ấy không còn chờ lấy (đã lấy
 *  lại, hay máy khác lấy rồi). Việc không có trên bàn thì chưa biết, vẫn hiện. */
export function conLoi(loi: LoiMau, theoId: Map<string, Viec>) {
  return Object.values(loi).filter(
    (l) => l !== null && l.ids.some((id) => theoId.get(id)?.nut.lay_mau ?? true),
  ) as { cau: string }[];
}

export interface MauMoi {
  ma: string | null;
  hen: string | null;
  ten: string;
}

export default function KhungMauMoi({ ma, hen, ten }: MauMoi) {
  if (!ma) {
    return (
      <div className="rounded-card border border-line bg-surface p-4 text-center shadow-card">
        <p className="text-body font-semibold text-ink">Đã lấy mẫu của {ten}{hen ? ` · Hẹn trả ${ngayVN(hen)}` : ""}</p>
      </div>
    );
  }
  return (
    <div className="rounded-card border border-line bg-surface p-4 text-center shadow-card">
      <p className="text-meta font-semibold text-ink">Mã ống của {ten} — viết / dán lên ống</p>
      <p className="font-mono text-title font-bold tracking-widest text-ink">{ma}</p>
      {hen ? <p className="text-meta text-ink-muted">Hẹn trả {ngayVN(hen)}</p> : null}
    </div>
  );
}
