// /api/bao-loi — PHIẾU BÁO LỖI của nhân viên (nút nổi mọi màn, 03/12/2026).
// Chỉ chuyển tiếp; mọi luật ở FastAPI (`services/bao_loi_service.py`).
//   POST {ho_ten, vai_tro, dang_lam, kho_o_buoc, anh_huong, muc_do, man_hinh,
//         trinh_duyet, co_man, so_tep_chon}  → /api/v1/bao-loi  → {id}
// Tệp gửi sau, từng tệp một: /api/bao-loi/tep?phieu_id=…
import { proxyJsonToBackend } from "../../../lib/backend-proxy";

export async function POST(request: Request) {
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object") {
    return Response.json({ error: "Dữ liệu không hợp lệ." }, { status: 400 });
  }
  return proxyJsonToBackend("POST", "/api/v1/bao-loi", body);
}
