import type { OExcel } from "@/lib/xuat-bang-excel";

/** Một phiếu: ô chung của phiếu (mã, lúc, người lập…) + mỗi dòng thuốc một hàng. */
export interface NhomXuat {
  chung: readonly OExcel[];
  con: readonly (readonly OExcel[])[];
}

/** Bảng ẨN chỉ để nút "Xuất Excel" (`XuatBangTrongVung`) đọc — dùng khi bảng trên
 *  màn gói chi tiết sau nút "Xem dòng" (phiếu nhập / chuyển / kiểm / khách trả): Excel
 *  có MỘT HÀNG CHO MỖI THUỐC, còn ô chung của phiếu GỘP dọc qua các hàng đó (rowSpan →
 *  vùng gộp trong .xlsx) — cái lớn bao cái nhỏ, mã phiếu không lặp lại (Tuyền 07/12).
 *  `cot` = cột chung trước, rồi cột của dòng thuốc. Bảng hiện trên màn thì gắn
 *  `data-excel-ignore`. Số truyền số thô (`data-excel-value`), không định dạng kiểu Việt. */
export default function BangChiXuat({
  ten,
  cot,
  nhom,
}: {
  ten: string;
  cot: readonly string[];
  nhom: readonly NhomXuat[];
}) {
  const o = (v: OExcel, key: string, rowSpan?: number) => (
    <td key={key} rowSpan={rowSpan} data-excel-value={typeof v === "number" ? v : undefined}>
      {v ?? ""}
    </td>
  );
  return (
    <table data-excel-ten={ten} className="hidden" aria-hidden="true">
      <thead>
        <tr>
          {cot.map((c) => (
            <th key={c}>{c}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {nhom.flatMap((n, i) => {
          const con = n.con.length ? n.con : [[]]; // phiếu rỗng vẫn một hàng
          return con.map((d, j) => (
            <tr key={`${i}-${j}`}>
              {j === 0 ? n.chung.map((v, k) => o(v, `c${k}`, con.length)) : null}
              {d.map((v, k) => o(v, `d${k}`))}
            </tr>
          ));
        })}
      </tbody>
    </table>
  );
}

/** Số máy chủ trả (có khi là chuỗi "70.000" của numeric) → số thô cho Excel; rỗng giữ rỗng. */
export const soThoExcel = (n: number | string | null | undefined): OExcel =>
  n == null || n === "" ? "" : Number(n);
