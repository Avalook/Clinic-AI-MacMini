// Bảng "một nhãn + vài cột số" của màn Báo cáo tài chính. Từ 768px là lưới thẳng cột;
// dưới đó mỗi dòng thành một thẻ, tên cột nằm cạnh từng số.

import type { ReactNode } from "react";
import { tien } from "@/lib/hinh-thuc-thu";

export type OSoBam = { so: number; chu?: string; onBam?: () => void; moTa?: string };
export type DongSo = {
  khoa: string; ten: ReactNode; phu?: ReactNode; so: OSoBam[]; dam?: boolean;
  /** Bấm vào TÊN dòng (vd nhóm → lọc danh sách dịch vụ). */
  onTen?: () => void; dangChon?: boolean;
};

const LUOI: Record<number, string> = {
  2: "md:grid-cols-[2fr_1fr_1fr]",
  3: "md:grid-cols-[2fr_1fr_1fr_1fr]",
  4: "md:grid-cols-[2fr_1fr_1fr_1fr_1fr]",
};
const NUT = "min-h-10 rounded-control text-brand-700 underline-offset-2 hover:underline md:min-h-8";

export function SoBam({ o, nhan }: { o: OSoBam; nhan: string }) {
  const chu = o.chu ?? tien(o.so);
  if (!o.onBam) return <span className="tabular-nums">{chu}</span>;
  return (
    <button type="button" onClick={o.onBam} aria-label={`${o.moTa ?? nhan}: ${chu} — xem chi tiết`}
      className={`${NUT} tabular-nums`}>
      {chu}
    </button>
  );
}

export default function BangSo({ cot, dong, nhan }: {
  /** Tên cột đầu rồi tới các cột số. */
  cot: readonly string[]; dong: readonly DongSo[]; nhan: string;
}) {
  const luoi = LUOI[cot.length - 1] ?? LUOI[4];
  return (
    <div role="table" aria-label={nhan} className="text-body text-ink">
      <div role="row" className={`hidden gap-3 border-b border-line pb-2 text-meta text-ink-muted md:grid ${luoi}`}>
        {cot.map((c, i) => <span key={c} role="columnheader" className={i === 0 ? "" : "text-right"}>{c}</span>)}
      </div>
      {dong.map(d => (
        <div key={d.khoa} role="row"
          className={`flex flex-col gap-1 border-b border-hairline py-2 last:border-b-0 md:grid md:items-center md:gap-3 md:py-1 ${luoi} ${d.dam ? "font-semibold" : ""} ${d.dangChon ? "bg-surface-sunken" : ""}`}>
          <span role="cell" className="min-w-0">
            {d.onTen ? (
              <button type="button" onClick={d.onTen} aria-pressed={d.dangChon} className={`${NUT} text-left`}>{d.ten}</button>
            ) : d.ten}
            {d.phu ? <span className="block text-meta font-normal text-ink-muted">{d.phu}</span> : null}
          </span>
          {d.so.map((o, i) => (
            <span key={cot[i + 1]} role="cell" className="flex items-center justify-between gap-3 md:justify-end">
              <span aria-hidden="true" className="text-meta font-normal text-ink-muted md:hidden">{cot[i + 1]}</span>
              <SoBam o={o} nhan={cot[i + 1] ?? ""} />
            </span>
          ))}
        </div>
      ))}
    </div>
  );
}
