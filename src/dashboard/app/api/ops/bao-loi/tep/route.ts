// /api/ops/bao-loi/tep?id=… — nội dung một ảnh/video của phiếu báo lỗi
// (03/12/2026). Chuyển tiếp theo luồng, giữ nguyên Range để trình phát tua được
// video mà không tải lại từ đầu. Quyền (`ops.view`) do FastAPI quyết.
import { NextResponse } from "next/server";

import { getCallerAuthHeaders } from "../../../../../lib/backend-proxy";

const API_BASE = process.env.CLINIC_API_URL;

export async function GET(request: Request) {
  if (!API_BASE) {
    return NextResponse.json({ error: "CLINIC_API_URL chưa được cấu hình." }, { status: 503 });
  }
  const auth = await getCallerAuthHeaders();
  if (!auth) return NextResponse.json({ error: "Chưa đăng nhập" }, { status: 401 });
  const id = new URL(request.url).searchParams.get("id") ?? "";
  if (!/^[0-9a-f-]{36}$/i.test(id)) {
    return NextResponse.json({ error: "Thiếu mã tệp." }, { status: 400 });
  }
  const range = request.headers.get("range");
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/v1/ops/bao-loi/tep/${id}`, {
      headers: range ? { ...auth, Range: range } : auth,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ error: "Không kết nối được máy chủ xử lý" }, { status: 502 });
  }
  const ra: Record<string, string> = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
  };
  for (const h of ["content-type", "content-length", "content-range", "accept-ranges"]) {
    const v = res.headers.get(h);
    if (v) ra[h] = v;
  }
  return new Response(res.body, { status: res.status, headers: ra });
}
