// Khung bảng dùng chung của các tab phụ ở bàn xét nghiệm.

import type { ReactNode } from "react";

export const TH = "px-3 py-2 text-left text-label font-semibold uppercase tracking-wide text-ink-muted";
export const TD = "px-3 py-2 align-top";

export default function Bang({ dau, children, rong }: { dau: ReactNode; children: ReactNode; rong: string | null }) {
  return (
    <div className="overflow-x-auto rounded-card border border-line bg-surface shadow-card">
      <table className="w-full min-w-max text-meta text-ink">
        <thead className="border-b border-line bg-surface-muted">{dau}</thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
      {rong ? <p className="px-4 py-3 text-body text-ink-muted">{rong}</p> : null}
    </div>
  );
}
