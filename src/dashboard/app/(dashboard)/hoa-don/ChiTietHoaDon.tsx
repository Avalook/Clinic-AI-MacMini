"use client";

import HopChiTiet from "@/components/ui/HopChiTiet";
import { tenHinhThuc } from "@/lib/hinh-thuc-thu";
import { buttonClass } from "@/components/ui/Button";
import CongTyHoaDon from "./CongTyHoaDon";
import {
  TEN_SU_KIEN, TRANG_THAI, daTon, gio, ngayGio, tien,
  type DongHoaDon, type KhachHoaDon, type PhieuThu, type SuKien,
} from "./types";
import { sdtDoc } from "@/lib/sdt";

function DongChiTiet({ dong }: { dong: DongHoaDon[] }) {
  return <ul className="divide-y divide-hairline">
    {dong.map(d => <li key={d.id} className="flex flex-wrap justify-between gap-2 py-2">
      <span className="min-w-0 break-words">{d.ten} <span className="text-ink-muted">× {d.so_luong}</span>
        {d.da_bo ? <span className="ml-2 rounded-chip bg-surface-muted px-2 py-0.5 text-meta text-ink-soft">đã bỏ sau thu</span> : null}
        {d.phong ? <span className="block text-meta text-ink-muted">{d.phong}</span> : null}</span>
      <span className="text-right tabular-nums">{tien(d.thanh_tien)}
        {(d.giam_gia ?? 0) > 0 ? <span className="block text-meta text-ink-muted">Trước giảm: {tien(d.thanh_tien_truoc_giam ?? d.thanh_tien)} · Giảm: {tien(d.giam_gia ?? 0)}</span> : null}</span>
    </li>)}
    {!dong.length ? <li className="py-2 text-ink-muted">Không có dữ liệu chi tiết dòng.</li> : null}
  </ul>;
}

const MAU_SU_KIEN: Record<SuKien["loai"], string> = {
  DOI_HINH_THUC: "bg-info-bg text-info",
  BO_DICH_VU: "bg-surface-muted text-ink-soft",
  HOAN_TIEN: "bg-success-bg text-success",
  HUY_PHIEU: "bg-surface-muted text-ink-soft",
  HUY_CHO_CK: "bg-surface-muted text-ink-soft",
};
/** Vì sao một phiếu cần soi lại — chữ trung tính (không phải lỗi). `SO_TIEN_LECH`
 *  đã có dòng riêng "Ngân hàng báo nhận …" nên không lặp ở đây. */
const GHI_CHU_DOI_CHIEU: Record<string, string> = {
  HOA_DON_DOI: "hoá đơn đã đổi sau khi chuyển khoản",
  CHUA_GHI_BAN: "thuốc chưa ghi bán được",
};
function ghiChuDoiChieu(p: PhieuThu): string[] {
  return (p.doi_soat_ly_do ?? []).filter(m => m in GHI_CHU_DOI_CHIEU).map(m => GHI_CHU_DOI_CHIEU[m]);
}
const TEN_HOAN: Record<string, string> = {
  PENDING: "chờ trả", COMPLETED: "đã trả", FAILED: "thất bại", CANCELLED: "đã huỷ yêu cầu",
};

/** "Sau khi thu": mọi việc làm tiền của phiếu thay đổi sau lúc bấm thu, theo giờ. */
function SauKhiThu({ su }: { su: SuKien[] }) {
  if (!su.length) return <p className="mt-3 flex flex-wrap justify-between gap-2 border-t border-dashed border-line pt-3">
    <b>Sau khi thu</b><span className="text-meta text-ink-muted">Không có thay đổi tiền nào sau khi thu.</span>
  </p>;
  return <div className="mt-3 border-t border-dashed border-line pt-3">
    <b>Sau khi thu</b>
    <ul className="mt-1 divide-y divide-hairline">
      {su.map((e, i) => <li key={i} className="grid grid-cols-[4.5rem_1fr_auto] gap-2 py-2">
        <span className="text-meta tabular-nums text-ink-muted">{gio(e.luc)}</span>
        <span className="min-w-0">
          <span className={`mr-1 inline-block rounded-chip px-2 py-0.5 text-meta font-medium ${MAU_SU_KIEN[e.loai]}`}>
            {TEN_SU_KIEN[e.loai]}{e.loai === "HOAN_TIEN" && e.trang_thai ? ` · ${TEN_HOAN[e.trang_thai] ?? e.trang_thai}` : ""}
          </span>
          {[e.mo_ta, e.nguoi].filter(Boolean).join(" · ")}
          {e.ly_do ? <span className="block text-meta text-ink-muted">Lý do: {e.ly_do}</span> : null}
          {e.loai === "HUY_PHIEU" && e.sau_giay != null ? <span className="block text-meta text-ink-muted">huỷ sau {e.sau_giay < 120 ? `${e.sau_giay} giây` : `${Math.round(e.sau_giay / 60)} phút`} kể từ lúc thu</span> : null}
        </span>
        <span className="text-right font-semibold tabular-nums">
          {e.loai === "DOI_HINH_THUC" ? tien(e.so_tien) : e.so_tien < 0 ? `−${tien(-e.so_tien)}` : tien(e.so_tien)}
        </span>
      </li>)}
    </ul>
  </div>;
}

function Phieu({ phieu: p, so }: { phieu: PhieuThu; so: number }) {
  return <section className="rounded-card bg-surface p-4 ring-1 ring-hairline">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-emph font-semibold">
        <span className="mr-2 rounded-control bg-ink px-2 py-0.5 text-meta text-white">Phiếu {so}</span>
        {p.trang_thai === "CK_DA_HUY" ? "Chờ CK, huỷ lúc" : p.trang_thai === "CHO_CK" ? "Lập lúc" : "Thu lúc"}{" "}
        <span className="tabular-nums">{gio(p.trang_thai === "CK_DA_HUY" ? p.huy_luc : p.trang_thai === "CHO_CK" ? p.lap_luc : p.thu_luc)}</span> · {p.ma} · {p.kind === "thuoc" ? "Thuốc" : "Dịch vụ"}
      </h3>
      <span className="text-body font-semibold">{TRANG_THAI[p.trang_thai] ?? p.trang_thai}</span>
      <a className={buttonClass("secondary", "md")} href={`/print/phieu-thu/${encodeURIComponent(p.id)}`} target="_blank" rel="noopener noreferrer">Xem / in phiếu</a>
    </div>
    {ghiChuDoiChieu(p).length ? <p className="mt-2 text-meta text-ink-muted">Ghi chú: {ghiChuDoiChieu(p).join("; ")}.</p> : null}
    {p.so_tien_thuc_nhan != null ? <p className="mt-2 text-meta text-ink">Ngân hàng báo nhận <span className="tabular-nums">{tien(p.so_tien_thuc_nhan)}</span>{p.doi_soat_ly_do?.includes("SO_TIEN_LECH") ? " — khác số chuyển khoản của phiếu" : ""}.</p> : null}
    {p.trang_thai === "CK_DA_HUY" ? <p className="mt-2 text-meta text-ink-muted">Lần chờ chuyển khoản {tien(p.so_tien)} đã huỷ{p.nguoi_huy ? ` bởi ${p.nguoi_huy}` : ""}{p.ly_do_huy ? ` — “${p.ly_do_huy}”` : ""}; phần chuyển khoản chưa tính là đã thu.</p> : null}
    {p.trang_thai === "CHO_CK" ? <p className="mt-2 text-meta text-ink">Phiếu {tien(p.so_tien)}: đã nhận {tien(p.da_thu ?? 0)}, còn chờ chuyển khoản {tien(p.cho_ck ?? 0)} về.</p> : null}
    {p.thu_luc && p.thu_trong_ky === false ? <p className="mt-2 text-meta text-ink-muted">Phiếu thu ngoài kỳ đang xem, có xử lý sau thanh toán trong kỳ.</p> : null}
    {p.phan_ca_phieu ? <p className="mt-2 text-meta text-ink-muted">Đang lọc theo hình thức nên chỉ tính phần của hình thức đó. Cả phiếu là {tien(p.phan_ca_phieu.so_tien)}.</p> : null}
    <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
      <div><dt className="text-meta text-ink-muted">{p.trang_thai === "CK_DA_HUY" ? "Số tiền lần chờ" : "Tiền đã thu"}</dt><dd className="tabular-nums">{tien(p.trang_thai === "CHO_CK" ? (p.da_thu ?? 0) : p.so_tien)}</dd></div>
      <div><dt className="text-meta text-ink-muted">Thực thu</dt><dd className="tabular-nums">{tien(p.thu_rong)}</dd></div>
      <div><dt className="text-meta text-ink-muted">Hình thức</dt><dd>{p.nhan_hinh_thuc || (p.hinh_thuc ? tenHinhThuc(p.hinh_thuc) : "Không có dữ liệu")}</dd>
        {(p.chuyen_khoan ?? 0) > 0 ? <dd className="text-meta text-ink-muted">Chuyển khoản {tien(p.chuyen_khoan ?? 0)} vào {p.ten_tai_khoan ?? "Chưa phân loại"}</dd> : null}</div>
      <div><dt className="text-meta text-ink-muted">Người thu</dt><dd>{p.nguoi_thu || "Không có dữ liệu"}</dd></div>
    </dl>
    {p.giam_gia > 0 ? <p className="mt-3 rounded-control bg-surface-muted p-3">
      <b>Giảm giá {tien(p.giam_gia)}{p.kieu_giam === "PERCENT" ? ` (${p.gia_tri_giam}%)` : ""}</b> · trước giảm {tien(p.tong_truoc_giam)}
      <span className="block text-meta text-ink-muted">Lý do: {p.ly_do_giam || "Không có dữ liệu"} · {p.nguoi_giam || "—"} · {ngayGio(p.giam_luc)}</span>
    </p> : null}
    <SauKhiThu su={p.su_kien ?? []} />
    {!["DA_HUY", "CK_DA_HUY", "CHO_CK"].includes(p.trang_thai) ? <CongTyHoaDon paymentCycleId={p.id} /> : null}
    <h4 className="mt-4 text-meta font-semibold text-ink-muted">Dòng trên phiếu gốc</h4>
    <DongChiTiet dong={p.dong} />
    {p.hoan.length ? <div className="mt-2 flex flex-wrap gap-2">
      {p.hoan.map(h => <a key={h.id} className={buttonClass("secondary", "sm")} href={`/print/phieu-thu/${encodeURIComponent(h.id)}?loai=hoan`} target="_blank" rel="noopener noreferrer">In phiếu hoàn {h.ma}</a>)}
    </div> : null}
  </section>;
}

/** Vì sao còn tiền chưa trả lại — chữ trung tính, mã do máy chủ gắn. */
const LY_DO_THUA: Record<string, string> = {
  BO_CHI_DINH: "Chỉ định đã bỏ sau khi thu",
  KHONG_LAM: "Không làm sau khi thu",
  BO_DICH_VU_KHAM: "Bỏ dịch vụ khám sau khi thu",
  GUI_VI: "Khách trả dư, gửi vào ví",
  CHUA_LAM: "Đã thu, khách về mà chưa làm xong",
};
/** "2026-10-13" → "13/10". */
const ngayDM = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

export default function ChiTietHoaDon({ khach, onDong }: { khach: KhachHoaDon; onDong: () => void }) {
  // Phiếu 1, 2, 3… theo giờ BẤM THU (cũ trước) — người đối soát lần theo thứ tự.
  const moc = (p: PhieuThu) => p.thu_luc ?? p.huy_luc ?? p.lap_luc ?? "";
  const phieu = [...khach.phieu].sort((a, b) => moc(a).localeCompare(moc(b)));
  const ton = khach.viec_ton ?? [];
  // SĐT đi theo tên (27/10/2026); mã khách ở dòng dưới.
  const sdt = sdtDoc(khach.so_dien_thoai);
  return <HopChiTiet tieuDe={`Hoá đơn · ${khach.ten}${sdt ? ` · ${sdt}` : ""}`} onDong={onDong}>
    <p className="mb-4 text-meta text-ink-muted">{khach.ma_bn || "—"} · {khach.so_phieu} phiếu</p>
    <dl className="mb-4 grid grid-cols-2 gap-3 rounded-control bg-surface-muted p-3 sm:grid-cols-4">
      {([["Tổng tiền hàng", khach.tong_truoc_giam], ["Giảm giá", khach.giam_gia], ["Tiền đã thu", khach.da_thu], ["Thực thu", khach.thu_rong]] as const).map(([ten, so]) => <div key={ten}><dt className="text-meta text-ink-muted">{ten}</dt><dd className="tabular-nums font-semibold">{tien(so)}</dd></div>)}
      {(khach.chua_tra_lai ?? 0) > 0 ? <div><dt className="text-meta text-ink-muted">Chưa trả lại khách</dt><dd className="tabular-nums font-semibold">{tien(khach.chua_tra_lai ?? 0)}</dd></div> : null}
    </dl>
    {(khach.tien_thua ?? []).length || (khach.cho_hoan ?? 0) > 0 ? <div className="mb-4 rounded-control bg-surface-muted p-3">
      <b>Chưa trả lại khách</b>
      <ul className="mt-1">
        {(khach.tien_thua ?? []).map((d, i) => <li key={i} className="flex flex-wrap justify-between gap-2 py-1 text-body">
          <span>{d.ten} <span className="text-meta text-ink-muted">· {LY_DO_THUA[d.loai] ?? "Tiền thu chưa dùng"}{d.ly_do ? ` (${d.ly_do})` : ""}{d.luot_ngay ? ` · lượt ngày ${ngayDM(d.luot_ngay)}` : ""}</span></span>
          <span className="tabular-nums">{tien(d.so_tien)}</span>
        </li>)}
        {(khach.cho_hoan ?? 0) > 0 ? <li className="flex flex-wrap justify-between gap-2 py-1 text-body">
          <span>Khoản hoàn đang chờ xử lý</span><span className="tabular-nums">{tien(khach.cho_hoan)}</span>
        </li> : null}
      </ul>
    </div> : null}
    {ton.length ? <div className="mb-4 rounded-control bg-surface-muted p-3">
      <b>Việc còn tồn</b>
      <ul className="mt-1">{ton.map((v, i) => <li key={i} className="flex flex-wrap justify-between gap-2 py-1 text-body">
        <span>{v.ten_loai}{v.mo_ta ? ` · ${v.mo_ta}` : ""}</span>
        <span className="tabular-nums">{tien(v.so_tien)} <span className="text-meta text-ink-muted">· {daTon(v.luc)}</span></span>
      </li>)}</ul>
    </div> : null}
    <div className="space-y-4">{phieu.map((p, i) => <Phieu key={p.id} phieu={p} so={i + 1} />)}</div>
  </HopChiTiet>;
}
