"use client";

// Tiền lẻ được cấp đầu ca để thối lại. Không phải tiền thu, không bắt buộc ghi. Ghi rồi
// thì màn nói ngăn kéo phải có bao nhiêu tiền mặt — số do máy chủ tính.

import { useState } from "react";

import Button from "@/components/ui/Button";
import ONhap from "@/components/ui/ONhap";
import { fmtDateTime } from "@/lib/datetime";
import { tien } from "@/lib/hinh-thuc-thu";
import { NHAN, type MaCa } from "@/lib/soat-gio-ca";

export type TienLe = {
  nguoi_id: string; ten: string | null; ngay: string; ca: string; so_tien: number;
  ghi_chu: string | null; luc: string; thuc_thu_tien_mat: number; phai_co: number;
};

const tenCa = (ca: string) => NHAN[ca as MaCa] ?? ca;

export default function TienLeDauCa({ ds, ghiDuoc, quay, coSo, nhieuNgay, onXong }: {
  ds: TienLe[]; ghiDuoc: boolean; quay: "dich_vu" | "thuoc"; coSo?: string; nhieuNgay: boolean;
  onXong: () => void;
}) {
  const [so, setSo] = useState("");
  const [dang, setDang] = useState(false);
  const [bao, setBao] = useState<{ loi: boolean; cau: string } | null>(null);

  async function gui(soTien: number | null) {
    setDang(true);
    setBao(null);
    try {
      const r = await fetch("/api/cashier/tien-le", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: quay, so_tien: soTien, ...(coSo ? { co_so: coSo } : {}) }),
      });
      const d = (await r.json().catch(() => null)) as { ca?: string; message?: string; error?: string } | null;
      if (!r.ok) {
        setBao({ loi: true, cau: d?.message ?? d?.error ?? "Chưa ghi được tiền lẻ đầu ca." });
        return;
      }
      setSo("");
      const ca = tenCa(d?.ca ?? "").toLowerCase();
      setBao({ loi: false, cau: soTien === null ? `Đã bỏ tiền lẻ của ${ca}.` : `Đã ghi tiền lẻ của ${ca}.` });
      onXong();
    } catch {
      setBao({ loi: true, cau: "Mất kết nối, chưa ghi được." });
    } finally {
      setDang(false);
    }
  }

  return (
    <div className="space-y-2 border-t border-hairline pt-3">
      <h3 className="text-body font-semibold text-ink">Tiền lẻ đầu ca</h3>
      <p className="text-meta text-ink-muted">
        Khoản tiền lẻ được cấp để trả lại tiền thừa cho khách. Không tính vào tiền thu. Không bắt buộc ghi.
      </p>
      {ds.length > 0 ? (
        <ul className="divide-y divide-hairline">
          {ds.map(k => (
            <li key={`${k.nguoi_id}-${k.ngay}-${k.ca}`} className="flex flex-wrap items-center justify-between gap-2 py-2 text-body text-ink">
              <span className="min-w-0">
                {k.ten ?? "Không rõ người"} · {tenCa(k.ca)}{nhieuNgay ? ` · ${k.ngay.split("-").reverse().join("/")}` : ""}
                <span className="block text-meta text-ink-muted">
                  Tiền lẻ {tien(k.so_tien)} + tiền mặt thực thu {tien(k.thuc_thu_tien_mat)} · ghi lúc {fmtDateTime(k.luc)}
                </span>
              </span>
              <span className="text-right">
                <span className="block text-meta text-ink-muted">Ngăn kéo phải có</span>
                <span className="font-semibold tabular-nums">{tien(k.phai_co)}</span>
              </span>
            </li>
          ))}
        </ul>
      ) : ghiDuoc ? null : (
        <p className="text-body text-ink">
          Chưa có khoản nào. Thu ngân tự ghi ở đây khi đang trong ca; ghi rồi sẽ thấy ngăn kéo phải có bao nhiêu tiền mặt.
        </p>
      )}
      {ghiDuoc ? (
        <form className="flex flex-wrap items-center gap-2" onSubmit={e => { e.preventDefault(); if (so) void gui(Number(so)); }}>
          <ONhap inputMode="numeric" autoComplete="off" aria-label="Số tiền lẻ đầu ca" placeholder="Số tiền lẻ, vd 500.000"
            className="w-52 text-right tabular-nums" value={so ? Number(so).toLocaleString("vi-VN") : ""}
            onChange={e => setSo(e.target.value.replace(/\D/g, "").slice(0, 9))} />
          <Button type="submit" variant="secondary" size="lg" disabled={dang || !so}>
            {dang ? "Đang ghi…" : ds.length > 0 ? "Ghi lại" : "Ghi tiền lẻ"}
          </Button>
          {ds.length > 0 ? (
            <Button type="button" variant="ghost" size="lg" disabled={dang} onClick={() => void gui(null)}>Bỏ khoản của ca này</Button>
          ) : null}
        </form>
      ) : null}
      {bao ? <p role={bao.loi ? "alert" : "status"} className={`text-meta ${bao.loi ? "text-danger" : "text-ink-muted"}`}>{bao.cau}</p> : null}
    </div>
  );
}
