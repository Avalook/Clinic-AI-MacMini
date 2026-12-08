// Proxy kiểm kê ở quầy thuốc (G6 14/10/2026; 08/12 gộp đầu / cuối ca) → FastAPI.
// GET danh sách lần (?ngay=) hoặc nhắc "hôm nay chưa kiểm" (?nhac=1&ngay=) · POST mở lần.
// Luật (ngày/số rác → 422, chốt rồi không sửa…) ở máy chủ; route chỉ chuyển tiếp.

import { NextResponse } from "next/server";
import { getSupabaseServer } from "../../../../lib/supabase-server";
import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

async function dangNhap() {
  const caller = await getSupabaseServer();
  const {
    data: { user },
  } = await caller.auth.getUser();
  return user;
}

export async function GET(request: Request) {
  if (!(await dangNhap())) return NextResponse.json({ error: "Unauthorised" }, { status: 401 });
  const q = new URL(request.url).searchParams;
  const tham = new URLSearchParams();
  const ngay = q.get("ngay");
  if (ngay) tham.set("ngay", ngay);
  const duoi = tham.toString() ? `?${tham}` : "";
  // Hai đường cố định (không ghép chuỗi trong mẫu) để test lệch-đường-dẫn đọc được.
  const goc = q.get("nhac") ? "/api/v1/pharmacy/kiem-ke-ca/nhac" : "/api/v1/pharmacy/kiem-ke-ca";
  return proxyJsonToBackend("GET", goc + duoi, undefined);
}

export async function POST(request: Request) {
  if (!(await dangNhap())) return NextResponse.json({ error: "Unauthorised" }, { status: 401 });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON" }, { status: 400 });
  }
  return proxyJsonToBackend("POST", "/api/v1/pharmacy/kiem-ke-ca", body);
}
