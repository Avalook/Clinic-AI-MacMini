// IN PHIẾU HOÀN THUỐC (Tuyền 03/12/2026): `?phieu=<phiếu HT->` (nút 🖨 ở Nhập
// thuốc) hoặc `?luot=<visit>` (nút "Phiếu hoàn thuốc" ở Khách hàng → lượt khám —
// mọi phiếu còn hiệu lực của lượt). Quyền đọc do máy chủ gác
// (`GET /api/v1/pharmacy/khach-tra-thuoc/phieu-in`).
import InPhieuHoanThuoc from "./InPhieuHoanThuoc";

export const dynamic = "force-dynamic";
export const metadata = { title: "In phiếu hoàn thuốc · ClinicAI" };

export default async function InPhieuHoanThuocPage({
  searchParams,
}: {
  searchParams: Promise<{ phieu?: string; luot?: string }>;
}) {
  const { phieu, luot } = await searchParams;
  return <InPhieuHoanThuoc phieu={phieu ?? ""} luot={luot ?? ""} />;
}
