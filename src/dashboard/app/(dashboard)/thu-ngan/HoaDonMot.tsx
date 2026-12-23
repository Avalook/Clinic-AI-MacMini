"use client";

// QUẦY THU — MỘT HOÁ ĐƠN CHO MỘT KHÁCH (bản mẫu `ban-mau-tam/quay-thu.html`).
//
// Mỗi dịch vụ đúng MỘT dòng có ô tick; bấm [Thu] = MÁY CHỦ chốt lựa chọn + ghi
// sổ trong CÙNG một giao dịch (`chon` của POST /api/v1/payments) — tách chốt và
// thu thành hai lần bấm thì giữa hai lần hoá đơn có thể đổi.
//
// Hoá đơn (`quay_thu`) do máy chủ dựng (`quay_thu_service.dung_hoa_don_quay`).
// Tổng hiển thị = cộng giá các dòng đang tick — CHỈ để đối chiếu: máy chủ tự tính
// lại theo lựa chọn gửi lên, lệch là từ chối (BILL_CHANGED), không ghi số màn gửi.
// Đối tác tự thu nằm nhóm riêng, không cộng.
//
// [Chốt, thu sau] (V10 — Tuyền 30/09/2026 "làm trước, thu sau"): chỉ chốt lựa
// chọn, KHÔNG ghi sổ. Máy chủ xếp phòng ngay, khách đi làm; dòng đã chốt vẫn
// nằm trong hoá đơn còn nợ, cuối buổi bấm [Thu] như thường.
//
// "Thu trước, trừ khi tick": dây `thu_truoc_khi_lam` BẬT thì nút ấy nhường chỗ cho
// ô tick "Làm trước – thu sau" (`OLamTruocThuSau`); cờ `chot_thu_sau_duoc` do máy chủ trả.

import { useState } from "react";

import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import { dongDangChon, tongTheoLuaChon } from "@/lib/hoa-don-quay";
import { lenhLT, nhanBuoi } from "@/lib/lieu-trinh";
import ChonBacSiLam, { coChonBacSi, type LuaChonBacSi } from "../_lam-viec/ChonBacSiLam";
import OLamTruocThuSau, { type LamTruoc } from "../_lam-viec/OLamTruocThuSau";
import type { PhanGui } from "@/lib/hinh-thuc-thu";
import ChiaHinhThuc, { type KetQuaChia } from "./ChiaHinhThuc";
import CongTyKhiThu, { type CongTyThu } from "./CongTyKhiThu";
import GiamGia, { type GiamGiaResult, type GiamGiaParams } from "./GiamGia";

export interface PhongChon {
  id: string;
  ten: string;
  dang_cho: number;
  vang_nhat?: boolean;
  /** Phòng nhiều bác sĩ (30/09/2026): bác sĩ trực hôm nay — chỉ khi ≥2. */
  bac_si?: LuaChonBacSi[];
  /** Phòng chuyên ★ (07/10/2026); `goi_y` = phòng chuyên DUY NHẤT — máy chủ gợi ý. */
  chuyen?: boolean;
  goi_y?: boolean;
}

export interface DongQuay {
  /** Dòng trả trước liệu trình: id = dòng `lieu_trinh_tra_truoc` (nút [Bỏ]). */
  id: string;
  /** Chỉ dòng phụ thu: ID dịch vụ cha do máy chủ trả. */
  order_id?: string | null;
  loai: "kham" | "chi_dinh" | "phu_thu" | "vat_tu" | "lieu_trinh";
  /** Buổi liệu trình: chip "Buổi k/N · đã trả trước" (giá 0đ do máy chủ để). */
  lieu_trinh?: {
    lieu_trinh_id: string;
    buoi_so: number;
    so_buoi: number;
    tra_truoc: boolean;
    da_lam?: boolean;
  } | null;
  ten: string | null;
  /** Tên lúc chỉ định khi dịch vụ đã đổi tên sau đó — máy chủ tính. */
  ten_truoc_day?: string | null;
  gia: number | null;
  van_de: string | null;
  chon: boolean;
  sua_duoc: boolean;
  trong_lua_chon: boolean;
  bat_buoc?: boolean;
  mang_sang?: boolean;
  /** Làm thêm tại quầy (01/10/2026) — câu máy chủ viết; null = bác sĩ chỉ định. */
  lam_them?: string | null;
  /** Lần chỉ định (06/10/2026) — máy chủ trả; null = mang sang / làm thêm tại quầy. */
  lan?: number | null;
  doi_tac_lam?: boolean;
  doi_tac_da_thu?: boolean | null;
  phong_chon_duoc?: PhongChon[];
  phong_du_kien_id?: string | null;
  /** Bác sĩ quầy đã chọn trong phòng nhiều bác sĩ. */
  bac_si_lam_id?: string | null;
  can_xep_phong?: boolean;
  /** Dây Nhận tại phòng bật (07/10/2026): ô phòng là hướng dẫn, không bắt buộc. */
  huong_dan?: boolean;
}

export interface QuayThu {
  tong: number;
  /** Phần được phép giảm giá (máy chủ báo; trừ liệu trình trả trước). */
  giam_duoc?: number;
  revision: string | null;
  thu_duoc: boolean;
  van_de: string[];
  canh_bao?: string[];
  chi_doi_tac_thu: boolean;
  phong_kham: DongQuay[];
  doi_tac: DongQuay[];
  so_sanh: {
    so_chi_dinh: number;
    so_lam: number;
    so_bo: number;
    tien_bo: number;
    dong: { id: string; ten: string | null; khach: "lam" | "khong" | "doi_tac"; tien: number | null }[];
    /** BÁC SĨ chỉ định (null = chưa có bác sĩ) — không bao giờ trợ lý. */
    bac_si: string | null;
    /** Người bấm chỉ định hộ, khi không phải chính bác sĩ ấy. */
    nguoi_bam?: string | null;
    lan: number | null;
    luc: string | null;
  };
  lua_chon: { revision: number; order_ids_seen: string[] };
  /** Lượt đang GHI NỢ (13/10/2026): thu ở đây là thu nợ; vẫn giảm giá được. */
  dang_no?: { so_tien: number; ly_do: string; nguoi_ghi: string | null; ghi_luc: string | null } | null;
}

/** Hình thức chính của lần thu — có phần chuyển khoản thì là chuyển khoản. */
export type PhuongThuc = "CASH" | "TRANSFER" | "VI";

export interface LenhThuMot {
  amount: number | undefined;
  billRevision: string | undefined;
  method: PhuongThuc;
  /** Chia Tiền mặt + Chuyển khoản (01/10/2026); undefined = chỉ chốt, không thu. */
  phan: PhanGui[] | undefined;
  /** Ảnh chuyển khoản đã chọn — cha tải lên khi có mã lần thu. */
  anh: File | null;
  chon:
    | { order_ids_seen: string[]; selected_order_ids: string[]; expected_selection_revision: number }
    | undefined;
  khoa: string;
  thucThu?: number; // khách trả thiếu / dư so với hoá đơn
  tong: number;
  /** Giảm giá (13/10/2026): tham số gửi máy chủ + số phải thu xem trước. */
  discount?: GiamGiaParams;
  tongSauGiam?: number;
  /** "Xuất hoá đơn về công ty" (16/10/2026): công ty trong hồ sơ khách, theo lượt thu này. */
  congTyId?: string;
}

function tien(n: number): string {
  return n.toLocaleString("vi-VN") + "đ";
}

function gio(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" });
}

export default function HoaDonMot({
  visitId,
  lamTruoc,
  congTy,
  vi, dangVi, onChonVi,
  qt,
  dangThu,
  dangLuuVatTu,
  onThu,
  onChotThuSau,
  onDoiPhong,
}: {
  visitId: string;
  /** Tick "Làm trước – thu sau" của lượt — cờ máy chủ trả trong bảng quầy. */
  lamTruoc?: LamTruoc | null;
  /** Công ty trong hồ sơ khách (máy chủ báo trong bảng quầy). */
  congTy?: CongTyThu[];
  vi?: number; dangVi?: boolean; onChonVi: (v: boolean) => void; // ví còn · cha giữ lựa chọn Ví khi khối này dựng lại
  qt: QuayThu;
  dangThu: boolean;
  dangLuuVatTu: boolean;
  /** Cha gửi POST /api/payment (khoá gửi lại, báo kết quả, tải lại). */
  onThu: (p: LenhThuMot) => void;
  /** Cha gửi lệnh chốt lựa chọn (không thu) — V10 làm trước, thu sau. */
  onChotThuSau?: (chon: NonNullable<LenhThuMot["chon"]>) => void;
  onDoiPhong: () => void;
}) {
  const macDinh = new Set(
    [...qt.phong_kham, ...qt.doi_tac].filter((d) => d.trong_lua_chon && d.chon).map((d) => d.id),
  );
  const [chon, setChon] = useState<Set<string>>(macDinh);
  const [chia, setChia] = useState<KetQuaChia | null>(null);
  const [giamGia, setGiamGia] = useState<GiamGiaResult | null>(null);
  const [congTyId, setCongTyId] = useState<string | null>(null);
  const pt: PhuongThuc = chia?.vi ? "VI" : chia?.coChuyenKhoan ? "TRANSFER" : "CASH";
  const [loiPhong, setLoiPhong] = useState<string | null>(null);
  const orderIdsCoTheDoi = new Set(qt.lua_chon.order_ids_seen);

  const dangChon = (d: DongQuay) => dongDangChon(d, chon, orderIdsCoTheDoi);
  const doi = [...macDinh].some((id) => !chon.has(id)) || [...chon].some((id) => !macDinh.has(id));
  const tong = doi ? tongTheoLuaChon(qt.phong_kham, chon, orderIdsCoTheDoi) : qt.tong;
  const thieuGia = qt.phong_kham.some((d) => dangChon(d) && d.gia == null);
  const tongSauGiam = giamGia ? giamGia.tongSauGiam : tong;
  const chiChot = tongSauGiam === 0 && !giamGia?.params;
  const mienPhi = tongSauGiam === 0 && !!giamGia?.params;
  const chanThu =
    thieuGia || (!doi && !qt.thu_duoc && !chiChot && !mienPhi)
    || (!chiChot && !mienPhi && !chia?.hopLe)
    || (giamGia?.loi != null);

  const doiTick = (id: string) =>
    setChon((c) => {
      const m = new Set(c);
      if (m.has(id)) m.delete(id);
      else m.add(id);
      return m;
    });

  // `bacSi` chỉ gửi khi chọn ở ô bác sĩ (phòng ≥2 bác sĩ); không gửi thì máy
  // chủ giữ / tự gán phòng một bác sĩ. "" = bác sĩ nào rảnh cũng được.
  const datPhong = async (orderId: string, roomId: string, bacSi?: string) => {
    setLoiPhong(null);
    const r = await fetch("/api/luot-kham", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        thao_tac: "phong-du-kien",
        id: orderId,
        du_lieu: { room_id: roomId || null, ...(bacSi !== undefined ? { bac_si_lam_id: bacSi || null } : {}) },
      }),
    });
    if (!r.ok) {
      const d = (await r.json().catch(() => null)) as { message?: string; error?: string } | null;
      setLoiPhong(d?.message ?? d?.error ?? "Không ghi được phòng.");
      return;
    }
    onDoiPhong();
  };

  // [Bỏ] dòng "trả trước k buổi" liệu trình (chưa thu) — máy chủ từ chối khi
  // dòng đã nằm trong lần thu.
  const boTraTruoc = async (id: string) => {
    setLoiPhong(null);
    const kq = await lenhLT("bo-tra-truoc", {}, id);
    if (!kq.ok) setLoiPhong(kq.loi);
    onDoiPhong();
  };

  const conQuyet = qt.lua_chon.order_ids_seen.length > 0;
  const luaChon = () => {
    const seen = qt.lua_chon.order_ids_seen;
    return {
      order_ids_seen: seen,
      selected_order_ids: seen.filter((id) => chon.has(id)),
      expected_selection_revision: qt.lua_chon.revision,
    };
  };
  const chotSau = () => onChotThuSau?.(luaChon());

  const bam = () => {
    const seen = qt.lua_chon.order_ids_seen;
    const selected = seen.filter((id) => chon.has(id));
    onThu({
      amount: chiChot ? undefined : tong,
      billRevision: doi ? undefined : (qt.revision ?? undefined),
      method: mienPhi ? "CASH" : pt,
      phan: chiChot || mienPhi || chia?.vi ? undefined : chia?.phan,
      anh: chiChot || mienPhi ? null : (chia?.anh ?? null),
      thucThu: chiChot || mienPhi ? undefined : chia?.thucThu,
      chon: seen.length ? luaChon() : undefined,
      khoa: [
        "thu-mot",
        qt.revision,
        String(qt.lua_chon.revision),
        selected.join(","),
        JSON.stringify(chiChot || mienPhi ? null : [chia?.phan, chia?.thucThu]),
        String(tong),
        giamGia?.params ? `${giamGia.params.discount_type}:${giamGia.params.discount_value}` : "",
        congTyId ?? "",
      ].join("|"),
      tong,
      discount: giamGia?.params ?? undefined,
      tongSauGiam: giamGia?.params ? giamGia.tongSauGiam : undefined,
      congTyId: congTyId ?? undefined,
    });
  };

  const ss = qt.so_sanh;

  return (
    <div className="space-y-3 px-4 py-3">
      <DanhSach
        tieuDe="Phòng khám thu"
        ds={qt.phong_kham}
        dangChon={dangChon}
        doiTick={doiTick}
        datPhong={datPhong}
        boTraTruoc={boTraTruoc}
      />
      {qt.doi_tac.length > 0 ? (
        <DanhSach
          tieuDe="Thu hộ đối tác · không cộng"
          ds={qt.doi_tac}
          dangChon={dangChon}
          doiTick={doiTick}
          datPhong={datPhong}
          doiTac
        />
      ) : null}
      {loiPhong ? (
        <p role="alert" className="text-meta text-danger">
          {loiPhong}
        </p>
      ) : null}

      {ss.so_chi_dinh > 0 ? (
        <details className="rounded-control border border-line">
          <summary className="cursor-pointer px-3 py-2 text-meta text-ink-soft">
            So với bác sĩ chỉ định — BS chỉ định {ss.so_chi_dinh} · khách làm {ss.so_lam}
            {ss.so_bo > 0 ? ` · bỏ ${ss.so_bo} (−${tien(ss.tien_bo)})` : ""}
          </summary>
          <table className="w-full text-meta">
            <thead className="text-ink-muted">
              <tr>
                <th className="px-3 py-1 text-left font-medium">Dịch vụ</th>
                <th className="px-3 py-1 text-left font-medium">Khách</th>
                <th className="px-3 py-1 text-right font-medium">Tiền</th>
              </tr>
            </thead>
            <tbody>
              {ss.dong.map((d) => (
                <tr key={d.id} className="border-t border-line">
                  <td className="px-3 py-1">{d.ten}</td>
                  <td className="px-3 py-1">
                    {d.khach === "lam" ? "làm" : d.khach === "doi_tac" ? "trả đối tác" : "không làm"}
                  </td>
                  <td className="px-3 py-1 text-right tabular-nums">{d.tien != null ? tien(d.tien) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {ss.bac_si || ss.nguoi_bam ? (
            <p className="px-3 py-1.5 text-meta text-ink-muted">
              {ss.bac_si ?? "Chưa có bác sĩ"}
              {ss.nguoi_bam ? ` · ${ss.nguoi_bam} bấm` : ""}
              {ss.lan ? ` · chỉ định lần ${ss.lan}` : ""}
              {ss.luc ? ` lúc ${gio(ss.luc)}` : ""}
            </p>
          ) : null}
        </details>
      ) : null}

      {qt.van_de.length > 0 && !doi ? (
        <ul className="space-y-0.5 text-meta text-warning">
          {qt.van_de.map((v) => (
            <li key={v}>{v}</li>
          ))}
        </ul>
      ) : null}

      {(qt.canh_bao ?? []).length > 0 && !doi ? (
        <ul className="space-y-0.5 rounded-control bg-warning-bg px-3 py-2 text-meta text-warning">
          {(qt.canh_bao ?? []).map((v) => (
            <li key={v}>{v}</li>
          ))}
        </ul>
      ) : null}

      {lamTruoc?.hien ? (
        <div className="border-t border-line pt-3">
          <OLamTruocThuSau
            visitId={visitId}
            trangThai={lamTruoc}
            layChon={() => (conQuyet ? luaChon() : undefined)}
            onDoi={onDoiPhong}
          />
        </div>
      ) : null}

      {qt.dang_no ? (
        <p className="rounded-control bg-warning-bg px-3 py-2 text-meta text-warning">
          Đang ghi nợ {tien(qt.dang_no.so_tien)} — “{qt.dang_no.ly_do}”
          {qt.dang_no.nguoi_ghi ? ` · ${qt.dang_no.nguoi_ghi} ghi` : ""}
          {qt.dang_no.ghi_luc ? ` lúc ${gio(qt.dang_no.ghi_luc)}` : ""}. Thu ở đây là
          thu nợ — giảm giá được như thường (miễn phí = giảm 100%).
        </p>
      ) : null}

      {/* Giảm giá (13/10/2026) */}
      {tong > 0 ? (
        <div className="border-t border-line pt-3">
          <GiamGia tong={tong} giamDuoc={qt.giam_duoc} onDoi={setGiamGia} />
        </div>
      ) : null}
      {/* Tổng ngay dưới Giảm giá, thẳng cột tiền — như khối thu thuốc (Tuyền 07/12). */}
      <p className="border-t border-line pt-3 text-right text-body font-semibold text-ink">
        {giamGia?.params ? <span className="text-meta text-ink-muted">{tien(tong)} − {tien(giamGia.tienGiam)} = </span> : null}
        Tổng: <span className="tabular-nums">{mienPhi ? "Miễn phí" : tien(tongSauGiam)}</span>
      </p>

      {/* Xuất hoá đơn về công ty (16/10/2026) — theo lượt thu */}
      {tong > 0 ? (
        <div className="border-t border-line pt-3">
          <CongTyKhiThu congTy={congTy} onDoi={setCongTyId} />
        </div>
      ) : null}

      {giamGia?.loi ? (
        <p role="alert" className="text-meta text-danger">{giamGia.loi}</p>
      ) : null}

      {!chiChot && !mienPhi ? (
        <div className="border-t border-line pt-3">
          <ChiaHinhThuc key={qt.revision} tong={tongSauGiam} visitId={visitId} vi={vi} dangVi={dangVi} choTraKhac onDoi={(k) => { setChia(k); onChonVi(!!k.vi); }} />
        </div>
      ) : null}
      <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-3">
        <div className="flex flex-wrap items-center justify-end gap-3">
          {onChotThuSau && conQuyet && !chiChot && !mienPhi && lamTruoc?.chot_thu_sau_duoc ? (
            <Button
              variant="secondary"
              size="lg"
              disabled={dangThu || dangLuuVatTu}
              onClick={chotSau}
            >
              Chốt, thu sau
            </Button>
          ) : null}
          <Button
            variant="primary"
            size="lg"
            disabled={dangThu || dangLuuVatTu || chanThu}
            onClick={bam}
          >
            {dangThu
              ? "Đang ghi…"
              : chiChot
                ? "Chốt dịch vụ"
                : mienPhi
                  ? "Ghi nhận miễn phí"
                  : chia?.coChuyenKhoan
                    ? "Tạo bill · chờ xác minh CK"
                    : "Tạo bill"}
          </Button>
        </div>
      </div>
      {thieuGia ? <p className="text-meta text-danger">Có dịch vụ chưa có giá — chưa thu được.</p> : null}
    </div>
  );
}

function DanhSach({
  tieuDe,
  ds,
  dangChon,
  doiTick,
  datPhong,
  boTraTruoc,
  doiTac = false,
}: {
  tieuDe: string;
  ds: DongQuay[];
  dangChon: (d: DongQuay) => boolean;
  doiTick: (id: string) => void;
  datPhong: (orderId: string, roomId: string, bacSi?: string) => Promise<void>;
  boTraTruoc?: (id: string) => Promise<void>;
  doiTac?: boolean;
}) {
  if (ds.length === 0) return null;
  return (
    <section>
      <h4 className="mb-1 text-label font-semibold uppercase text-ink-muted">{tieuDe}</h4>
      <ul className="divide-y divide-line rounded-control border border-line">
        {ds.map((d) => {
          const co = dangChon(d);
          return (
            <li key={d.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
              <label className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                <input
                  type="checkbox"
                  checked={co}
                  disabled={!d.sua_duoc}
                  onChange={() => doiTick(d.id)}
                  className="size-4 accent-brand-600"
                />
                <span className={`min-w-0 truncate text-body ${co ? "text-ink" : "text-ink-faint line-through"}`}>
                  {d.ten ?? "—"}
                </span>
                {d.ten_truoc_day ? <span className="text-meta text-ink-muted">(trước đây: {d.ten_truoc_day})</span> : null}
                {!co ? <span className="text-meta text-ink-muted">khách không làm</span> : null}
                {d.lan ? <Chip tone="brand">Lần {d.lan}</Chip> : null}
                {d.bat_buoc ? <Chip tone="warning">Bắt buộc</Chip> : null}
                {d.mang_sang ? <Chip tone="neutral">Mang sang</Chip> : null}
                {d.lam_them ? <Chip tone="info">{d.lam_them}</Chip> : null}
                {d.lieu_trinh ? (
                  <Chip tone={d.lieu_trinh.tra_truoc ? "success" : "brand"}>
                    {nhanBuoi(d.lieu_trinh.buoi_so, d.lieu_trinh.so_buoi, d.lieu_trinh.tra_truoc, d.lieu_trinh.da_lam)}
                  </Chip>
                ) : null}
                {d.loai === "lieu_trinh" ? <Chip tone="brand">Liệu trình</Chip> : null}
                {doiTac ? (
                  <Chip tone={d.doi_tac_da_thu ? "success" : "neutral"}>
                    {d.doi_tac_da_thu ? "đã thu hộ cho đối tác" : "chưa thu hộ cho đối tác"}
                  </Chip>
                ) : null}
              </label>
              <span className={`tabular-nums text-body ${doiTac || !co ? "text-ink-muted" : "text-ink"}`}>
                {d.gia != null ? tien(d.gia) : "chưa có giá"}
              </span>
              {d.loai === "lieu_trinh" && boTraTruoc ? (
                <Button type="button" size="sm" variant="ghost" onClick={() => void boTraTruoc(d.id)}>
                  Bỏ
                </Button>
              ) : null}
              {co && d.can_xep_phong && d.phong_chon_duoc?.length ? (
                <select
                  aria-label={`Phòng làm ${d.ten ?? ""}`}
                  value={d.phong_du_kien_id ?? ""}
                  onChange={(e) => void datPhong(d.id, e.target.value)}
                  className="w-full rounded-control border border-line bg-surface px-2 py-1 text-meta text-ink-soft"
                >
                  <option value="">
                    {d.huong_dan
                      ? "— Hướng dẫn phòng (không bắt buộc) —"
                      : doiTac
                        ? "— Lấy mẫu: vui lòng chọn phòng —"
                        : "— Vui lòng chọn phòng —"}
                  </option>
                  {d.phong_chon_duoc.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.ten}
                      {p.chuyen ? " ★" : ""} · {p.dang_cho} đang chờ
                    </option>
                  ))}
                </select>
              ) : null}
              {/* GỢI Ý phòng chuyên ★ (07/10/2026) — chỉ gợi ý, người bấm mới lưu. */}
              {(() => {
                const goiY = d.huong_dan && !d.phong_du_kien_id ? d.phong_chon_duoc?.find((p) => p.goi_y) : undefined;
                return co && d.can_xep_phong && goiY ? (
                  <p className="flex w-full flex-wrap items-center gap-2 text-meta text-ink-muted">
                    Gợi ý: {goiY.ten} ★ (phòng chuyên, chưa lưu)
                    <Button type="button" size="sm" variant="soft" onClick={() => void datPhong(d.id, goiY.id)}>
                      Hướng dẫn tới đây
                    </Button>
                  </p>
                ) : null;
              })()}
              {(() => {
                const phongId = d.phong_du_kien_id ?? "";
                const bs = d.phong_chon_duoc?.find((p) => p.id === phongId)?.bac_si;
                return co && phongId && coChonBacSi(bs) ? (
                  <ChonBacSiLam
                    co="dong"
                    ds={bs}
                    value={d.bac_si_lam_id ?? ""}
                    onChon={(id) => void datPhong(d.id, phongId, id)}
                  />
                ) : null;
              })()}
              {d.van_de && co ? <p className="w-full text-meta text-warning">{d.van_de}</p> : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
