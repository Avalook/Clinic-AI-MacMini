"use client";

// Nợ và ví khách (tài chính chặng 3b–3c, M14 — Tuyền chốt 21/12/2026): quản lý xem khách
// còn nợ theo số ngày nợ, xoá nợ / khôi phục (có lý do, ghi ai bấm), đặt số ngày nhắc,
// xem ví khách và hoàn ví. Màn chỉ vẽ và gửi lệnh: số tiền, tuổi nợ, "cần nhắc", được
// xoá / khôi phục / hoàn hay không đều do máy chủ tính (`services/tai_chinh/doc/no_va_vi.py`).

import { useCallback, useEffect, useState } from "react";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import HopXacNhan from "@/components/ui/HopXacNhan";
import ONhap from "@/components/ui/ONhap";
import { docSoTien, tien } from "@/lib/hinh-thuc-thu";
import SoKhach from "./SoKhach";

type DongNo = {
  khach_id: string; ten_khach: string | null; ma_khach: string | null; so_dien_thoai: string | null;
  visit_id: string | null; ngay_kham: string | null; nguon: string; so_tien: number;
  tuoi_ngay: number; nhom_tuoi: string; can_nhac: boolean; co_the_xoa: boolean;
};
type DongXoa = {
  id: string; visit_id: string; ten_khach: string | null; ma_khach: string | null; so_tien: number;
  ly_do: string; luc: string; boi: string | null; con_hieu_luc: boolean; khoi_phuc_luc: string | null;
  khoi_phuc_boi: string | null; ly_do_khoi_phuc: string | null; co_the_khoi_phuc: boolean;
};
type DongVi = {
  khach_id: string; ten_khach: string | null; ma_khach: string | null; so_dien_thoai: string | null;
  visit_id: string | null; ngay_kham: string | null; nguon: string; so_tien: number; vi_khach: number;
  con_lai: number; co_the_hoan: boolean; hoan_toi_da: number; ly_do_khong: string | null;
  dang_thua: number | null; // gửi lại khi hoàn: máy chủ chặn nếu số đã đổi
};
type Data = {
  so_ngay_nhac: number; co_the_xu_ly: boolean; nhom_tuoi: string[]; no: DongNo[]; da_xoa: DongXoa[]; vi: DongVi[];
};
type Lenh = { loai: "xoa"; dong: DongNo } | { loai: "khoi_phuc"; dong: DongXoa } | { loai: "hoan_vi"; dong: DongVi };
const TIEU_DE: Record<Lenh["loai"], [string, string]> = {
  xoa: ["Xoá nợ của khách", "Xoá nợ"],
  khoi_phuc: ["Khôi phục nợ đã xoá", "Khôi phục"],
  hoan_vi: ["Hoàn tiền ví cho khách", "Hoàn ví"],
};

const ngayGio = (s: string) => new Date(s).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
const ngay = (s: string | null) => (s ? new Date(s).toLocaleDateString("vi-VN") : "—");

/** Dữ liệu màn, hoặc câu lỗi để hiện. */
async function docNoVaVi(): Promise<Data | string> {
  try {
    const r = await fetch("/api/tai-chinh/no-va-vi", { cache: "no-store" });
    const d = await r.json();
    if (!r.ok) return typeof d.error === "string" ? d.error : "Không đọc được sổ nợ.";
    return d as Data;
  } catch {
    return "Mất kết nối tới máy chủ.";
  }
}

export default function NoVaVi() {
  const [data, setData] = useState<Data | null>(null);
  const [loi, setLoi] = useState<string | null>(null);
  const [loc, setLoc] = useState<string | null>(null);
  const [soNgay, setSoNgay] = useState("");
  const [lenh, setLenh] = useState<Lenh | null>(null);
  const [lyDo, setLyDo] = useState("");
  const [soHoan, setSoHoan] = useState(""); // hoàn ví: khách lấy lại bao nhiêu
  const [dangChay, setDangChay] = useState(false);
  const [loiHop, setLoiHop] = useState<string | null>(null);
  const [vua, setVua] = useState<string | null>(null);
  const [xem, setXem] = useState<{ id: string; ten: string } | null>(null);

  const apDung = useCallback((kq: Data | string) => {
    if (typeof kq === "string") { setLoi(kq); return; }
    setData(kq); setSoNgay(String(kq.so_ngay_nhac)); setLoi(null);
  }, []);
  const tai = useCallback(async () => apDung(await docNoVaVi()), [apDung]);
  useEffect(() => {
    let huy = false;
    void docNoVaVi().then(kq => { if (!huy) apDung(kq); });
    return () => { huy = true; };
  }, [apDung]);

  const gui = async (method: string, url: string, body: unknown): Promise<string | null> => {
    let r: Response;
    try {
      r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } catch {
      return "Mất kết nối — chưa biết đã lưu chưa. Tải lại trang xem số trước khi bấm lại.";
    }
    const d = await r.json().catch(() => ({}));
    if (r.status === 409) {
      // Số đã đổi từ lúc mở hộp: đọc lại, hộp hoàn ví đổi sang số mới — không thì bấm lại vẫn 409.
      const moi = await docNoVaVi();
      apDung(moi);
      if (typeof moi !== "string") {
        const dong = lenh?.loai === "hoan_vi" ? moi.vi.find(v => v.visit_id === lenh.dong.visit_id) : undefined;
        if (dong) {
          setLenh({ loai: "hoan_vi", dong });
          // Chỉ HẠ số khi vượt mức mới: số nhỏ người bấm tự gõ (hoàn một phần) phải giữ nguyên.
          if ((docSoTien(soHoan) ?? 0) > dong.hoan_toi_da) setSoHoan(dong.hoan_toi_da.toLocaleString("vi-VN"));
        }
      }
    }
    if (!r.ok) return typeof d.error === "string" ? d.error : "Máy chủ chưa lưu được — thử lại.";
    await tai();
    // Sổ do worker ghi vài giây sau lệnh: đọc lại để số trên màn không đứng ở số cũ.
    for (const ms of [2000, 6000, 15000]) setTimeout(() => void tai(), ms);
    return null;
  };

  const moHop = (l: Lenh) => {
    setLenh(l); setLyDo(""); setLoiHop(null);
    setSoHoan(l.loai === "hoan_vi" ? l.dong.hoan_toi_da.toLocaleString("vi-VN") : "");
  };
  const xacNhan = async () => {
    if (!lenh) return;
    setDangChay(true);
    const loiGui = lenh.loai === "xoa"
      ? await gui("POST", "/api/tai-chinh/xoa-no", { visit_id: lenh.dong.visit_id, ly_do: lyDo })
      : lenh.loai === "hoan_vi"
        ? await gui("POST", "/api/tai-chinh/hoan-vi", { visit_id: lenh.dong.visit_id, ly_do: lyDo, so_tien: docSoTien(soHoan), da_thay: lenh.dong.dang_thua })
        : await gui("POST", `/api/tai-chinh/xoa-no/${lenh.dong.id}/khoi-phuc`, { ly_do: lyDo });
    setDangChay(false);
    if (loiGui) { setLoiHop(loiGui); return; }
    const soTien = lenh.loai === "hoan_vi" ? docSoTien(soHoan) ?? lenh.dong.hoan_toi_da : lenh.dong.so_tien;
    const ai = `${tien(soTien)} của ${lenh.dong.ten_khach ?? "khách"}`;
    setVua(lenh.loai === "xoa"
      ? `Đã xoá nợ ${ai} — muốn bỏ thì bấm Khôi phục ở mục Đã xoá nợ.`
      : lenh.loai === "hoan_vi"
        ? `Đã lập phiếu hoàn ví ${ai} — tiền mặt trả ngay; chuyển khoản chờ quầy xác nhận đã chuyển.`
        : `Đã khôi phục nợ ${ai}.`);
    setLenh(null);
  };
  const luuSoNgay = async () => {
    setLoi(null);
    const loiGui = await gui("PUT", "/api/tai-chinh/so-ngay-nhac-no", { so_ngay: soNgay.trim() });
    if (loiGui) setLoi(loiGui); else setVua(`Đã đặt nhắc nợ sau ${soNgay.trim()} ngày.`);
  };

  if (!data) return loi
    ? <p role="alert" className="rounded-control bg-danger-bg p-3 text-body text-danger">{loi}</p>
    : <p role="status" className="text-body text-ink-muted">Đang tải…</p>;

  const dem = (n: string) => data.no.filter(d => d.nhom_tuoi === n).length;
  const hien = loc ? data.no.filter(d => d.nhom_tuoi === loc) : data.no;
  const nutXemSo = (d: DongNo | DongVi) => (
    <Button size="sm" aria-label={`Xem sổ tiền của ${d.ten_khach ?? "khách"}`}
      onClick={() => setXem({ id: d.khach_id, ten: d.ten_khach ?? "khách" })}>Xem sổ</Button>
  );

  return (
    <div className="min-w-0 space-y-4">
      {loi ? <p role="alert" className="rounded-control bg-danger-bg p-3 text-body text-danger">{loi}</p> : null}
      {vua ? <p role="status" className="rounded-control bg-info-bg p-3 text-body text-info">{vua}</p> : null}

      <section className="space-y-2 rounded-card bg-surface p-4 ring-1 ring-hairline">
        <h2 className="text-emph font-semibold text-ink">Nhắc nợ</h2>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="so-ngay-nhac" className="text-body text-ink">Đánh dấu cần nhắc khi nợ quá</label>
          <ONhap id="so-ngay-nhac" inputMode="numeric" className="w-20" value={soNgay}
            disabled={!data.co_the_xu_ly} onChange={e => setSoNgay(e.target.value)} />
          <span className="text-body text-ink">ngày</span>
          <Button size="sm" disabled={!data.co_the_xu_ly || soNgay.trim() === String(data.so_ngay_nhac)}
            onClick={() => void luuSoNgay()}>Lưu</Button>
        </div>
      </section>

      <section className="space-y-3 rounded-card bg-surface p-4 ring-1 ring-hairline">
        <h2 className="text-emph font-semibold text-ink">Khách đang nợ ({data.no.length})</h2>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Lọc theo số ngày nợ">
          <Button size="sm" variant={loc === null ? "primary" : "secondary"} onClick={() => setLoc(null)}>Tất cả</Button>
          {data.nhom_tuoi.map(n => (
            <Button key={n} size="sm" variant={loc === n ? "primary" : "secondary"} onClick={() => setLoc(n)}>
              {n} ({dem(n)})
            </Button>
          ))}
        </div>
        {hien.length === 0 ? <p className="text-body text-ink-muted">Không có khách nào đang nợ.</p> : (
          <ul className="divide-y divide-hairline">
            {hien.map(d => (
              <li key={`${d.khach_id}-${d.visit_id ?? d.nguon}`} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="min-w-0 text-body text-ink">
                  {d.ten_khach ?? "Khách"}{d.ma_khach ? ` · ${d.ma_khach}` : ""}
                  <span className="block text-meta text-ink-muted">
                    {d.nguon} ngày {ngay(d.ngay_kham)} · nợ {d.tuoi_ngay} ngày{d.so_dien_thoai ? ` · ${d.so_dien_thoai}` : ""}
                  </span>
                </span>
                <span className="flex flex-wrap items-center gap-2">
                  {d.can_nhac ? <Chip tone="warning">Cần nhắc</Chip> : null}
                  <span className="text-body font-semibold tabular-nums text-ink">{tien(d.so_tien)}</span>
                  {nutXemSo(d)}
                  {d.co_the_xoa ? <Button size="sm" variant="ghost" onClick={() => moHop({ loai: "xoa", dong: d })}>Xoá nợ</Button> : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3 rounded-card bg-surface p-4 ring-1 ring-hairline">
        <h2 className="text-emph font-semibold text-ink">Ví khách ({data.vi.length})</h2>
        <p className="text-meta text-ink-muted">Tiền khách để lại (trả dư, hoặc dịch vụ đã bỏ sau khi trả) — dùng trả lượt sau ở quầy, hoặc hoàn cho khách.</p>
        {data.vi.length === 0 ? <p className="text-body text-ink-muted">Không khách nào còn tiền trong ví.</p> : (
          <ul className="divide-y divide-hairline">
            {data.vi.map(d => (
              <li key={`${d.khach_id}-${d.visit_id ?? d.nguon}`} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="min-w-0 text-body text-ink">
                  {d.ten_khach ?? "Khách"}{d.ma_khach ? ` · ${d.ma_khach}` : ""}
                  <span className="block text-meta text-ink-muted">
                    {d.nguon}{d.ngay_kham ? ` ngày ${ngay(d.ngay_kham)}` : ""} · ví cả khách {tien(d.vi_khach)}{d.so_dien_thoai ? ` · ${d.so_dien_thoai}` : ""}
                  </span>
                  {d.ly_do_khong ? <span className="block text-meta text-ink-muted">{d.ly_do_khong}</span> : null}
                </span>
                <span className="flex flex-wrap items-center gap-2">
                  <span className="text-body font-semibold tabular-nums text-ink">{tien(d.con_lai)}</span>
                  {nutXemSo(d)}
                  {d.co_the_hoan ? <Button size="sm" variant="ghost" onClick={() => moHop({ loai: "hoan_vi", dong: d })}>Hoàn ví</Button> : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3 rounded-card bg-surface p-4 ring-1 ring-hairline">
        <h2 className="text-emph font-semibold text-ink">Đã xoá nợ</h2>
        {data.da_xoa.length === 0 ? <p className="text-body text-ink-muted">Chưa xoá nợ lần nào.</p> : (
          <ul className="divide-y divide-hairline">
            {data.da_xoa.map(x => (
              <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="min-w-0 text-body text-ink">
                  {x.ten_khach ?? "Khách"}{x.ma_khach ? ` · ${x.ma_khach}` : ""}
                  <span className="block text-meta text-ink-muted">
                    {x.boi ?? "—"} xoá lúc {ngayGio(x.luc)} — {x.ly_do}
                  </span>
                  {!x.con_hieu_luc && x.khoi_phuc_luc ? (
                    <span className="block text-meta text-ink-muted">
                      {x.khoi_phuc_boi ?? "—"} khôi phục lúc {ngayGio(x.khoi_phuc_luc)} — {x.ly_do_khoi_phuc}
                    </span>
                  ) : null}
                </span>
                <span className="flex flex-wrap items-center gap-2">
                  <Chip tone={x.con_hieu_luc ? "neutral" : "success"}>{x.con_hieu_luc ? "Đang xoá" : "Đã khôi phục"}</Chip>
                  <span className="text-body tabular-nums text-ink">{tien(x.so_tien)}</span>
                  {x.co_the_khoi_phuc ? <Button size="sm" variant="ghost" onClick={() => moHop({ loai: "khoi_phuc", dong: x })}>Khôi phục</Button> : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {xem ? <SoKhach khachId={xem.id} tenKhach={xem.ten} onDong={() => setXem(null)} /> : null}

      <HopXacNhan
        mo={lenh !== null}
        tieuDe={lenh ? TIEU_DE[lenh.loai][0] : ""}
        nhanXacNhan={lenh ? TIEU_DE[lenh.loai][1] : ""}
        nhanDangChay="Đang lưu…"
        dangChay={dangChay}
        khoa={!lyDo.trim() || (lenh?.loai === "hoan_vi" && !docSoTien(soHoan))}
        loi={loiHop}
        onXacNhan={() => void xacNhan()}
        onDong={() => setLenh(null)}
      >
        {lenh ? (
          <div className="space-y-2">
            <p>
              {lenh.dong.ten_khach ?? "Khách"} — {tien(lenh.loai === "hoan_vi" ? lenh.dong.con_lai : lenh.dong.so_tien)}.{" "}
              {lenh.loai === "xoa"
                ? "Doanh thu giữ nguyên; khoản nợ này không còn tính là khách nợ. Khôi phục được bất cứ lúc nào."
                : lenh.loai === "hoan_vi"
                  ? "Trả lại khách theo hình thức lần trả gốc (tiền mặt ra ngay; chuyển khoản là phiếu chờ quầy chuyển). Doanh thu giữ nguyên."
                  : "Khoản nợ quay lại đúng như trước khi xoá."}
            </p>
            {lenh.loai === "hoan_vi" ? (
              <>
                <label htmlFor="so-tien-hoan" className="block text-body text-ink-muted">
                  Số tiền khách lấy lại (tối đa {tien(lenh.dong.hoan_toi_da)})
                </label>
                <ONhap id="so-tien-hoan" inputMode="numeric" className="w-full" value={soHoan}
                  onChange={e => setSoHoan(e.target.value)} />
              </>
            ) : null}
            <label htmlFor="ly-do-no" className="block text-body text-ink-muted">Lý do (ít nhất 5 ký tự)</label>
            <ONhap id="ly-do-no" className="w-full" value={lyDo} maxLength={500} onChange={e => setLyDo(e.target.value)} />
          </div>
        ) : null}
      </HopXacNhan>
    </div>
  );
}
