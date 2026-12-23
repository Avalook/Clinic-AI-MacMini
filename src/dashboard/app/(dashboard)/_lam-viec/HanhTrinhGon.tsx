"use client";

// HÀNH TRÌNH KHÁCH dạng GỌN — các mảnh ghép, CHỈ VẼ (máy chủ quyết màu, tên, chỗ
// khách đang ở: `services/doan_hanh_trinh.py`, `hanh_trinh_khach_service.py`).
//
//   · `DangOGon`         — "Đã về  Check-out 22:26  [xong buổi]".
//   · `ThanhDoan`        — thanh màu không tên (chỗ hẹp: Trang chủ, Xem lượt).
//   · `ThanhDoanCoTen`   — thanh màu có tên trên từng đoạn (màn Hành trình).
//   · `DongHanhTrinhGon` — ba thứ xếp dọc: đang ở + thanh không tên + dòng phụ.

import Chip from "@/components/ui/Chip";
import {
  chipGon,
  dongPhuGon,
  moTaDoan,
  noiGon,
  type HanhTrinhGon,
  type TrangThaiBuoc,
} from "@/lib/hanh-trinh-khach";

const MAU_DOAN: Record<TrangThaiBuoc, string> = {
  xong: "bg-success",
  dang: "bg-status-in-progress",
  cho: "bg-warning",
  doi_tac: "bg-status-dang-o",
  chua: "bg-surface-sunken",
  khong: "bg-surface-sunken",
};

/** Đoạn XONG mà máy chủ gắn "bấm dồn?" — xanh nhạt, khác xanh đặc "xong" thật. */
const MAU_DOAN_BAM_DON = "bg-success/40";

function mauDoan(d: TrangThaiBuoc, bamDon?: boolean): string {
  return bamDon ? MAU_DOAN_BAM_DON : MAU_DOAN[d];
}

/** Khách đang ở đâu — một cụm, đứng được cạnh tên khách (màn hẹp tự xuống dòng). */
export function DangOGon({ gon, bayGio }: { gon: HanhTrinhGon; bayGio: number }) {
  const chip = chipGon(gon, bayGio);
  return (
    <span className="inline-flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
      <span className="text-meta text-ink-muted">{gon.nhan}</span>
      <span className="text-emph font-semibold text-ink">{noiGon(gon)}</span>
      {chip ? (
        <Chip tone={chip.tone} className="tabular-nums">
          {chip.nhan}
        </Chip>
      ) : null}
    </span>
  );
}

/** Thanh đoạn màu — mỗi bước / mỗi dịch vụ một đoạn, ĐÚNG thứ tự và màu chấm /
 *  viền thẻ của khung đầy đủ. */
export function ThanhDoan({ doan, bamDon }: { doan: TrangThaiBuoc[]; bamDon?: boolean[] }) {
  if (doan.length === 0) return null;
  return (
    <div className="mt-1.5 flex gap-1" aria-hidden="true">
      {doan.map((d, i) => (
        <span key={i} className={`h-1.5 flex-1 rounded-chip ${mauDoan(d, bamDon?.[i])}`} />
      ))}
    </div>
  );
}

/** Thanh có TÊN trên từng đoạn (Tuyền 23/12/2026: thanh không tên thì phải bấm
 *  vào mới biết). Tên dài xuống dòng trong ô của nó, vạch màu dồn đáy nên luôn
 *  thẳng hàng; hết chỗ ngang thì cả ô sang hàng dưới, không bóp chữ. */
export function ThanhDoanCoTen({ gon }: { gon: HanhTrinhGon }) {
  const ten = gon.doan_ten;
  // Máy chủ cũ chưa trả tên (giữa lúc deploy) → thanh không tên như trước.
  if (!ten || ten.length !== gon.doan.length) {
    return <ThanhDoan doan={gon.doan} bamDon={gon.doan_bam_don} />;
  }
  return (
    <ol className="grid grid-cols-[repeat(auto-fit,minmax(4.5rem,1fr))] gap-x-1 gap-y-2">
      {gon.doan.map((d, i) => {
        const moTa = moTaDoan(d, gon.doan_ly_do?.[i]);
        const mo = d === "chua" || d === "khong";
        return (
          <li key={i} title={`${ten[i]}: ${moTa}`} className="flex min-w-0 flex-col justify-end gap-1">
            <span className={`pr-1 text-meta wrap-anywhere ${mo ? "text-ink-muted" : "text-ink"}`}>
              {ten[i]}
              <span className="sr-only">: {moTa}</span>
            </span>
            <span
              aria-hidden="true"
              className={`h-1.5 rounded-chip ${mauDoan(d, gon.doan_bam_don?.[i])}`}
            />
          </li>
        );
      })}
    </ol>
  );
}

/** Dòng gọn: "Đang ở  Phòng siêu âm 1  [đang làm từ 10:58 · 6′]" + thanh + dòng phụ. */
export function DongHanhTrinhGon({ gon, bayGio }: { gon: HanhTrinhGon; bayGio: number }) {
  const phu = dongPhuGon(gon);
  return (
    <div className="min-w-0">
      <p className="flex">
        <DangOGon gon={gon} bayGio={bayGio} />
      </p>
      <ThanhDoan doan={gon.doan} bamDon={gon.doan_bam_don} />
      {phu ? <p className="mt-1 text-meta text-ink-muted">{phu}</p> : null}
    </div>
  );
}
