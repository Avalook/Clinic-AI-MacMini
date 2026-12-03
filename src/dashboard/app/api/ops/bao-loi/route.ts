// /api/ops/bao-loi — quản lý xem + xử lý phiếu báo lỗi của nhân viên (03/12/2026).
//   GET  [?trang_thai=moi|dang_sua|da_sua|bo_qua]  → /api/v1/ops/bao-loi
//   POST {phieu_id, trang_thai, ghi_chu?}          → /api/v1/ops/bao-loi/{id}/trang-thai
// Quyền do máy chủ quyết (`ops.view`); ở đây không gác thêm.
import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

const TRANG_THAI = new Set(["moi", "dang_sua", "da_sua", "bo_qua"]);

export async function GET(request: Request) {
  const tt = new URL(request.url).searchParams.get("trang_thai");
  const q = new URLSearchParams();
  if (tt && TRANG_THAI.has(tt)) q.set("trang_thai", tt);
  return proxyJsonToBackend("GET", `/api/v1/ops/bao-loi?${q.toString()}`, undefined);
}

export async function POST(request: Request) {
  const body = (await request.json().catch(() => null)) as {
    phieu_id?: string;
    trang_thai?: string;
    ghi_chu?: string | null;
  } | null;
  if (!body?.phieu_id || !/^[0-9a-f-]{36}$/i.test(body.phieu_id)) {
    return Response.json({ error: "Thiếu mã phiếu." }, { status: 400 });
  }
  return proxyJsonToBackend("POST", `/api/v1/ops/bao-loi/${body.phieu_id}/trang-thai`, {
    trang_thai: body.trang_thai,
    ghi_chu: body.ghi_chu ?? null,
  });
}
