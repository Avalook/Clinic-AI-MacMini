"use client";

// Dòng tiền theo từng thu ngân: mỗi người một dòng, cột là tiền mặt / từng tài khoản /
// tổng, ba khối Đã thu · Hoàn, huỷ · Thực thu. Cột và dòng do máy chủ trả theo phát sinh.

import { useState } from "react";
import ThanhTab from "@/components/ui/ThanhTab";
import { SoBam } from "./BangSo";
import type { BangNguoiThu, KhoiThuNgan, Mo, OThuNgan } from "./kieu";

const KHOI: readonly [KhoiThuNgan, string][] = [
  ["thu", "Đã thu"], ["ra", "Hoàn, huỷ"], ["thuc_thu", "Thực thu"],
];
const O = "px-3 py-2 text-right align-top tabular-nums whitespace-nowrap";

export default function BangThuNgan({ ds, onMo }: { ds: BangNguoiThu[]; onMo: (m: Mo) => void }) {
  const [loai, setLoai] = useState<string | null>(null);
  const bang = ds.find(b => b.loai === loai) ?? ds[0];
  if (!bang) return null;

  const hang = (khoi: KhoiThuNgan, tenKhoi: string, ten: string, o: OThuNgan[], nguoi?: string) =>
    bang.cot.map((c, i) => {
      const so = o[i]?.[khoi] ?? { so_tien: 0, so_luong: 0 };
      const moTa = `${tenKhoi} — ${ten}, ${c.ten}`;
      return (
        <td key={`${c.hinh_thuc}-${c.tai_khoan}`} className={O}>
          <SoBam nhan={moTa} o={{
            so: so.so_tien, moTa,
            onBam: () => onMo({
              loai: "tien", tieuDe: moTa, o: khoi, kind: bang.loai, nguoi,
              hinhThuc: c.hinh_thuc ?? undefined, taiKhoan: c.tai_khoan ?? undefined,
            }),
          }} />
          <span className="block text-meta font-normal text-ink-muted">{so.so_luong} {bang.don_vi}</span>
        </td>
      );
    });

  return (
    <div className="space-y-2">
      <h3 className="text-body font-semibold text-ink">Theo từng thu ngân</h3>
      <p className="text-meta text-ink-muted">Tiền thu tính cho người thu phiếu; tiền hoàn, huỷ tính cho người bấm hoàn, huỷ. Khách trả cả tiền mặt và chuyển khoản được đếm ở mỗi cột, nhưng cột Tổng chỉ đếm một.</p>
      {ds.length > 1 ? (
        <ThanhTab nhan="Loại tiền" muc={ds.map(b => ({ ma: b.loai, nhan: b.ten }))} chon={bang.loai} onChon={setLoai} />
      ) : null}
      <div className="overflow-x-auto rounded-control ring-1 ring-hairline">
        <table className="w-full text-body text-ink" aria-label={`Dòng tiền theo thu ngân, ${bang.ten}`}>
          <thead>
            <tr className="border-b border-line text-meta text-ink-muted">
              <th scope="col" className="px-3 py-2 text-left font-normal">Người thu</th>
              {bang.cot.map(c => (
                <th key={`${c.hinh_thuc}-${c.tai_khoan}`} scope="col" className="px-3 py-2 text-right font-normal">{c.ten}</th>
              ))}
            </tr>
          </thead>
          {KHOI.map(([khoi, tenKhoi]) => {
            const dong = bang.dong.filter(d => d.o.some(o => o[khoi].so_tien !== 0));
            return (
              <tbody key={khoi} className="border-b border-line last:border-b-0">
                <tr className="bg-surface-sunken">
                  <th scope="rowgroup" colSpan={bang.cot.length + 1} className="px-3 py-2 text-left font-semibold">
                    {tenKhoi}{dong.length === 0 ? <span className="font-normal text-ink-muted"> — không có</span> : null}
                  </th>
                </tr>
                {dong.map(d => (
                  <tr key={d.nguoi_id ?? "khong-ro"} className="border-b border-hairline">
                    <th scope="row" className="min-w-40 px-3 py-2 text-left align-top font-normal">
                      {d.ten}
                      {d.vi_tri.length > 0 ? <span className="block text-meta text-ink-muted">{d.vi_tri.join(", ")}</span> : null}
                    </th>
                    {hang(khoi, tenKhoi, d.ten, d.o, d.nguoi_id ?? "")}
                  </tr>
                ))}
                {dong.length > 0 ? (
                  <tr className="font-semibold">
                    <th scope="row" className="px-3 py-2 text-left align-top">Tổng</th>
                    {hang(khoi, tenKhoi, "tất cả", bang.tong)}
                  </tr>
                ) : null}
              </tbody>
            );
          })}
        </table>
      </div>
    </div>
  );
}
