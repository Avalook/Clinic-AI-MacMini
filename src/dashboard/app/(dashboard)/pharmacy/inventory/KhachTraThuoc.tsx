"use client";

// KHÁCH TRẢ THUỐC ở Kho → Nhập thuốc (Tuyền duyệt 03/12/2026, docs/KE-HOACH-
// KHACH-TRA-THUOC.md). Nút gạt "Nhà cung cấp | Khách trả thuốc" đứng đúng chỗ
// nhãn Nhà cung cấp; chọn Khách trả thuốc → hộp nổi, phiếu nhập bên dưới giữ
// nguyên. Màn chỉ gom ô nhập: tiền trả lại, lý do, lỗi "vượt số" đều do máy chủ
// tính (`/pharmacy/khach-tra-thuoc/xem-truoc`); ghi = MỘT phiếu HT- (khoá gửi).

import { Printer } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useId, useState, type ReactNode } from "react";

import Button from "@/components/ui/Button";
import ChipChon from "@/components/ui/ChipChon";
import OTimKhach from "@/components/ui/OTimKhach";
import { HANG_LABEL_HEP, LABEL, TBL_DIV, TBL_HEAD, TBL_WRAP } from "../../form-ui";
import { docKho, guiKho, soKho, tienVnd } from "./gui-kho";

interface KhachTim {
  clinic_patient_id: string;
  full_name: string | null;
  patient_code: string | null;
  phone_primary: string | null;
}

interface DongDon {
  dispense_txn_id: string;
  giao_luc: string;
  ten: string;
  lo: string;
  don_vi: string | null;
  da_giao: string | number;
  con_tra: string | number;
  tien: number | null;
}

interface DonKq {
  tach_kho_quay: boolean;
  dong: DongDon[];
}

interface XemTruoc {
  dong: { dispense_txn_id: string; tien: number | null; loi: string | null }[];
  tong_tien: number;
  co_loi: boolean;
}

const ngayGio = (iso: string) =>
  new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });

export const inPhieuHoan = (phieuId: string) =>
  window.open(`/print/phieu-hoan-thuoc?phieu=${phieuId}`, "_blank", "noopener");

/** Nút gạt nguồn nhập — `children` là ô Nhà cung cấp (giữ nguyên bên dưới). */
export function NguonNhap({ children, onDaGhi }: { children: ReactNode; onDaGhi: () => void }) {
  const [mo, setMo] = useState(false);
  const nut = (chon: boolean) =>
    `rounded-control px-2 py-0.5 text-meta font-medium ${
      chon ? "bg-surface-selected text-brand-700 ring-1 ring-inset ring-brand-100" : "text-ink-soft"
    }`;
  return (
    <div className="block">
      <div role="group" aria-label="Nguồn nhập" className="mb-1 flex flex-wrap gap-1">
        <button type="button" aria-pressed={!mo} className={nut(!mo)} onClick={() => setMo(false)}>
          Nhà cung cấp
        </button>
        <button type="button" aria-pressed={mo} className={nut(mo)} onClick={() => setMo(true)}>
          Khách trả thuốc
        </button>
      </div>
      {children}
      {mo ? <HopKhachTra onDong={() => setMo(false)} onDaGhi={onDaGhi} /> : null}
    </div>
  );
}

function HopKhachTra({ onDong, onDaGhi }: { onDong: () => void; onDaGhi: () => void }) {
  const router = useRouter();
  const idTieuDe = useId();
  const [q, setQ] = useState("");
  const [timThay, setTimThay] = useState<KhachTim[]>([]);
  const [khach, setKhach] = useState<KhachTim | null>(null);
  const [don, setDon] = useState<DonKq | null>(null);
  const [so, setSo] = useState<Record<string, string>>({});
  const [noiVe, setNoiVe] = useState<"QUAY" | "KHO">("QUAY");
  const [xemCu, setXem] = useState<XemTruoc | null>(null);
  const [loi, setLoi] = useState<string | null>(null);
  const [dang, setDang] = useState(false);
  const [daGhi, setDaGhi] = useState<{ id: string; ma_phieu: string } | null>(null);
  const [khoa] = useState(() => crypto.randomUUID());

  useEffect(() => {
    const phim = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !dang) onDong();
    };
    window.addEventListener("keydown", phim);
    return () => window.removeEventListener("keydown", phim);
  }, [dang, onDong]);

  useEffect(() => {
    if (khach || q.trim().length < 2) return;
    let bo = false;
    const t = setTimeout(async () => {
      const kq = await docKho<{ items: KhachTim[] }>("khach-tra-tim", { q });
      if (bo) return;
      if (kq.ok) setTimThay(kq.data.items);
      else setLoi(kq.loi);
    }, 300);
    return () => {
      bo = true;
      clearTimeout(t);
    };
  }, [q, khach]);

  const chonKhach = async (k: KhachTim) => {
    setKhach(k);
    setTimThay([]);
    setLoi(null);
    const kq = await docKho<DonKq>("khach-tra-don", { clinic_patient_id: k.clinic_patient_id });
    if (kq.ok) setDon(kq.data);
    else setLoi(kq.loi);
  };

  const dongGui = Object.entries(so)
    .filter(([, v]) => v.trim() !== "")
    .map(([dispense_txn_id, so_luong]) => ({ dispense_txn_id, so_luong }));
  const thanGui = khach
    ? { clinic_patient_id: khach.clinic_patient_id, noi_ve: don?.tach_kho_quay ? noiVe : null, dong: dongGui }
    : null;
  const thanJson = JSON.stringify(thanGui);
  // Xoá hết ô Trả → bỏ bản xem trước cũ (tính ra, không đặt lại state trong effect).
  const xem = dongGui.length > 0 ? xemCu : null;

  useEffect(() => {
    if (daGhi) return;
    const than = JSON.parse(thanJson) as { dong: unknown[] } | null;
    if (!than || than.dong.length === 0) return;
    let bo = false;
    const t = setTimeout(async () => {
      const kq = await guiKho("khach-tra-xem-truoc", than);
      if (bo) return;
      if (kq.ok) {
        setXem(kq.data as XemTruoc);
        setLoi(null);
      } else setLoi(kq.loi);
    }, 300);
    return () => {
      bo = true;
      clearTimeout(t);
    };
  }, [thanJson, daGhi]);

  const ghi = async () => {
    if (!thanGui) return;
    setDang(true);
    setLoi(null);
    const kq = await guiKho("khach-tra-ghi", thanGui, khoa);
    setDang(false);
    if (!kq.ok) {
      setLoi(kq.loi);
      return;
    }
    setDaGhi(kq.data as { id: string; ma_phieu: string });
    onDaGhi();
    router.refresh();
  };

  const xemDong = (id: string) => xem?.dong.find((d) => d.dispense_txn_id === id);
  const ghiDuoc = !daGhi && !dang && dongGui.length > 0 && xem !== null && !xem.co_loi;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby={idTieuDe}
      className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4"
    >
      <div aria-hidden className="absolute inset-0 bg-ink/30" onClick={() => !dang && onDong()} />
      <div className="relative flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-t-2xl bg-surface shadow-panel ring-1 ring-line sm:rounded-2xl">
        <h2 id={idTieuDe} className="border-b border-line px-4 py-3 text-title font-semibold text-ink">
          Khách trả thuốc
        </h2>
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3 text-body text-ink">
          {khach ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{khach.full_name}</span>
              <span className="text-ink-muted">
                {[khach.patient_code, khach.phone_primary].filter(Boolean).join(" · ")}
              </span>
              {!daGhi ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setKhach(null);
                    setDon(null);
                    setSo({});
                    setXem(null);
                  }}
                >
                  Đổi khách
                </Button>
              ) : null}
            </div>
          ) : (
            <div className="space-y-1">
              <span className={LABEL}>Tìm khách: SĐT, tên, mã khách</span>
              <OTimKhach value={q} onChange={setQ} nhan="Tìm khách: SĐT, tên, mã khách" />
              {timThay.length > 0 ? (
                <ul className="divide-y divide-line rounded-control ring-1 ring-line">
                  {timThay.map((k) => (
                    <li key={k.clinic_patient_id}>
                      <button
                        type="button"
                        className="w-full px-3 py-2 text-left hover:bg-brand-50"
                        onClick={() => void chonKhach(k)}
                      >
                        <span className="font-medium">{k.full_name}</span>{" "}
                        <span className="text-ink-muted">
                          {[k.patient_code, k.phone_primary].filter(Boolean).join(" · ")}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          )}

          {don ? (
            <section aria-label="Chỉnh sửa phiếu hoàn thuốc" className="space-y-2">
              <h3 className={LABEL}>Chỉnh sửa phiếu hoàn thuốc</h3>
              <div className={`${TBL_WRAP} overflow-x-auto`}>
                <table className="w-full min-w-3xl text-left text-body">
                  <thead className={TBL_HEAD}>
                    <tr>
                      <th className="px-3 py-2">Đơn · ngày</th>
                      <th className="px-3 py-2">Thuốc</th>
                      <th className="px-3 py-2">Lô</th>
                      <th className="px-3 py-2 text-right">Đã giao</th>
                      <th className="px-3 py-2 text-right">Tiền</th>
                      <th className="px-3 py-2 text-right">Trả</th>
                      <th className="px-3 py-2 text-right">Tiền trả lại</th>
                    </tr>
                  </thead>
                  <tbody className={TBL_DIV}>
                    {don.dong.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="px-3 py-6 text-center text-ink-muted">
                          Khách chưa được giao thuốc nào trong 180 ngày.
                        </td>
                      </tr>
                    ) : null}
                    {don.dong.map((d) => {
                      const x = xemDong(d.dispense_txn_id);
                      const het = Number(d.con_tra) <= 0;
                      return (
                        <tr key={d.dispense_txn_id} className="align-top">
                          <td className="px-3 py-2 whitespace-nowrap">{ngayGio(d.giao_luc)}</td>
                          <td className="px-3 py-2">{d.ten}</td>
                          <td className="px-3 py-2">{d.lo}</td>
                          <td className="px-3 py-2 text-right whitespace-nowrap">
                            {soKho(d.da_giao)} {d.don_vi ?? ""}
                          </td>
                          <td className="px-3 py-2 text-right whitespace-nowrap">{tienVnd(d.tien)}</td>
                          <td className="px-3 py-2 text-right">
                            <input
                              inputMode="decimal"
                              aria-label={`Trả ${d.ten} lô ${d.lo}`}
                              aria-invalid={x?.loi ? true : undefined}
                              disabled={het || !!daGhi}
                              placeholder={het ? "đã trả hết" : `≤ ${soKho(d.con_tra)}`}
                              value={so[d.dispense_txn_id] ?? ""}
                              onChange={(e) => setSo({ ...so, [d.dispense_txn_id]: e.target.value })}
                              className={`h-9 w-24 rounded-control px-2 text-right ring-1 ring-inset ${
                                x?.loi ? "ring-danger" : "ring-line-strong"
                              }`}
                            />
                            {x?.loi ? <p className="mt-1 text-meta text-danger">{x.loi}</p> : null}
                          </td>
                          <td className="px-3 py-2 text-right whitespace-nowrap">
                            {x && !x.loi ? tienVnd(x.tien) : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {don.tach_kho_quay ? (
                <div role="radiogroup" aria-label="Nhập thuốc về" className="flex flex-wrap items-center gap-2">
                  <span className={HANG_LABEL_HEP}>Nhập thuốc về</span>
                  <ChipChon kieu="mot" ten="noi-ve" chon={noiVe === "QUAY"} onDoi={() => setNoiVe("QUAY")} disabled={!!daGhi}>
                    Quầy
                  </ChipChon>
                  <ChipChon kieu="mot" ten="noi-ve" chon={noiVe === "KHO"} onDoi={() => setNoiVe("KHO")} disabled={!!daGhi}>
                    Kho
                  </ChipChon>
                </div>
              ) : null}
            </section>
          ) : null}
        </div>
        <div className="space-y-2 border-t border-line px-4 py-3">
          {loi ? (
            <p role="alert" className="text-body text-danger">
              {loi}
            </p>
          ) : null}
          {daGhi ? (
            <p role="status" className="text-body text-success">
              Đã ghi phiếu {daGhi.ma_phieu} — thuốc đã về lô cũ, bán lại được ngay.
            </p>
          ) : null}
          <div className="flex flex-wrap items-center justify-end gap-2">
            <span className="mr-auto text-body">
              Tổng tiền trả lại: <strong>{tienVnd(xem?.tong_tien ?? 0)}</strong>
            </span>
            <Button type="button" variant="secondary" onClick={onDong} disabled={dang}>
              {daGhi ? "Đóng" : "Huỷ"}
            </Button>
            <Button type="button" variant="primary" onClick={() => void ghi()} disabled={!ghiDuoc}>
              {dang ? "Đang ghi…" : "Ghi nhận"}
            </Button>
            <Button
              type="button"
              variant="secondary"
              aria-label="In phiếu hoàn thuốc"
              title={daGhi ? "In phiếu hoàn thuốc" : "Ghi nhận trước rồi mới in"}
              disabled={!daGhi}
              onClick={() => daGhi && inPhieuHoan(daGhi.id)}
            >
              <Printer aria-hidden className="size-4" />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
