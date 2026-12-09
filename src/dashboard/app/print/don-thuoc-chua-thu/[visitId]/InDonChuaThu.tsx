"use client";

// Bản in khổ A4 (`KieuInA4` dùng chung), thuốc trong bảng Tên · Đơn giá · Số lượng ·
// Thành tiền — không in cách dùng / lưu ý (Tuyền 09/12/2026). Dòng + giá + tổng là
// ĐÚNG hoá đơn quầy thu đang thấy (máy chủ `thuoc.don_chua_thu`); dòng hết hàng in
// kèm lý do, không giá. Chữ "CHƯA THU TIỀN" to ở đầu và cuối — bản này không phải
// phiếu thu.

import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";

import { DauTrangIn, KhoiBenhNhanIn, dongSoLuot } from "../../KhoiIn";
import KieuInA4 from "../../KieuInA4";

interface DongIn {
  ten: string;
  so_luong: number;
  don_vi: string | null;
  don_gia: number | null;
  thanh_tien: number | null;
  ly_do_khoa: string | null;
}

interface DonChuaThu {
  luc: string;
  phong_kham: string | null;
  co_so: string | null;
  dia_chi: string | null;
  khach: string | null;
  ma_bn: string | null;
  so_booking: number | null;
  so_tiep_don: number | null;
  bac_si: string | null;
  dong: DongIn[];
  tong: number;
}

const tien = (n: number) => `${n.toLocaleString("vi-VN")}đ`;

export default function InDonChuaThu({ visitId }: { visitId: string }) {
  const [p, setP] = useState<DonChuaThu | null>(null);
  const [loi, setLoi] = useState<string | null>(null);

  useEffect(() => {
    let huy = false;
    void (async () => {
      const r = await fetch(`/api/cashier?xem=don-chua-thu&id=${encodeURIComponent(visitId)}`, {
        cache: "no-store",
      });
      const d = (await r.json().catch(() => null)) as (DonChuaThu & { message?: string; error?: string }) | null;
      if (huy) return;
      if (!r.ok || !d) setLoi(d?.message ?? d?.error ?? "Không đọc được đơn thuốc.");
      else setP(d);
    })();
    return () => {
      huy = true;
    };
  }, [visitId]);

  if (loi) return <p className="p-8 text-body text-danger">{loi}</p>;
  if (!p) return <p className="p-8 text-body text-ink-muted">Đang tải đơn thuốc…</p>;
  const luc = new Date(p.luc).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
  const o = "border border-line px-2 py-1";
  return (
    <main className="in-a4 mx-auto w-full max-w-3xl bg-surface p-8 text-body text-ink print:max-w-none print:p-0">
      <KieuInA4 />
      <div className="mb-6 flex gap-2 print:hidden">
        <Button type="button" variant="primary" onClick={() => window.print()}>
          In / tải PDF
        </Button>
        <Button type="button" variant="ghost" onClick={() => window.close()}>
          Đóng
        </Button>
      </div>
      {/* Cùng khuôn phiếu khám / phiếu kết quả A4 (Tuyền 09/12/2026): đầu trang +
          khối khách dùng chung, bảng kẻ ô. */}
      <DauTrangIn
        phongKham={p.phong_kham}
        coSo={p.co_so}
        diaChi={p.dia_chi}
        tieuDe="Đơn thuốc"
        phai={[
          p.ma_bn ? `Mã khách ${p.ma_bn}` : null,
          dongSoLuot(p.so_booking, p.so_tiep_don),
          `In lúc ${luc}`,
        ]}
      />
      <p className="mt-3 border-2 border-ink py-1 text-center text-title font-bold uppercase">Chưa thu tiền</p>
      <KhoiBenhNhanIn
        dong={[
          { nhan: "Họ tên", gia: p.khach ? <b>{p.khach}</b> : null },
          { nhan: "Bác sĩ", gia: p.bac_si },
        ]}
      />
      {p.dong.length === 0 ? (
        <p className="mt-4 text-ink-muted">Đơn không còn thuốc nào.</p>
      ) : (
        <table className="mt-4 w-full border-collapse">
          <thead>
            <tr>
              <th className={`${o} text-left font-semibold`}>Tên thuốc</th>
              <th className={`${o} w-32 text-right font-semibold`}>Đơn giá</th>
              <th className={`${o} w-28 text-right font-semibold`}>Số lượng</th>
              <th className={`${o} w-32 text-right font-semibold`}>Thành tiền</th>
            </tr>
          </thead>
          <tbody>
            {p.dong.map((d, i) => (
              <tr key={i} className="align-top">
                <td className={o}>
                  {d.ten}
                  {d.ly_do_khoa ? <span className="block text-meta font-semibold">{d.ly_do_khoa}</span> : null}
                </td>
                <td className={`${o} text-right tabular-nums`}>{d.don_gia != null ? tien(d.don_gia) : "—"}</td>
                <td className={`${o} text-right tabular-nums`}>
                  {d.so_luong.toLocaleString("vi-VN")}
                  {d.don_vi ? ` ${d.don_vi}` : ""}
                </td>
                <td className={`${o} text-right tabular-nums`}>{d.thanh_tien != null ? tien(d.thanh_tien) : "—"}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan={3} className={`${o} text-right font-semibold`}>
                Tạm tính
              </td>
              <td className={`${o} text-right font-semibold tabular-nums`}>{tien(p.tong)}</td>
            </tr>
          </tfoot>
        </table>
      )}
      {p.dong.length === 0 ? <p className="mt-3 text-right font-semibold">Tạm tính {tien(p.tong)}</p> : null}
      <p className="in-giu mt-6 text-center font-bold uppercase">Chưa thu tiền — không phải phiếu thu</p>
    </main>
  );
}
