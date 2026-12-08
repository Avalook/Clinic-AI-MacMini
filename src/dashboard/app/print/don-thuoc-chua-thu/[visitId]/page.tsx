// IN ĐƠN THUỐC CHƯA THU TIỀN của một lượt (Tuyền 03/12/2026): nút "In" cạnh "Tạo bill"
// ở khối thu tiền thuốc — khách cầm đơn đi khi chưa trả. Dữ liệu + quyền do máy chủ
// (GET /api/v1/cashier/don-chua-thu/{visit}); lượt đã thu → 409, in hoá đơn thuốc thay.
import InDonChuaThu from "./InDonChuaThu";

export const dynamic = "force-dynamic";
export const metadata = { title: "In đơn thuốc chưa thu · ClinicAI" };

export default async function InDonChuaThuPage({
  params,
}: {
  params: Promise<{ visitId: string }>;
}) {
  const { visitId } = await params;
  return <InDonChuaThu visitId={visitId} />;
}
