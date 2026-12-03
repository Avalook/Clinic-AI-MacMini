"use client";

import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { docKho, soKho, tienVnd } from "../../(dashboard)/pharmacy/inventory/gui-kho";
import { gioIn, KhoiBenhNhanIn, ngayIn } from "../KhoiIn";
import KieuInA4 from "../KieuInA4";

interface PhieuIn {
  id: string;
  ma_phieu: string;
  tao_luc: string;
  noi_ve: "QUAY" | "KHO" | null;
  nguoi_tao: string | null;
  khach: string | null;
  sdt: string | null;
  tong_tien: number;
  dong: {
    drug_return_id: string;
    ten: string | null;
    bien_the: string | null;
    lo: string;
    don_vi: string | null;
    so_luong: string | number;
    tien: number | null;
    giao_luc: string | null;
  }[];
}

const NOI = { QUAY: "Quầy thuốc", KHO: "Kho" } as const;

export default function InPhieuHoanThuoc({ phieu, luot }: { phieu: string; luot: string }) {
  const [ds, setDs] = useState<PhieuIn[] | null>(null);
  const [loi, setLoi] = useState<string | null>(null);

  useEffect(() => {
    let huy = false;
    void docKho<{ items: PhieuIn[] }>(
      "khach-tra-phieu-in",
      phieu ? { phieu_id: phieu } : { visit_id: luot },
    ).then((kq) => {
      if (huy) return;
      if (kq.ok) setDs(kq.data.items);
      else setLoi(kq.loi);
    });
    return () => {
      huy = true;
    };
  }, [phieu, luot]);

  if (loi) return <p className="p-8 text-body text-danger">{loi}</p>;
  if (!ds) return <p className="p-8 text-body text-ink-muted">Đang tải phiếu…</p>;
  return (
    <main className="mx-auto w-full max-w-3xl bg-surface p-6 text-body text-ink print:max-w-none print:p-0">
      <KieuInA4 />
      <div className="mb-4 flex gap-2 print:hidden">
        <Button type="button" variant="primary" onClick={() => window.print()}>
          In / tải PDF
        </Button>
        <Button type="button" variant="ghost" onClick={() => window.close()}>
          Đóng
        </Button>
      </div>
      {ds.map((p) => (
        <article key={p.id} className="in-giu mb-8 break-after-page last:break-after-auto">
          <header className="border-b-2 border-ink pb-3 text-center">
            <h1 className="font-semibold uppercase">Phiếu hoàn thuốc</h1>
            <p className="text-meta text-ink-muted">{p.ma_phieu}</p>
          </header>
          <KhoiBenhNhanIn
            dong={[
              { nhan: "Khách", gia: p.khach },
              { nhan: "SĐT", gia: p.sdt },
              { nhan: "Ngày trả", gia: ngayIn(p.tao_luc) },
              { nhan: "Giờ trả", gia: gioIn(p.tao_luc) },
              { nhan: "Nhập về", gia: p.noi_ve ? NOI[p.noi_ve] : null },
              { nhan: "Người ghi nhận", gia: p.nguoi_tao },
            ]}
          />
          <table className="mt-4 w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-ink">
                <th className="py-1 pr-2">Thuốc</th>
                <th className="py-1 pr-2">Lô</th>
                <th className="py-1 pr-2">Đơn gốc</th>
                <th className="py-1 pr-2 text-right">Số lượng</th>
                <th className="py-1 text-right">Tiền trả lại</th>
              </tr>
            </thead>
            <tbody>
              {p.dong.map((d) => (
                <tr key={d.drug_return_id} className="border-b border-line">
                  <td className="py-1 pr-2">
                    {d.ten}
                    {d.bien_the ? ` (${d.bien_the})` : ""}
                  </td>
                  <td className="py-1 pr-2">{d.lo}</td>
                  <td className="py-1 pr-2">{d.giao_luc ? `giao ${ngayIn(d.giao_luc)}` : "—"}</td>
                  <td className="py-1 pr-2 text-right">
                    {soKho(d.so_luong)} {d.don_vi ?? ""}
                  </td>
                  <td className="py-1 text-right">{tienVnd(d.tien)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={4} className="py-2 pr-2 text-right font-semibold">
                  Tổng tiền trả lại
                </td>
                <td className="py-2 text-right font-semibold">{tienVnd(p.tong_tien)}</td>
              </tr>
            </tfoot>
          </table>
          {/* Tuyền 03/12: hai bên ký là khách hàng và người ghi nhận phiếu (tài khoản
              bấm Ghi nhận) — điền sẵn tên, chừa chỗ ký ở giữa. */}
          <div className="mt-10 grid grid-cols-2 text-center">
            <p>
              Khách hàng
              <span className="block text-meta text-ink-muted">(ký, ghi rõ họ tên)</span>
              <span className="mt-16 block font-medium">{p.khach ?? ""}</span>
            </p>
            <p>
              Người ghi nhận
              <span className="block text-meta text-ink-muted">(ký, ghi rõ họ tên)</span>
              <span className="mt-16 block font-medium">{p.nguoi_tao ?? ""}</span>
            </p>
          </div>
        </article>
      ))}
    </main>
  );
}
