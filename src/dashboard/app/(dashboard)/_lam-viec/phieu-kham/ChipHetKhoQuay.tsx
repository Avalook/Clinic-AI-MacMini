// Cảnh báo cạnh tên thuốc ở ô chọn của bàn khám (Tuyền 03/12/2026): bác sĩ VẪN kê
// được thuốc hết hàng — đơn là chuyên môn; quầy thu sẽ để dòng ấy không tích, không
// thu. Cờ `het_ca_kho_quay` do máy chủ tính bằng đúng hàm của quầy thu — màn không
// tự suy từ chữ tồn.

import Chip from "@/components/ui/Chip";

export default function ChipHetKhoQuay({ het }: { het?: boolean }) {
  if (!het) return null;
  return (
    <Chip
      tone="warning"
      className="ml-2"
      title="Kê được, nhưng quầy chưa có để bán — khách mua nơi khác hoặc chờ nhập"
    >
      Hết ở cả kho và quầy
    </Chip>
  );
}
