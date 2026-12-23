"use client";

// Khối 1 — Doanh thu: theo nhóm, theo từng dịch vụ, và dịch vụ khách đã chốt.

import { useState } from "react";
import Button from "@/components/ui/Button";
import BangSo, { SoBam, type DongSo } from "./BangSo";
import { TEN_NHOM, useDoc, type BaoCao, type DaChot, type KhoiChot, type Mo, type OGiaGoc } from "./kieu";

const O_GIA: readonly [keyof OGiaGoc, string][] = [
  ["gia_goc", "Giá gốc"], ["giam_gia", "Giảm giá"], ["tra_lai", "Trả lại"], ["thuan", "Doanh thu thuần"],
];

function OChot({ nhan, giai, khoi, onMo }: { nhan: string; giai: string; khoi: KhoiChot; onMo: (m: Mo) => void }) {
  return (
    <div className="space-y-1 rounded-control bg-surface-sunken p-3">
      <p className="text-meta text-ink-muted">{nhan}</p>
      <p className="text-title font-semibold text-ink">
        <SoBam nhan={nhan} o={{ so: khoi.tong, onBam: () => onMo({ loai: "chot", tieuDe: nhan, khoi }) }} />
      </p>
      <p className="text-meta text-ink-muted">
        {khoi.so_dong} dịch vụ{khoi.so_chua_gia > 0 ? `, trong đó ${khoi.so_chua_gia} chưa có giá nên chưa cộng` : ""}. {giai}
      </p>
    </div>
  );
}

function DaChotKhoi({ q, onMo }: { q: string; onMo: (m: Mo) => void }) {
  const { data, loi } = useDoc<DaChot>(`/api/tai-chinh/bao-cao/da-chot?${q}`);
  return (
    <div className="space-y-2">
      <h3 className="text-body font-semibold text-ink">Dịch vụ khách đã chốt (chưa phải doanh thu)</h3>
      {loi ? <p role="alert" className="rounded-control bg-danger-bg p-3 text-body text-danger">{loi}</p> : null}
      {!data && !loi ? <p role="status" className="text-body text-ink-muted">Đang tải…</p> : null}
      {data ? (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <OChot nhan="Giá trị dịch vụ chốt mới" khoi={data.chot_moi} onMo={onMo}
            giai="Khách chốt trong khoảng ngày đang xem, giá sau giảm. Dịch vụ chốt rồi huỷ sau vẫn tính." />
          <OChot nhan="Đã chốt, chưa thực hiện" khoi={data.chua_lam} onMo={onMo}
            giai="Số hiện tại, không theo khoảng ngày. Chưa làm xong và chưa huỷ." />
        </div>
      ) : null}
    </div>
  );
}

export default function KhoiDoanhThu({ bc, q, onMo }: { bc: BaoCao; q: string; onMo: (m: Mo) => void }) {
  const [nhom, setNhom] = useState<string | null>(null);
  const cacO = (ten: string, o: OGiaGoc, ma?: string) => O_GIA.map(([k, nhan]) => ({
    so: o[k], moTa: `${ten}, ${nhan}`,
    onBam: () => onMo({ loai: "doanh_thu", tieuDe: `${nhan} — ${ten}`, o: k, nhom: ma }),
  }));
  const dongNhom: DongSo[] = Object.entries(bc.gia_goc.theo_nhom).map(([ma, o]) => ({
    khoa: ma, ten: TEN_NHOM[ma] ?? ma, so: cacO(TEN_NHOM[ma] ?? ma, o, ma), dangChon: nhom === ma,
    onTen: () => setNhom(cu => (cu === ma ? null : ma)),
  }));
  const hien = nhom ? bc.theo_dich_vu.filter(d => d.nhom === nhom) : bc.theo_dich_vu;
  return (
    <section className="space-y-4 rounded-card bg-surface p-4 ring-1 ring-hairline">
      <div className="space-y-1">
        <h2 className="text-emph font-semibold text-ink">1. Doanh thu</h2>
        <p className="text-meta text-ink-muted">Ghi khi dịch vụ làm xong (thuốc, vật tư: khi thu tiền), không phải lúc khách trả tiền. Giá gốc − giảm giá − trả lại = doanh thu thuần. Làm trước, thu sau mà được giảm giá: phần giảm trừ vào ngày thu, số của ngày làm giữ nguyên. Dịch vụ giảm hết 100% và trả tiền trước thì không vào bảng này. Bấm tên nhóm để lọc dịch vụ bên dưới, bấm số để xem từng dòng.</p>
      </div>
      <BangSo nhan="Doanh thu theo nhóm" cot={["Nhóm", ...O_GIA.map(([, nhan]) => nhan)]}
        dong={[...dongNhom, { khoa: "tong", ten: "Tổng doanh thu", dam: true, so: cacO("Tổng doanh thu", bc.gia_goc.tong) }]} />

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-body font-semibold text-ink">
            Theo từng dịch vụ{nhom ? ` — ${TEN_NHOM[nhom] ?? nhom}` : ""} ({hien.length})
          </h3>
          {nhom ? <Button size="lg" onClick={() => setNhom(null)}>Xem tất cả nhóm</Button> : null}
        </div>
        {bc.khop_dich_vu ? null : (
          <p role="alert" className="rounded-control bg-danger-bg p-3 text-body text-danger">
            Tổng các dịch vụ không bằng tổng doanh thu. Báo người phụ trách hệ thống kiểm sổ.
          </p>
        )}
        {hien.length === 0 ? <p className="text-body text-ink-muted">Chưa có doanh thu trong khoảng ngày này.</p> : (
          <BangSo nhan="Doanh thu theo dịch vụ" cot={["Dịch vụ", "Số lần ghi nhận", "Doanh thu thuần"]}
            dong={hien.map(d => ({
              khoa: d.khoa, ten: d.ten,
              phu: `${TEN_NHOM[d.nhom] ?? d.nhom}${d.so_lan_dao > 0 ? ` · ${d.so_lan_dao} lần hoàn tác` : ""}`,
              so: [
                { so: d.so_lan, chu: String(d.so_lan) },
                { so: d.thuan, moTa: d.ten, onBam: () => onMo({ loai: "dich_vu", tieuDe: d.ten, khoa: d.khoa }) },
              ],
            }))} />
        )}
      </div>
      <DaChotKhoi q={q} onMo={onMo} />
    </section>
  );
}
