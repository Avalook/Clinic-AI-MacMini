"use client";

// (Client — chỉ `NoVaVi.tsx` dùng.) Khung bên phải "Sổ tiền của khách": số hiện tại,
// phiếu thanh toán theo từng lượt khám, lịch sử biến động. Chỉ VẼ thứ máy chủ trả
// (`services/tai_chinh/doc/so_khach.py`) — không cộng trừ, không suy trạng thái ở đây.

import { useEffect, useId, useRef, useState } from "react";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import { tien } from "@/lib/hinh-thuc-thu";

type BonSo = { vi: number; nhan_truoc: number; cho_hoan: number; khach_no: number };
type Dong = {
  khoa: string; ten: string; gia: number; phai_tra: number; da_tra: number; con_thieu: number;
  da_xoa_no: number; vao_vi: number; trang_thai: string; da_xong: boolean | null; ghi_chu: string[];
};
type LanTra = {
  id: string; luc: string; nhan: string; so_tien: number; hinh_thuc: string; trang_thai: string;
  da_huy: boolean; cho_xac_minh: boolean; huy_luc: string | null; ly_do: string | null; nguoi: string | null;
};
type Phieu = {
  visit_id: string; ngay: string; dong: Dong[]; lan_tra: LanTra[]; phai_tra: number; da_tra: number;
  con_thieu: number; da_xoa_no: number; vao_vi: number; canh_bao: string[];
};
type BienDong = {
  id: string; luc: string; viec: string; giai_thich: string | null; visit_id: string | null;
  ngay_kham: string | null; nguoi: string | null; chenh: BonSo; sau: BonSo;
};
type Tran = { dang_xem: number; tong: number; bi_cat: boolean };
type So = {
  khach_id: string; ten_khach: string | null; ma_khach: string | null; so_dien_thoai: string | null;
  so_du: BonSo; phieu: Phieu[]; luot: Tran; bien_dong: BienDong[]; dong_so: Tran;
};

const BON_SO: { ma: keyof BonSo; ten: string; nghia: string }[] = [
  { ma: "vi", ten: "Ví", nghia: "Khách dùng được lần sau" },
  { ma: "nhan_truoc", ten: "Nhận trước", nghia: "Đã trả, chưa làm" },
  { ma: "cho_hoan", ten: "Chờ hoàn", nghia: "Đã hứa trả, chưa chi" },
  { ma: "khach_no", ten: "Còn nợ", nghia: "Đã làm, chưa trả" },
];

const MUI_GIO = { timeZone: "Asia/Ho_Chi_Minh" } as const;
const ngayGio = (s: string) => new Date(s).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short", ...MUI_GIO });
const ngay = (s: string) => s.split("-").reverse().join("/");
const coDau = (n: number) => (n < 0 ? `−${tien(-n)}` : `+${tien(n)}`);

async function docSo(khachId: string): Promise<So | string> {
  try {
    const r = await fetch(`/api/tai-chinh/so-khach/${encodeURIComponent(khachId)}`, { cache: "no-store" });
    const d = await r.json();
    if (!r.ok) return typeof d.error === "string" ? d.error : "Không đọc được sổ tiền của khách.";
    return d as So;
  } catch {
    return "Mất kết nối tới máy chủ.";
  }
}

function BonSoHienTai({ so }: { so: BonSo }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-card bg-hairline ring-1 ring-hairline sm:grid-cols-4">
      {BON_SO.map(o => (
        <div key={o.ma} className="bg-surface p-3">
          <dt className="text-meta text-ink-muted">{o.ten}</dt>
          <dd className="text-title font-semibold tabular-nums text-ink">{tien(so[o.ma])}</dd>
          <dd className="text-meta text-ink-muted">{o.nghia}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Ba số cùng một lưới ở từng dòng và ở dòng tổng, để cột thẳng nhau. */
function BaSo({ nhan, so }: { nhan: [string, string, string]; so: [number, number, number] }) {
  return (
    <dl className="grid grid-cols-3 gap-2 text-right">
      {nhan.map((n, i) => (
        <div key={n}>
          <dt className="text-meta text-ink-muted">{n}</dt>
          <dd className="text-body font-semibold tabular-nums text-ink">{tien(so[i])}</dd>
        </div>
      ))}
    </dl>
  );
}

function DongLanTra({ lan }: { lan: LanTra }) {
  return (
    <li className="flex flex-wrap items-start justify-between gap-2 py-2">
      <span className="min-w-0 text-body text-ink">
        {lan.nhan} · {lan.hinh_thuc}
        <span className="block text-meta text-ink-muted">{ngayGio(lan.luc)}{lan.nguoi ? ` · ${lan.nguoi}` : ""}</span>
        {lan.huy_luc ? <span className="block text-meta text-ink-muted">Huỷ lúc {ngayGio(lan.huy_luc)}</span> : null}
        {lan.ly_do ? <span className="block text-meta text-ink-muted">Lý do: {lan.ly_do}</span> : null}
      </span>
      <span className="flex items-center gap-2">
        <Chip tone={lan.cho_xac_minh ? "warning" : lan.da_huy ? "neutral" : "success"}>{lan.trang_thai}</Chip>
        <span className={`text-body font-semibold tabular-nums ${lan.da_huy ? "text-ink-muted line-through" : "text-ink"}`}>
          {lan.so_tien < 0 ? coDau(lan.so_tien) : tien(lan.so_tien)}
        </span>
      </span>
    </li>
  );
}

function PhieuLuot({ p, id }: { p: Phieu; id: string }) {
  return (
    <article id={id} tabIndex={-1} aria-label={`Lượt khám ngày ${ngay(p.ngay)}`}
      className="space-y-3 rounded-card bg-surface p-3 ring-1 ring-hairline focus-visible:outline-2 focus-visible:outline-brand-500">
      <h4 className="text-emph font-semibold text-ink">Lượt khám ngày {ngay(p.ngay)}</h4>
      {p.canh_bao.map(c => <p key={c} className="rounded-chip bg-warning-bg p-2 text-meta text-warning">{c}</p>)}
      {p.dong.length ? (
        <ul className="divide-y divide-hairline">
          {p.dong.map(d => (
            <li key={d.khoa} className="space-y-1 py-2">
              <p className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-w-0 break-words text-body text-ink">{d.ten}</span>
                <Chip tone={d.da_xong ? "success" : "neutral"}>{d.trang_thai}</Chip>
              </p>
              <BaSo nhan={["Giá sau giảm", "Đã trả", "Còn thiếu"]} so={[d.gia, d.da_tra, d.con_thieu]} />
              {d.ghi_chu.map(g => <p key={g} className="text-meta text-ink-muted">{g}</p>)}
            </li>
          ))}
        </ul>
      ) : null}
      <div className="space-y-1 rounded-control bg-surface-muted p-2">
        <p className="text-body font-semibold text-ink">Tổng của lượt</p>
        <BaSo nhan={["Phải trả", "Đã trả", "Còn thiếu"]} so={[p.phai_tra, p.da_tra, p.con_thieu]} />
        {p.vao_vi ? <p className="text-meta text-ink-muted">Trong số đã trả, {tien(p.vao_vi)} dư đã vào ví.</p> : null}
        {p.da_xoa_no ? <p className="text-meta text-ink-muted">Quản lý đã xoá nợ {tien(p.da_xoa_no)}.</p> : null}
      </div>
      <div>
        <p className="text-body font-semibold text-ink">Các lần trả</p>
        {p.lan_tra.length
          ? <ul className="divide-y divide-hairline">{p.lan_tra.map(l => <DongLanTra key={l.id} lan={l} />)}</ul>
          : <p className="py-2 text-body text-ink-muted">Khách chưa trả lần nào.</p>}
      </div>
    </article>
  );
}

function DongBienDong({ b, onXemLuot }: { b: BienDong; onXemLuot: (() => void) | null }) {
  const doi = BON_SO.filter(o => b.chenh[o.ma] !== 0);
  return (
    <li className="space-y-1 py-3">
      <p className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="min-w-0 text-body font-semibold text-ink">{b.viec}</span>
        <span className="text-meta tabular-nums text-ink-muted">{ngayGio(b.luc)}{b.nguoi ? ` · ${b.nguoi}` : ""}</span>
      </p>
      {b.giai_thich ? <p className="text-body text-ink">{b.giai_thich}</p> : null}
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-body tabular-nums text-ink">
        {doi.length
          ? doi.map(o => <span key={o.ma}>{o.ten} <b className="font-semibold">{coDau(b.chenh[o.ma])}</b></span>)
          : <span className="text-ink-muted">Bốn số không đổi</span>}
      </p>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-meta tabular-nums text-ink-muted">
          Sau đó: {BON_SO.map(o => `${o.ten.toLowerCase()} ${tien(b.sau[o.ma])}`).join(" · ")}
        </p>
        {b.ngay_kham
          ? onXemLuot
            ? <Button size="sm" variant="ghost" onClick={onXemLuot}>Xem lượt {ngay(b.ngay_kham)}</Button>
            : <span className="text-meta text-ink-muted">Lượt {ngay(b.ngay_kham)}</span>
          : null}
      </div>
    </li>
  );
}

function NoiDung({ so }: { so: So }) {
  const goc = useId();
  const coPhieu = new Set(so.phieu.map(p => p.visit_id));
  const toiLuot = (v: string) => {
    const o = document.getElementById(`${goc}-${v}`);
    o?.scrollIntoView({ block: "start" });
    o?.focus({ preventScroll: true });
  };
  return (
    <div className="space-y-6">
      <BonSoHienTai so={so.so_du} />
      <section className="space-y-3">
        <h3 className="text-title font-semibold text-ink">Phiếu theo lượt khám</h3>
        <p className="text-meta text-ink-muted">“Còn thiếu” tính cả việc khách đã chọn mà chưa làm; “Còn nợ” ở trên chỉ tính việc đã làm.</p>
        {so.luot.bi_cat ? (
          <p className="rounded-chip bg-warning-bg p-2 text-meta text-warning">
            Đang xem {so.luot.dang_xem} trong {so.luot.tong} lượt: các lượt còn tiền chưa xong và lượt mới nhất.
          </p>
        ) : null}
        {so.phieu.length
          ? so.phieu.map(p => <PhieuLuot key={p.visit_id} p={p} id={`${goc}-${p.visit_id}`} />)
          : <p className="text-body text-ink-muted">Khách chưa có khoản tiền nào.</p>}
      </section>
      <section className="space-y-1">
        <h3 className="text-title font-semibold text-ink">Lịch sử biến động</h3>
        {so.dong_so.bi_cat ? (
          <p className="rounded-chip bg-warning-bg p-2 text-meta text-warning">
            Đang xem {so.dong_so.dang_xem} dòng mới nhất trong {so.dong_so.tong} dòng.
          </p>
        ) : null}
        {so.bien_dong.length ? (
          <ul className="divide-y divide-hairline">
            {so.bien_dong.map(b => (
              <DongBienDong key={b.id} b={b}
                onXemLuot={b.visit_id && coPhieu.has(b.visit_id) ? () => toiLuot(b.visit_id as string) : null} />
            ))}
          </ul>
        ) : <p className="text-body text-ink-muted">Chưa có biến động nào.</p>}
      </section>
    </div>
  );
}

/** Khung trượt bên phải; điện thoại thì phủ hết màn. `<dialog>` giữ tiêu điểm bên
 *  trong và trả về nút vừa bấm khi đóng (cùng cách `HopChiTiet`). */
export default function SoKhach({ khachId, tenKhach, onDong }: {
  khachId: string; tenKhach: string; onDong: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [so, setSo] = useState<So | string | null>(null);
  useEffect(() => {
    const dialog = ref.current;
    const cuonCu = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog?.showModal();
    return () => { dialog?.close(); document.body.style.overflow = cuonCu; };
  }, []);
  useEffect(() => {
    let huy = false;
    void docSo(khachId).then(kq => { if (!huy) setSo(kq); });
    return () => { huy = true; };
  }, [khachId]);
  const phu = so && typeof so !== "string" ? [so.ma_khach, so.so_dien_thoai].filter(Boolean).join(" · ") : "";
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={onDong}
      onClick={e => { if (e.target === ref.current) onDong(); }}
      className="my-0 ml-auto mr-0 h-dvh max-h-dvh w-full max-w-2xl overflow-y-auto overscroll-contain bg-surface text-body text-ink ring-1 ring-line backdrop:bg-ink/30">
      <header className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-hairline bg-surface p-4">
        <div className="min-w-0">
          <h2 id={id} className="break-words text-title font-semibold">Sổ tiền của {tenKhach}</h2>
          {phu ? <p className="text-meta text-ink-muted">{phu}</p> : null}
        </div>
        <Button size="lg" onClick={onDong}>Đóng</Button>
      </header>
      <div className="p-4">
        {so === null ? <p role="status" className="text-ink-muted">Đang tải…</p>
          : typeof so === "string" ? <p role="alert" className="rounded-control bg-danger-bg p-3 text-danger">{so}</p>
            : <NoiDung so={so} />}
      </div>
    </dialog>
  );
}
