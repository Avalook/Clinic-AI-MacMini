"use client";

// Khối 2 — Dòng tiền; khối 3 — Nghĩa vụ và phép cân ba khối.

import Link from "next/link";
import Chip, { type ChipTone } from "@/components/ui/Chip";
import { tien } from "@/lib/hinh-thuc-thu";
import BangSo, { type DongSo } from "./BangSo";
import BangThuNgan from "./BangThuNgan";
import type { BaoCao, Mo, OTien, SoDu, TinhTrangSo } from "./kieu";

const O_TIEN: readonly [keyof OTien, string][] = [
  ["thu", "Tiền vào"], ["huy", "Huỷ phiếu"], ["hoan", "Hoàn khách"], ["thuc_thu", "Thực thu"],
];

type Loc = { hinhThuc?: string; taiKhoan?: string };

export function KhoiTien({ bc, onMo }: { bc: BaoCao; onMo: (m: Mo) => void }) {
  const dong = (khoa: string, ten: string, o: OTien, loc: Loc, dam = false): DongSo => ({
    khoa, ten, dam,
    so: O_TIEN.map(([ma, nhan]) => ({
      so: o[ma], moTa: `${ten}, ${nhan}`,
      onBam: () => onMo({ loai: "tien", tieuDe: `${nhan} — ${ten}`, o: ma, ...loc }),
    })),
  });
  const cot = O_TIEN.map(([, nhan]) => nhan);
  return (
    <section className="space-y-4 rounded-card bg-surface p-4 ring-1 ring-hairline">
      <div className="space-y-1">
        <h2 className="text-emph font-semibold text-ink">2. Dòng tiền</h2>
        <p className="text-meta text-ink-muted">Tiền thật vào và ra trong kỳ. Thực thu = tiền vào − huỷ − hoàn. Khách trả bằng ví không tính ở đây, vì tiền đã vào từ trước. Tiền xét nghiệm thu hộ đối tác nằm ở sổ riêng, không cộng vào đây.</p>
      </div>
      <BangSo nhan="Dòng tiền theo hình thức" cot={["Hình thức", ...cot]} dong={[
        ...bc.theo_hinh_thuc.map(h => dong(h.ma, h.ten, h, { hinhThuc: h.ma })),
        dong("tong", "Tổng dòng tiền", bc.dong_tien, {}, true),
      ]} />
      <p className="text-body text-ink">
        Nợ thu được: <strong className="tabular-nums">{tien(bc.no_thu_duoc)}</strong>
        <span className="block text-meta text-ink-muted">Khách trả nợ của lần khám trước. Đã nằm trong tiền vào ở trên, không cộng thêm.</span>
      </p>
      <BangThuNgan ds={bc.theo_thu_ngan} onMo={onMo} />
      {bc.theo_tai_khoan.length > 0 ? (
        <div className="space-y-2">
          <h3 className="text-body font-semibold text-ink">Chuyển khoản theo tài khoản nhận</h3>
          <BangSo nhan="Chuyển khoản theo tài khoản nhận" cot={["Tài khoản", ...cot]}
            dong={bc.theo_tai_khoan.map(t => dong(t.id ?? "chua-ro", t.ten, t, { taiKhoan: t.id ?? "" }))} />
        </div>
      ) : null}
    </section>
  );
}

const O_NGHIA_VU: readonly [keyof SoDu, string, string][] = [
  ["vi", "Tiền trong ví khách", "Tiền khách để lại, dùng cho lần sau hoặc hoàn"],
  ["nhan_truoc", "Nhận trước, chưa làm", "Khách đã trả, dịch vụ chưa làm"],
  ["cho_hoan", "Chờ hoàn", "Đã lập phiếu hoàn, chưa chi"],
  ["khach_no", "Khách nợ", "Đã làm, khách chưa trả đủ; gồm cả khách còn đang ở phòng khám"],
  ["no_da_xoa", "Nợ đã xoá", "Nợ quản lý đã xoá, chưa khôi phục"],
];

const CHIP_SO: Record<TinhTrangSo, { tone: ChipTone; chu: string }> = {
  KHOP: { tone: "success", chu: "Khớp" },
  LECH: { tone: "danger", chu: "Lệch" },
  CHUA_DU: { tone: "danger", chu: "Sổ chưa đủ" },
  DANG_CHO: { tone: "neutral", chu: "Đang ghi sổ" },
};

export function KhoiNghiaVu({ bc, onMo }: { bc: BaoCao; onMo: (m: Mo) => void }) {
  const o = (ma: keyof SoDu, nhan: string, moc: "dau" | "cuoi") => {
    const ten = `${nhan} — ${moc === "dau" ? "đầu kỳ" : "cuối kỳ"}`;
    return { so: bc.nghia_vu[moc][ma], moTa: ten, onBam: () => onMo({ loai: "nghia_vu", tieuDe: ten, o: ma, moc }) };
  };
  const { can } = bc;
  const thieu = can.chua_vao_so;
  const chip = CHIP_SO[can.tinh_trang];
  return (
    <section className="space-y-4 rounded-card bg-surface p-4 ring-1 ring-hairline">
      <div className="space-y-1">
        <h2 className="text-emph font-semibold text-ink">3. Nghĩa vụ</h2>
        <p className="text-meta text-ink-muted">Phòng khám đang giữ của khách bao nhiêu, khách còn nợ bao nhiêu. Bấm số để xem từng khách.</p>
      </div>
      <BangSo nhan="Nghĩa vụ đầu kỳ và cuối kỳ" cot={["Khoản", "Đầu kỳ", "Cuối kỳ"]}
        dong={O_NGHIA_VU.map(([ma, nhan, giai]) => ({
          khoa: ma, ten: nhan, phu: giai, so: [o(ma, nhan, "dau"), o(ma, nhan, "cuoi")],
        }))} />
      <div className="space-y-2 rounded-control bg-surface-sunken p-3">
        <p className="flex flex-wrap items-center gap-2 text-body font-semibold text-ink">
          Phép cân ba khối
          <Chip tone={chip.tone}>{can.tinh_trang === "LECH" ? `Lệch ${can.so_khach_lech} khách` : chip.chu}</Chip>
        </p>
        {thieu.hong > 0 ? (
          <p className="text-body text-danger">Còn {thieu.hong} việc chưa vào sổ vì máy ghi lỗi, số trên báo cáo đang thiếu. Báo người phụ trách hệ thống.</p>
        ) : null}
        {thieu.luot_dau_ky_hong > 0 ? (
          <p className="text-body text-danger">Còn {thieu.luot_dau_ky_hong} lượt khám cũ chưa nạp được số đầu kỳ, nợ cũ có thể thiếu. Báo người phụ trách hệ thống.</p>
        ) : null}
        {thieu.dang_cho > 0 ? (
          <p className="text-body text-ink">Còn {thieu.dang_cho} việc đang chờ ghi vào sổ. Mở lại báo cáo sau ít phút.</p>
        ) : null}
        <p className="text-meta text-ink-muted">Thực thu phải bằng doanh thu cộng phần tiền giữ hộ tăng thêm, trừ phần khách nợ và nợ đã xoá tăng thêm. Chuyển khoản đang chờ xác minh được cộng vào khi cân.</p>
        {can.so_khach_lech === 0 ? null : (
          <>
            <p className="text-body text-danger">Tổng lệch {tien(can.tong_lech)}. Báo người phụ trách hệ thống kiểm các khách dưới đây.</p>
            <ul className="divide-y divide-hairline">
              {can.khach_lech.map((k, i) => (
                <li key={k.khach_id ?? `khong-ro-${i}`} className="flex flex-wrap items-center justify-between gap-2 py-2 text-body">
                  {k.khach_id ? (
                    <Link href={`/customers?selected=${encodeURIComponent(k.khach_id)}`} className="text-brand-700 hover:underline">
                      {k.ten_khach ?? "Khách"}{k.ma_khach ? ` · ${k.ma_khach}` : ""}
                    </Link>
                  ) : <span className="text-ink">Khoản không gắn với khách nào</span>}
                  <span className="font-semibold tabular-nums text-ink">{tien(k.lech)}</span>
                </li>
              ))}
            </ul>
            {can.so_khach_lech > can.khach_lech.length ? (
              <p role="status" className="text-meta text-ink-muted">Chỉ hiện {can.khach_lech.length} khách lệch nhiều nhất.</p>
            ) : null}
          </>
        )}
      </div>
    </section>
  );
}
