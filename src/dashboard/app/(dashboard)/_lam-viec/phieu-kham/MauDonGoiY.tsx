"use client";

// Hàng nút đầu khối Đơn thuốc (Tuyền 09/12/2026): [Thuốc có ở kho / quầy] ·
// Phổ biến 1 · 2 · 3 · Đơn gần nhất. Bấm một mẫu = đơn CHUYỂN HẲN thành mẫu đó
// (`donTheoMau`) — chọn mẫu 1 rồi mẫu 2 là đơn 2, không cộng dồn; vẫn thêm thuốc
// từ kho được. Đơn chốt là danh sách đang hiện bên dưới, lưu qua đường lưu đơn sẵn có.
//
// Máy chủ chọn mẫu + bỏ thuốc không kê được (`services/thuoc/mau_don_goi_y.py`).

import { useEffect, useState, type ReactNode } from "react";

import Button from "@/components/ui/Button";
import {
  chuPhuMau,
  chuThuocMau,
  donTheoMau,
  mauDangKhop,
  type MauDon,
  type MauDonGoiY,
} from "@/lib/mau-don";
import type { DongThuoc, MauThuoc } from "@/lib/phieu-kham";

/** Cỡ chung cho mọi nút trong hàng (cả nút kho; dùng với size="md"): kín ô lưới,
 * chữ canh trái. `!` vì `buttonClass` đã có h-8/justify-center/nowrap — Tailwind
 * không chọn theo thứ tự lớp. Khối ở bàn khám chỉ ~560px: 5 nút cỡ "lg" không vừa. */
export const NUT_HANG =
  "h-auto! min-h-10 w-full justify-start! whitespace-normal! py-1.5 text-left";

/** Chữ trong nút: tên + một dòng phụ nhỏ. Tên giữ một dòng ("Phổ biến / 1" gãy
 * trông như lỗi), trừ khi `xuongDong` — chỉ nút kho, tên dài nhất hàng. */
export function ChuNut({ ten, phu, xuongDong = false }: { ten: string; phu: string | null; xuongDong?: boolean }) {
  const lopTen = xuongDong ? "" : "whitespace-nowrap";
  if (!phu) return <span className={lopTen}>{ten}</span>;
  return (
    <span className="flex flex-col items-start leading-tight">
      <span className={lopTen}>{ten}</span>
      <span className="text-label font-normal text-ink-muted">{phu}</span>
    </span>
  );
}

export default function MauDonGoiY({
  visitId,
  dong,
  mauThuoc,
  onDoi,
  nutKho,
}: {
  visitId: string;
  dong: DongThuoc[];
  mauThuoc: MauThuoc[];
  onDoi: (dong: DongThuoc[]) => void;
  /** Nút "Thuốc có ở kho / quầy" — đứng đầu hàng; nhận mẫu đang khớp để bấm kho
   *  thì đơn về trống (`bamNutKho`). */
  nutKho: (dangKhop: string | null) => ReactNode;
}) {
  const [goiY, setGoiY] = useState<MauDonGoiY | null>(null);
  const [bao, setBao] = useState<string | null>(null);
  // Tải hỏng thì NÓI ra + cho thử lại: ẩn im thì người kê không biết có mẫu
  // (staging 09/12: API khởi động lại đúng lúc mở phiếu → khối biến mất).
  const [loi, setLoi] = useState(false);
  const [lan, setLan] = useState(0);

  useEffect(() => {
    let bo = false;
    fetch(`/api/phieu-kham?visit_id=${visitId}&xem=mau-don`)
      .then((r) => (r.ok ? (r.json() as Promise<MauDonGoiY>) : null))
      .then((kq) => {
        if (bo) return;
        if (kq) setGoiY(kq);
        else setLoi(true);
      })
      .catch(() => {
        if (!bo) setLoi(true);
      });
    return () => {
      bo = true;
    };
  }, [visitId, lan]);

  const ds = goiY?.mau ?? [];
  const dang = mauDangKhop(ds, dong);

  const chon = (m: MauDon) => {
    const moi = donTheoMau(m, mauThuoc, dong);
    onDoi(moi);
    setBao(
      `Đơn đã chuyển sang “${m.tieu_de}” (${moi.length} thuốc) — sửa hoặc thêm thuốc bên dưới.` +
        (m.so_dong_bo > 0 ? ` Bỏ ${m.so_dong_bo} thuốc của đơn gốc vì chưa có ở kho / quầy.` : ""),
    );
  };

  return (
    <div className="space-y-2">
      {/* Màn rộng: mọi nút MỘT hàng (Tuyền 09/12), ô rộng theo chữ, thừa chỗ thì giãn
          đều; khối ở bàn khám chỉ ~560px nên chữ dài được xuống dòng. Màn hẹp: lưới 2 cột. */}
      <div className="grid grid-cols-2 items-stretch gap-2 lg:grid-flow-col lg:grid-cols-none lg:auto-cols-auto">
        {nutKho(dang)}
        {ds.map((m) => (
          <Button
            key={m.ma}
            type="button"
            size="md"
            className={NUT_HANG}
            variant={dang === m.ma ? "soft" : "secondary"}
            aria-pressed={dang === m.ma}
            title={chuThuocMau(m)}
            onClick={() => chon(m)}
          >
            <ChuNut ten={m.tieu_de} phu={chuPhuMau(m)} />
          </Button>
        ))}
        {loi ? (
          <span className="flex items-center gap-1 text-meta text-ink-muted" role="status">
            Không tải được mẫu đơn — vẫn kê tay được.
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                setLoi(false);
                setLan((n) => n + 1);
              }}
            >
              Thử lại
            </Button>
          </span>
        ) : null}
      </div>
      {/* Câu "đã chuyển sang mẫu" chỉ đúng khi đơn còn là mẫu đó. */}
      {bao && dang ? (
        <p className="text-meta text-success" role="status">
          {bao}
        </p>
      ) : null}
    </div>
  );
}
