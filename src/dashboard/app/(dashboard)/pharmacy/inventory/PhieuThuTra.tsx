// Khách trả thuốc — danh sách PHIẾU THU của khách (Tuyền 03/12/2026: khách → phiếu →
// bấm phiếu nào mới bung phiếu ấy). Máy chủ đã gom dòng theo phiếu và tính sẵn cờ
// `con_tra_duoc` / `da_tra_het`; màn này chỉ vẽ và giữ ô "Trả".

import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";

import { TBL_DIV, TBL_HEAD, TBL_WRAP } from "../../form-ui";
import { soKho, tienVnd } from "./gui-kho";

export interface DongDon {
  dispense_txn_id: string;
  giao_luc: string;
  ten: string;
  lo: string;
  don_vi: string | null;
  da_giao: string | number;
  con_tra: string | number;
  da_tra_het: boolean;
  tien: number | null;
}

export interface PhieuThu {
  id: string | null;
  ma: string;
  luc: string;
  tong: number | null;
  con_tra_duoc: boolean;
  dong: DongDon[];
}

export interface XemDong {
  dispense_txn_id: string;
  tien: number | null;
  loi: string | null;
}

export const ngayVn = (iso: string) =>
  new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });

export function DanhSachPhieuThu({
  phieu,
  so,
  setSo,
  xemDong,
  khoa,
}: {
  phieu: PhieuThu[];
  so: Record<string, string>;
  setSo: (v: Record<string, string>) => void;
  xemDong: (id: string) => XemDong | undefined;
  khoa: boolean;
}) {
  // Một phiếu duy nhất thì mở sẵn; nhiều phiếu thì bấm mới bung.
  const [mo, setMo] = useState<Record<string, boolean>>(() =>
    phieu.length === 1 ? { [phieu[0].id ?? "khong"]: true } : {},
  );
  if (phieu.length === 0) {
    return (
      <p className="rounded-control px-3 py-6 text-center text-ink-muted ring-1 ring-line">
        Khách chưa được giao thuốc nào trong 180 ngày.
      </p>
    );
  }
  return (
    <ul className="space-y-2">
      {phieu.map((p) => {
        const k = p.id ?? "khong";
        const dangMo = !!mo[k];
        const dangGo = p.dong.some((d) => (so[d.dispense_txn_id] ?? "").trim() !== "");
        return (
          <li key={k} className="rounded-control ring-1 ring-line">
            <button
              type="button"
              aria-expanded={dangMo}
              onClick={() => setMo({ ...mo, [k]: !dangMo })}
              className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-left hover:bg-brand-50"
            >
              {dangMo ? (
                <ChevronDown aria-hidden className="size-4 text-ink-muted" />
              ) : (
                <ChevronRight aria-hidden className="size-4 text-ink-muted" />
              )}
              <span className="font-medium">{p.ma}</span>
              <span className="text-ink-muted">{ngayVn(p.luc)}</span>
              <span className="text-ink-muted">{p.dong.length} thuốc</span>
              {p.tong !== null ? <span className="ml-auto font-medium">{tienVnd(p.tong)}</span> : null}
              {!p.con_tra_duoc ? <span className="text-meta text-ink-muted">đã trả hết</span> : null}
              {dangGo && !dangMo ? <span className="text-meta text-brand-700">đang nhập trả</span> : null}
            </button>
            {dangMo ? <BangDong dong={p.dong} so={so} setSo={setSo} xemDong={xemDong} khoa={khoa} /> : null}
          </li>
        );
      })}
    </ul>
  );
}

function BangDong({
  dong,
  so,
  setSo,
  xemDong,
  khoa,
}: {
  dong: DongDon[];
  so: Record<string, string>;
  setSo: (v: Record<string, string>) => void;
  xemDong: (id: string) => XemDong | undefined;
  khoa: boolean;
}) {
  return (
    <div className={`${TBL_WRAP} overflow-x-auto rounded-t-none border-t border-line`}>
      <table className="w-full min-w-3xl text-left text-body">
        <thead className={TBL_HEAD}>
          <tr>
            <th className="px-3 py-2">Ngày giao</th>
            <th className="px-3 py-2">Thuốc</th>
            <th className="px-3 py-2">Lô</th>
            <th className="px-3 py-2 text-right">Đã giao</th>
            <th className="px-3 py-2 text-right">Tiền</th>
            <th className="px-3 py-2 text-right">Trả</th>
            <th className="px-3 py-2 text-right">Tiền trả lại</th>
          </tr>
        </thead>
        <tbody className={TBL_DIV}>
          {dong.map((d) => {
            const x = xemDong(d.dispense_txn_id);
            return (
              <tr key={d.dispense_txn_id} className="align-top">
                <td className="px-3 py-2 whitespace-nowrap">{ngayVn(d.giao_luc)}</td>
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
                    disabled={d.da_tra_het || khoa}
                    placeholder={d.da_tra_het ? "đã trả hết" : `≤ ${soKho(d.con_tra)}`}
                    value={so[d.dispense_txn_id] ?? ""}
                    onChange={(e) => setSo({ ...so, [d.dispense_txn_id]: e.target.value })}
                    className={`h-9 w-24 rounded-control px-2 text-right ring-1 ring-inset ${
                      x?.loi ? "ring-danger" : "ring-line-strong"
                    }`}
                  />
                  {x?.loi ? <p className="mt-1 text-meta text-danger">{x.loi}</p> : null}
                </td>
                <td className="px-3 py-2 text-right whitespace-nowrap">{x && !x.loi ? tienVnd(x.tien) : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
