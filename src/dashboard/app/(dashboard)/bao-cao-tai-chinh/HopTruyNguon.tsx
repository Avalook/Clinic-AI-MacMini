"use client";

// Hộp truy ngược: bấm một con số ở Báo cáo tài chính → các dòng nguồn cộng ra nó.

import Link from "next/link";
import type { ReactNode } from "react";
import HopChiTiet from "@/components/ui/HopChiTiet";
import NutInPhieu from "@/components/ui/NutInPhieu";
import { fmtDateTime } from "@/lib/datetime";
import { tien } from "@/lib/hinh-thuc-thu";
import NutXemLuot from "../_lam-viec/NutXemLuot";
import { useDoc, type DanhSach, type DongDoanhThu, type DongTien, type Khach, type KhachNghiaVu, type Mo } from "./kieu";

function TenKhach({ k }: { k: Khach }) {
  const ten = `${k.ten_khach ?? "Không rõ khách"}${k.ma_khach ? ` · ${k.ma_khach}` : ""}`;
  return k.khach_id
    ? <Link href={`/customers?selected=${encodeURIComponent(k.khach_id)}`} className="font-medium text-brand-700 hover:underline">{ten}</Link>
    : <span className="font-medium">{ten}</span>;
}

/** Một dòng nguồn: bên trái là việc gì, bên phải số tiền + nút xem phiếu, xem lượt. */
function Dong({ trai, phu, so, visitId, phieu }: { trai: ReactNode; phu: ReactNode; so: string; visitId: string | null; phieu?: ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2">
      <span className="min-w-0 flex-1 basis-60">
        {trai}
        <span className="block text-meta text-ink-muted">{phu}</span>
      </span>
      <span className="flex flex-wrap items-center gap-2">
        <span className="mr-1 font-semibold tabular-nums">{so}</span>
        {phieu}
        {visitId ? <NutXemLuot visitId={visitId} nhan="Xem lượt" variant="secondary" /> : null}
      </span>
    </li>
  );
}

function Khung({ ds, donVi, children }: { ds: DanhSach<unknown>; donVi: string; children: ReactNode }) {
  return (
    <div className="space-y-3">
      <p className="text-body text-ink">
        {ds.so_dong} {donVi} · tổng <strong className="tabular-nums">{tien(ds.tong)}</strong>
      </p>
      {ds.bi_cat ? (
        <p role="status" className="rounded-control bg-warning-bg p-3 text-body text-warning">
          Chỉ hiện {ds.dong.length} trong {ds.so_dong} {donVi}. Tổng ở trên vẫn tính đủ. Chọn khoảng ngày ngắn hơn để xem hết.
        </p>
      ) : null}
      {ds.so_dong === 0 ? <p className="text-body text-ink-muted">Không có dòng nào.</p>
        : <ul className="divide-y divide-hairline">{children}</ul>}
    </div>
  );
}

function DanhSachTai<T>({ url, donVi, ve }: { url: string; donVi: string; ve: (d: T, i: number) => ReactNode }) {
  const { data, loi } = useDoc<DanhSach<T>>(url);
  if (loi) return <p role="alert" className="rounded-control bg-danger-bg p-3 text-body text-danger">{loi}</p>;
  if (!data) return <p role="status" className="text-body text-ink-muted">Đang tải…</p>;
  return <Khung ds={data} donVi={donVi}>{data.dong.map(ve)}</Khung>;
}

const veDoanhThu = (d: DongDoanhThu, i: number) => (
  <Dong key={i} trai={<TenKhach k={d} />} so={tien(d.so_tien)} visitId={d.visit_id}
    phu={`${d.dich_vu} · ${fmtDateTime(d.luc)} · ${d.nhan}${d.su_kien ? ` · ${d.su_kien}` : ""}`} />
);

const phieuCua = (d: DongTien) => (
  <>
    {d.phieu_hoan_id ? <NutInPhieu href={`/print/phieu-thu/${encodeURIComponent(d.phieu_hoan_id)}?loai=hoan`}>Phiếu hoàn</NutInPhieu> : null}
    <NutInPhieu href={`/print/phieu-thu/${encodeURIComponent(d.phieu_id)}?loai=thu`}>Phiếu thu</NutInPhieu>
  </>
);

const veTien = (d: DongTien, i: number) => (
  <Dong key={i} trai={<TenKhach k={d} />} so={tien(d.so_tien)} visitId={d.visit_id} phieu={phieuCua(d)}
    phu={`${fmtDateTime(d.luc)} · ${d.nhan} · ${d.hinh_thuc}${d.tai_khoan ? ` · ${d.tai_khoan}` : ""}`} />
);

const veNghiaVu = (k: KhachNghiaVu, i: number) => (
  <li key={i} className="space-y-1 py-2">
    <p className="flex flex-wrap items-center justify-between gap-2">
      <TenKhach k={k} />
      <span className="font-semibold tabular-nums">{tien(k.so_tien)}</span>
    </p>
    <ul className="border-t border-hairline pl-3">
      {k.cac_phan.map((p, j) => (
        <Dong key={j} trai={p.nguon} so={tien(p.so_tien)} visitId={p.visit_id}
          phu={`${fmtDateTime(p.luc)}${p.su_kien ? ` · ${p.su_kien}` : ""}`} />
      ))}
    </ul>
  </li>
);

export default function HopTruyNguon({ mo, tu, den, onDong, cuaTien }: {
  mo: Mo; tu: string; den: string; onDong: () => void;
  /** Màn khác (quầy, báo cáo cuối ngày) đọc ô tiền ở cửa của mình, đúng phạm vi được xem. */
  cuaTien?: (them: Record<string, string>) => string;
}) {
  const url = (cua: string, them: Record<string, string>) =>
    cua === "tien" && cuaTien ? cuaTien(them)
      : `/api/tai-chinh/bao-cao/${cua}?${new URLSearchParams({ tu, den, ...them })}`;
  return (
    <HopChiTiet tieuDe={mo.tieuDe} onDong={onDong}>
      {mo.loai === "dich_vu" ? (
        <DanhSachTai<DongDoanhThu> url={url("dich-vu", { khoa: mo.khoa })} donVi="dòng sổ" ve={veDoanhThu} />
      ) : mo.loai === "doanh_thu" ? (
        <DanhSachTai<DongDoanhThu> url={url("doanh-thu", { o: mo.o, nhom: mo.nhom ?? "" })} donVi="dòng sổ" ve={veDoanhThu} />
      ) : mo.loai === "nghia_vu" ? (
        <DanhSachTai<KhachNghiaVu> url={url("nghia-vu", { o: mo.o, moc: mo.moc })} donVi="khách" ve={veNghiaVu} />
      ) : mo.loai === "tra_no" ? (
        <DanhSachTai<DongTien> url={mo.url} donVi="lần trả nợ" ve={veTien} />
      ) : mo.loai === "tien" ? (
        <DanhSachTai<DongTien> donVi="khoản" ve={veTien} url={url("tien", {
          o: mo.o,
          ...(mo.hinhThuc !== undefined ? { hinh_thuc: mo.hinhThuc } : {}),
          ...(mo.taiKhoan !== undefined ? { tai_khoan: mo.taiKhoan } : {}),
          ...(mo.kind !== undefined ? { loai: mo.kind } : {}),
          ...(mo.nguoi !== undefined ? { nguoi: mo.nguoi } : {}),
        })} />
      ) : (
        <Khung ds={mo.khoi} donVi="dịch vụ">
          {mo.khoi.dong.map(d => (
            <Dong key={d.id} trai={d.ten ?? "Dịch vụ"} visitId={d.visit_id}
              so={d.so_tien === null ? "Chưa có giá" : tien(d.so_tien)}
              phu={<><TenKhach k={d} /> · {fmtDateTime(d.luc)} · {d.tinh_trang}</>} />
          ))}
        </Khung>
      )}
    </HopChiTiet>
  );
}
