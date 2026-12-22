"use client";

// CHIA LẦN THU THEO HÌNH THỨC (Tuyền 01/10/2026): "khách chuyển khoản 200k mà
// đưa tiền mặt 500k cũng ghi được. Bỏ nút QR, chuyển khoản với QR là một."
//
// Tick Tiền mặt / Chuyển khoản; tick cả hai thì gõ MỘT số (phần kia = tổng − số
// ấy, tự điền). Tiền mặt có ô "Khách đưa" → hiện "Trả lại khách X" (chỉ hiển
// thị — sổ ghi đúng số thu). Chuyển khoản có ô chụp / chọn ảnh màn hình chuyển
// khoản (không bắt buộc) — cha tải ảnh lên SAU khi máy chủ ghi lần thu.
//
// TÀI KHOẢN NHẬN (31/10/2026): có phần chuyển khoản thì chọn tài khoản nhận
// (`ChonTaiKhoan`); máy chủ chọn sẵn mặc định của cơ sở / tài khoản duy nhất.
// Có ≥ 2 tài khoản mà không mặc định → phải chọn mới tạo bill được.
//
// Màn chỉ cộng để HIỂN THỊ; máy chủ kiểm lại tổng (`phan_thu.ap_phan`) và
// Postgres ép lần cuối. Dùng ở mọi khối thu: HoaDonMot, NhomThu, NoKhac (quầy
// dịch vụ / thuốc) và BanLeThu (Nhà thuốc).

import { useEffect, useId, useState } from "react";

import Button from "@/components/ui/Button";
import ChipChon from "@/components/ui/ChipChon";
import { docSoTien, tien, type PhanGui } from "@/lib/hinh-thuc-thu";

import { ChonTaiKhoan, useTaiKhoanNhan } from "./TaiKhoanNhan";

export interface KetQuaChia {
  /** Các phần sẽ gửi (đã đúng tổng khi `hopLe`). */
  phan: PhanGui[];
  hopLe: boolean;
  /** Câu nhắc khi chưa hợp lệ (thiếu số, khách đưa ít hơn…). */
  nhac: string | null;
  /** Ảnh chuyển khoản đã chọn — cha tải lên khi có mã lần thu. */
  anh: File | null;
  /** Có phần chuyển khoản → lần thu chờ xác minh. */
  coChuyenKhoan: boolean;
  /** Trả cả lần bằng ví của khách (``VI``, 3c) — không phần, không tiền vào két. */
  vi?: boolean;
  /** Khách trả lần này khi KHÁC hoá đơn: thiếu → còn thu tiếp, dư → vào ví. */
  thucThu?: number;
}

const O_SO =
  "min-h-10 w-32 rounded-control border border-line bg-surface px-3 text-right text-sm tabular-nums text-ink sm:min-h-8";

export function tinhChia(
  tong: number,
  tm: boolean,
  ck: boolean,
  soCk: number | null,
  khachDua: number | null,
): Omit<KetQuaChia, "anh"> {
  if (!tm && !ck) {
    return { phan: [], hopLe: false, nhac: "Chọn hình thức thu.", coChuyenKhoan: false };
  }
  let phanTm = 0;
  let phanCk = 0;
  if (tm && ck) {
    if (soCk == null || soCk <= 0 || soCk >= tong) {
      return {
        phan: [],
        hopLe: false,
        nhac: `Gõ số chuyển khoản (lớn hơn 0, nhỏ hơn ${tien(tong)}).`,
        coChuyenKhoan: true,
      };
    }
    phanCk = soCk;
    phanTm = tong - soCk;
  } else if (tm) {
    phanTm = tong;
  } else {
    phanCk = tong;
  }
  if (tm && khachDua != null && khachDua > 0 && khachDua < phanTm) {
    return {
      phan: [],
      hopLe: false,
      nhac: `Khách đưa ${tien(khachDua)} — còn thiếu ${tien(phanTm - khachDua)} tiền mặt.`,
      coChuyenKhoan: ck,
    };
  }
  const phan: PhanGui[] = [];
  if (phanTm > 0) {
    phan.push({
      hinh_thuc: "CASH",
      so_tien: phanTm,
      ...(khachDua != null && khachDua > phanTm ? { khach_dua: khachDua } : {}),
    });
  }
  if (phanCk > 0) phan.push({ hinh_thuc: "TRANSFER", so_tien: phanCk });
  return { phan, hopLe: phan.length > 0, nhac: null, coChuyenKhoan: phanCk > 0 };
}

export default function ChiaHinhThuc({
  tong: tongHoaDon,
  visitId,
  vi = 0,
  choTraKhac = false,
  onDoi,
}: {
  tong: number;
  /** Tiền dịch vụ: cho khách trả thiếu / dư so với hoá đơn (thuốc phải trả đủ). */
  choTraKhac?: boolean;
  /** Lượt đang thu — để máy chủ trả tài khoản nhận của đúng cơ sở. */
  visitId?: string | null;
  /** Ví khách còn (máy chủ tính); > 0 mới hiện chip Ví. Máy chủ chặn ví âm (409). */
  vi?: number;
  onDoi: (kq: KetQuaChia) => void;
}) {
  const id = useId();
  const [tm, setTm] = useState(true);
  const [ck, setCk] = useState(false);
  const [dungVi, setDungVi] = useState(false);
  const [soCkChu, setSoCkChu] = useState("");
  const [khachDuaChu, setKhachDuaChu] = useState("");
  const [anh, setAnh] = useState<File | null>(null);

  const [tkChon, setTkChon] = useState<string | null>(null);
  const tkNhan = useTaiKhoanNhan(visitId);
  // Tài khoản thu ngân bấm > tài khoản máy chủ chọn sẵn.
  const tk = tkChon && tkNhan.dung.some((t) => t.id === tkChon) ? tkChon : tkNhan.macDinh;

  // Số khách trả LẦN NÀY (để trống = trả đủ hoá đơn); mọi ô bên dưới chia số này.
  const [traChu, setTraChu] = useState("");
  const traSo = choTraKhac ? docSoTien(traChu) : null;
  const tong = traSo != null && traSo > 0 ? traSo : tongHoaDon;
  const lech = tong - tongHoaDon;

  const soCk = docSoTien(soCkChu);
  const khachDua = docSoTien(khachDuaChu);
  const coVi = dungVi && vi > 0;
  const kq0 = tinhChia(tong, tm && !coVi, ck && !coVi, soCk, khachDua);
  const thieuTk = kq0.hopLe && kq0.coChuyenKhoan && tkNhan.dung.length >= 2 && !tk;
  const kq = coVi
    ? {
        phan: [],
        hopLe: vi >= tong && lech <= 0,
        nhac:
          vi < tong
            ? `Ví còn ${tien(vi)} — không đủ ${tien(tong)}.`
            : lech > 0
              ? "Trả bằng ví thì không trả dư được."
              : null,
        coChuyenKhoan: false,
        vi: true,
      }
    : {
        ...kq0,
        hopLe: kq0.hopLe && !thieuTk,
        nhac: thieuTk ? "Chọn tài khoản nhận chuyển khoản." : kq0.nhac,
        phan: kq0.phan.map((p) => (p.hinh_thuc === "TRANSFER" && tk ? { ...p, tai_khoan_id: tk } : p)),
      };
  const phanTm = kq.phan.find((p) => p.hinh_thuc === "CASH")?.so_tien ?? (tm && !ck ? tong : null);
  const traLai = tm && !coVi && khachDua != null && phanTm != null && khachDua > phanTm ? khachDua - phanTm : null;

  const thucThu = lech !== 0 ? tong : undefined;
  const dauVet = JSON.stringify([kq, thucThu]) + (anh ? `${anh.name}:${anh.size}` : "");
  useEffect(() => {
    onDoi({ ...kq, thucThu, anh: ck && !coVi ? anh : null });
    // `dauVet` gói đủ mọi thứ cha cần — tránh gọi lại mỗi lần cha vẽ lại.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dauVet]);

  const tmCa = tm && ck && !coVi;
  const chonTm = tm && !coVi;
  const chonCk = ck && !coVi;
  return (
    <div className="space-y-2" role="group" aria-label="Hình thức thu">
      <div className="flex flex-wrap items-center gap-2">
        <ChipChon chon={chonTm} onDoi={() => (coVi ? (setDungVi(false), setTm(true)) : setTm((v) => !v))}>
          Tiền mặt
        </ChipChon>
        <ChipChon chon={chonCk} onDoi={() => (coVi ? (setDungVi(false), setCk(true)) : setCk((v) => !v))}>
          Chuyển khoản
        </ChipChon>
        {vi > 0 ? (
          <ChipChon chon={coVi} onDoi={() => setDungVi((v) => !v)}>
            Ví (còn {tien(vi)})
          </ChipChon>
        ) : null}
        {tmCa ? (
          <span className="text-meta text-ink-muted">khách trả bằng cả hai</span>
        ) : null}
      </div>

      {tmCa ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <label className="flex items-center gap-2 text-meta text-ink-soft" htmlFor={`${id}-ck`}>
            Chuyển khoản
            <input
              id={`${id}-ck`}
              inputMode="numeric"
              value={soCkChu}
              onChange={(e) => setSoCkChu(e.target.value)}
              placeholder="vd 200000"
              className={O_SO}
            />
          </label>
          <label className="flex items-center gap-2 text-meta text-ink-soft" htmlFor={`${id}-tm`}>
            Tiền mặt
            <input
              id={`${id}-tm`}
              inputMode="numeric"
              value={soCk != null && soCk > 0 && soCk < tong ? (tong - soCk).toLocaleString("vi-VN") : ""}
              onChange={(e) => {
                const so = docSoTien(e.target.value);
                setSoCkChu(so != null && so < tong ? String(tong - so) : "");
              }}
              placeholder="tự tính"
              className={O_SO}
            />
          </label>
        </div>
      ) : null}

      {chonTm ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <label className="flex items-center gap-2 text-meta text-ink-soft" htmlFor={`${id}-dua`}>
            Khách đưa (tiền mặt)
            <input
              id={`${id}-dua`}
              inputMode="numeric"
              value={khachDuaChu}
              onChange={(e) => setKhachDuaChu(e.target.value)}
              placeholder="không bắt buộc"
              className={O_SO}
            />
          </label>
          {traLai != null ? (
            <span className="text-body font-semibold text-success">Trả lại khách {tien(traLai)}</span>
          ) : null}
          {choTraKhac && traLai != null ? (
            <Button
              type="button"
              size="sm"
              variant="soft"
              onClick={() => {
                setTraChu(String(tong + traLai));
                setKhachDuaChu("");
              }}
            >
              Giữ {tien(traLai)} vào ví khách
            </Button>
          ) : null}
        </div>
      ) : null}

      {choTraKhac ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <label className="flex items-center gap-2 text-meta text-ink-soft" htmlFor={`${id}-tra`}>
            Khách trả lần này
            <input
              id={`${id}-tra`}
              inputMode="numeric"
              value={traChu}
              onChange={(e) => setTraChu(e.target.value)}
              placeholder="để trống = đủ"
              className={O_SO}
            />
          </label>
          {lech < 0 ? (
            <span className="text-body font-semibold text-warning">Còn thiếu {tien(-lech)} — thu tiếp lần sau</span>
          ) : null}
          {lech > 0 ? (
            <span className="text-body font-semibold text-success">Dư {tien(lech)} — vào ví khách</span>
          ) : null}
        </div>
      ) : null}

      {chonCk ? <ChonTaiKhoan dung={tkNhan.dung} chon={tk} onChon={setTkChon} /> : null}

      {chonCk ? (
        <label className="flex flex-wrap items-center gap-2 text-meta text-ink-soft">
          Ảnh chuyển khoản (không bắt buộc)
          <input
            type="file"
            accept="image/*"
            capture="environment"
            onChange={(e) => setAnh(e.target.files?.[0] ?? null)}
            className="max-w-full text-meta text-ink-soft file:mr-2 file:min-h-8 file:rounded-control file:border-0 file:bg-surface-muted file:px-3 file:text-meta file:font-medium file:text-ink"
          />
        </label>
      ) : null}

      {kq.nhac ? <p className="text-meta text-warning">{kq.nhac}</p> : null}
    </div>
  );
}
