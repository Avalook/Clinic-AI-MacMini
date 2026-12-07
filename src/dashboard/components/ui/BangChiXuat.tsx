import type { OExcel } from "@/lib/xuat-bang-excel";

/** Bảng ẨN chỉ để nút "Xuất Excel" (`XuatBangTrongVung`) đọc — dùng khi bảng trên
 *  màn gói chi tiết sau nút "Xem dòng" (phiếu nhập / chuyển / kiểm): Excel cần MỘT
 *  DÒNG CHO MỖI THUỐC (mã phiếu lặp lại) để lọc, cộng được. Bảng hiện trên màn thì
 *  gắn `data-excel-ignore` để không xuất hai lần. Số truyền số thô, không định dạng
 *  kiểu Việt ("1.050" Excel máy tiếng Anh đọc thành 1,05). */
export default function BangChiXuat({
  ten,
  cot,
  dong,
}: {
  ten: string;
  cot: readonly string[];
  dong: readonly (readonly OExcel[])[];
}) {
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
        {dong.map((d, i) => (
          <tr key={i}>
            {d.map((o, j) => (
              <td key={j}>{o ?? ""}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Số máy chủ trả (có khi là chuỗi "70.000" của numeric) → số thô cho Excel; rỗng giữ rỗng. */
export const soThoExcel = (n: number | string | null | undefined): OExcel =>
  n == null || n === "" ? "" : Number(n);
