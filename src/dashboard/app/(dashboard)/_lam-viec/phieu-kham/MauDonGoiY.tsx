"use client";

// Mẫu đơn gợi ý (Tuyền 09/12/2026) — tối đa BỐN mẫu ở đầu khối Đơn thuốc: đơn gần
// nhất của khách + ba đơn hay dùng nhất của phòng khám. Người kê bấm "Dùng mẫu này"
// → thuốc của mẫu được THÊM vào đơn (thuốc đã có trong đơn giữ nguyên), rồi sửa tiếp
// như kê tay. Không ghi gì riêng: đơn vẫn lưu qua đường lưu đơn sẵn có.
//
// Máy chủ chọn mẫu + bỏ thuốc không kê được (`services/thuoc/mau_don_goi_y.py`).

import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import { chuPhuMau, dongThemTuMau, type MauDon, type MauDonGoiY } from "@/lib/mau-don";
import type { DongThuoc, MauThuoc } from "@/lib/phieu-kham";

export default function MauDonGoiY({
  visitId,
  dong,
  mauThuoc,
  onDoi,
}: {
  visitId: string;
  dong: DongThuoc[];
  mauThuoc: MauThuoc[];
  onDoi: (dong: DongThuoc[]) => void;
}) {
  const [goiY, setGoiY] = useState<MauDonGoiY | null>(null);
  // Đơn còn trống = lúc cần mẫu nhất → mở sẵn; đơn đã có thuốc thì gập.
  const [mo, setMo] = useState<boolean | null>(null);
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

  if (loi) {
    return (
      <p className="flex flex-wrap items-center gap-2 text-meta text-ink-muted" role="status">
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
      </p>
    );
  }
  if (!goiY || goiY.mau.length === 0) return null;
  const dangMo = mo ?? dong.length === 0;

  const dung = (m: MauDon) => {
    const them = dongThemTuMau(m, mauThuoc, dong);
    if (them.length > 0) onDoi([...dong, ...them]);
    setBao(
      them.length > 0
        ? `Đã thêm ${them.length} thuốc từ “${m.tieu_de}” — sửa số lượng / cách dùng bên dưới nếu cần.`
        : `Các thuốc của “${m.tieu_de}” đã có sẵn trong đơn.`,
    );
  };

  return (
    <div className="space-y-2">
      <Button
        type="button"
        size="sm"
        variant="secondary"
        aria-expanded={dangMo}
        onClick={() => setMo(!dangMo)}
      >
        Mẫu đơn ({goiY.mau.length})
      </Button>
      {dangMo ? (
        <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {goiY.mau.map((m) => (
            <li
              key={m.ma}
              className="flex flex-col gap-2 rounded-card border border-hairline bg-surface p-3"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-body font-semibold text-ink">{m.tieu_de}</span>
                <Chip tone={m.loai === "gan_nhat" ? "brand" : "neutral"}>
                  {chuPhuMau(m, goiY.so_ngay)}
                </Chip>
              </div>
              <ul className="flex-1 space-y-0.5 text-meta text-ink-muted">
                {m.dong.map((d) => (
                  <li key={d.drug_catalog_id} className="flex gap-2">
                    <span className="min-w-0 flex-1 truncate text-ink">{d.drug_name_raw}</span>
                    <span className="shrink-0 tabular-nums">{d.quantity}</span>
                  </li>
                ))}
              </ul>
              {m.so_dong_bo > 0 ? (
                <p className="text-meta text-ink-faint">
                  Bỏ {m.so_dong_bo} thuốc của đơn gốc — chưa có ở kho / quầy.
                </p>
              ) : null}
              <Button type="button" size="sm" variant="soft" onClick={() => dung(m)}>
                Dùng mẫu này
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {bao ? (
        <p className="text-meta text-success" role="status">
          {bao}
        </p>
      ) : null}
    </div>
  );
}
