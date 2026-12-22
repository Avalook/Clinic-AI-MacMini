"use client";

// Báo cáo tài chính (22/12/2026): chọn khoảng ngày → doanh thu, dòng tiền, nghĩa vụ; bấm
// một con số ra danh sách dòng nguồn. Màn chỉ vẽ — số, phép cân, trần danh sách và quyền
// đều ở máy chủ (`services/tai_chinh/doc/truy_nguon.py`).

import { useState } from "react";
import LichKhoangNgay from "@/components/ui/LichKhoangNgay";
import { fmtDate, fmtDateTime } from "@/lib/datetime";
import { todayVn } from "@/lib/roster";
import { khoangNhanh, type Khoang } from "@/lib/thanh-ngay";
import HopTruyNguon from "./HopTruyNguon";
import KhoiDoanhThu from "./KhoiDoanhThu";
import { KhoiNghiaVu, KhoiTien } from "./KhoiTienNghiaVu";
import { useDoc, type BaoCao, type Mo } from "./kieu";

export default function BaoCaoTaiChinh() {
  const homNay = todayVn();
  const [khoang, setKhoang] = useState<Khoang>({ tu: homNay, den: homNay });
  const [mo, setMo] = useState<Mo | null>(null);
  const q = new URLSearchParams({ tu: khoang.tu, den: khoang.den }).toString();
  const { data, loi, dangTai } = useDoc<BaoCao>(`/api/tai-chinh/bao-cao?${q}`);

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="[&>div>button]:h-10">
          <LichKhoangNgay khoang={khoang} homNay={homNay} nhan="Khoảng ngày xem báo cáo" dangTai={dangTai}
            onChon={k => setKhoang(k ?? khoangNhanh("30-ngay", homNay) ?? { tu: homNay, den: homNay })} />
        </div>
        {data ? (
          <p className="text-meta text-ink-muted">
            Đang xem {data.tu === data.den ? fmtDate(data.tu) : `${fmtDate(data.tu)} – ${fmtDate(data.den)}`}
          </p>
        ) : null}
      </div>
      {loi ? <p role="alert" className="rounded-control bg-danger-bg p-3 text-body text-danger">{loi}</p> : null}
      {dangTai ? <p role="status" className="text-body text-ink-muted">Đang tải báo cáo…</p> : null}
      {data ? (
        <>
          {data.so_tu ? (
            <p role="note" className="rounded-control bg-surface-sunken p-3 text-body text-ink">
              Sổ doanh thu bắt đầu ghi từ {fmtDateTime(data.so_tu)}. Phần trước đó chỉ có tiền vào và ra, chưa có doanh thu; phép cân cũng chỉ tính từ lúc ấy.
            </p>
          ) : null}
          <KhoiDoanhThu bc={data} q={q} onMo={setMo} />
          <KhoiTien bc={data} onMo={setMo} />
          <KhoiNghiaVu bc={data} onMo={setMo} />
        </>
      ) : null}
      {mo ? <HopTruyNguon mo={mo} tu={khoang.tu} den={khoang.den} onDong={() => setMo(null)} /> : null}
    </div>
  );
}
