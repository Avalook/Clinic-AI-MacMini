"use client";

// Bản in khổ hoá đơn 80mm (cùng `KIEU_HOA_DON` của phiếu thu). Dòng + giá + tổng là
// ĐÚNG hoá đơn quầy thu đang thấy (máy chủ `thuoc.don_chua_thu`); dòng hết hàng in
// kèm lý do, không giá. Chữ "CHƯA THU TIỀN" to ở đầu và cuối — bản này không phải
// phiếu thu.

import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";

import { KIEU_HOA_DON } from "../../phieu-thu/[id]/InPhieuThu";

interface DongIn {
  ten: string;
  so_luong: number;
  don_vi: string | null;
  don_gia: number | null;
  thanh_tien: number | null;
  cach_dung: string | null;
  luu_y: string | null;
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
  const luc = new Date(p.luc).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });
  const soLuot = [p.so_booking != null ? `#${p.so_booking}` : null, p.so_tiep_don != null ? String(p.so_tiep_don) : null]
    .filter(Boolean)
    .join(" · ");
  return (
    <main className="mx-auto w-full max-w-xs bg-surface p-4 text-body text-ink print:max-w-none print:p-0">
      <style>{KIEU_HOA_DON}</style>
      <div className="mb-4 flex gap-2 print:hidden">
        <Button type="button" variant="primary" onClick={() => window.print()}>
          In / tải PDF
        </Button>
        <Button type="button" variant="ghost" onClick={() => window.close()}>
          Đóng
        </Button>
      </div>
      <header className="text-center">
        <p className="font-semibold uppercase">{p.phong_kham ?? "Phòng khám"}</p>
        <p className="text-meta text-ink-muted">{[p.co_so, p.dia_chi].filter(Boolean).join(" · ")}</p>
        <h1 className="mt-3 text-emph font-semibold">ĐƠN THUỐC</h1>
        <p className="mt-1 border-2 border-ink py-1 text-title font-bold uppercase">Chưa thu tiền</p>
        <p className="mt-1 text-meta text-ink-muted">{luc}</p>
      </header>
      <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-meta">
        <dt className="text-ink-muted">Khách</dt>
        <dd>{p.khach ?? "—"}</dd>
        <dt className="text-ink-muted">Mã khách</dt>
        <dd>{p.ma_bn ?? "—"}</dd>
        {soLuot ? (
          <>
            <dt className="text-ink-muted">Booking · Check-in</dt>
            <dd>{soLuot}</dd>
          </>
        ) : null}
        {p.bac_si ? (
          <>
            <dt className="text-ink-muted">Bác sĩ</dt>
            <dd>{p.bac_si}</dd>
          </>
        ) : null}
      </dl>
      {p.dong.length === 0 ? (
        <p className="mt-4 text-meta text-ink-muted">Đơn không còn thuốc nào.</p>
      ) : (
        <ol className="mt-4 text-meta">
          {p.dong.map((d, i) => (
            <li key={i} className="border-b border-line py-1">
              <span className="flex justify-between gap-2">
                <span>
                  {i + 1}. {d.ten} × {d.so_luong.toLocaleString("vi-VN")}
                  {d.don_vi ? ` ${d.don_vi}` : ""}
                </span>
                <span className="shrink-0 tabular-nums">{d.thanh_tien != null ? tien(d.thanh_tien) : "—"}</span>
              </span>
              {d.cach_dung ? <span className="block">Cách dùng: {d.cach_dung}</span> : null}
              {d.luu_y ? <span className="block text-ink-muted">Lưu ý: {d.luu_y}</span> : null}
              {d.ly_do_khoa ? <span className="block font-semibold">{d.ly_do_khoa}</span> : null}
            </li>
          ))}
        </ol>
      )}
      <p className="mt-3 flex justify-between text-body font-semibold">
        <span>Tạm tính</span>
        <span className="tabular-nums">{tien(p.tong)}</span>
      </p>
      <p className="mt-4 text-center text-body font-bold uppercase">Chưa thu tiền — không phải phiếu thu</p>
    </main>
  );
}
