// Danh sách dòng lệch trong hộp "Chốt kiểm kê?" của Kiểm ca — tách khỏi KiemKeCa.tsx
// (02/12/2026) để màn không vượt trần dòng khi thêm đếm theo lô. Một ô lý do mỗi
// THUỐC; thuốc đếm theo lô thì kê thêm lô nào lệch bao nhiêu (máy chủ tính).

import { INPUT } from "../../form-ui";
import { khoaDong } from "./dong-kiem-ca";
import { soKho } from "./gui-kho";
import type { DongLech } from "./kiem-ca-kieu";

export default function DongLechChot({
  lech,
  lyDo,
  datLyDo,
}: {
  lech: DongLech[];
  lyDo: Record<string, string>;
  datLyDo: (khoa: string, v: string) => void;
}) {
  if (lech.length === 0) return null;
  return (
    <ul className="space-y-2">
      {lech.map((d) => {
        const k = khoaDong(d.drug_catalog_id, d.don_vi);
        return (
          <li key={k} className="space-y-1">
            <p className="text-meta text-ink">
              <span className="font-medium">{d.ten}</span> · đếm {soKho(d.dem)} {d.don_vi}, sổ{" "}
              {soKho(d.ton_may)}
              {d.giao_chua_gan_lo ? `, đã giao chưa gắn lô ${soKho(d.giao_chua_gan_lo)}` : ""} ·{" "}
              {Number(d.lech) === 0 ? (
                "tổng khớp, lệch giữa các lô"
              ) : (
                <>
                  lệch{" "}
                  <span className="font-semibold text-danger">
                    {d.lech > 0 ? "+" : ""}
                    {soKho(d.lech)}
                  </span>
                </>
              )}
            </p>
            {(d.lo ?? [])
              .filter((l) => Number(l.lech) !== 0)
              .map((l) => (
                <p key={l.batch_code} className="text-meta text-ink-muted">
                  Lô {l.batch_code}: đếm {soKho(l.dem)}, sổ {soKho(l.ton_may)} · lệch{" "}
                  {Number(l.lech) > 0 ? "+" : ""}
                  {soKho(l.lech)}
                </p>
              ))}
            <input
              value={lyDo[k] ?? ""}
              maxLength={500}
              aria-label={`Lý do lệch — ${d.ten}`}
              placeholder="Vỡ, thất lạc, đếm nhầm…"
              onChange={(e) => datLyDo(k, e.target.value)}
              className={INPUT}
            />
          </li>
        );
      })}
    </ul>
  );
}
