// Các bước ghi của một lần kiểm kê (G6) → FastAPI. Danh sách trắng: một
// `[buoc]` trần sẽ mở luôn cả đường thêm sau này mà chưa ai cân nhắc.
//   dem · chep-lan-gan-nhat (08/12, thay dung-so-cuoi-ca-truoc) · chot (số đếm thành
//   tồn thật ngay) · dieu-chinh (phiếu cũ chưa ghi sổ) · hoan-tac-dieu-chinh.
//   Không còn sua-so-dem (Tuyền 08/12: sai thì kiểm lần mới, có lý do).

import { NextResponse } from "next/server";
import { getSupabaseServer } from "../../../../../../lib/supabase-server";
import { proxyJsonToBackend } from "../../../../../../lib/backend-proxy";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const BUOC = new Set(["dem", "chep-lan-gan-nhat", "chot", "dieu-chinh", "hoan-tac-dieu-chinh"]);

/** Chỉ đọc: dòng nào lệch trước khi chốt, để màn hỏi lý do từng dòng. */
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string; buoc: string }> },
) {
  const caller = await getSupabaseServer();
  const {
    data: { user },
  } = await caller.auth.getUser();
  if (!user) return NextResponse.json({ error: "Unauthorised" }, { status: 401 });
  const { id, buoc } = await params;
  if (!UUID_RE.test(id) || buoc !== "xem-lech") {
    return NextResponse.json({ error: `Không đọc được: ${buoc}` }, { status: 400 });
  }
  return proxyJsonToBackend("GET", `/api/v1/pharmacy/kiem-ke-ca/${id}/xem-lech`, undefined);
}

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string; buoc: string }> },
) {
  const caller = await getSupabaseServer();
  const {
    data: { user },
  } = await caller.auth.getUser();
  if (!user) return NextResponse.json({ error: "Unauthorised" }, { status: 401 });
  const { id, buoc } = await params;
  if (!UUID_RE.test(id) || !BUOC.has(buoc)) {
    return NextResponse.json({ error: `Thao tác không hợp lệ: ${buoc}` }, { status: 400 });
  }
  // Các bước không có thân (chốt, dùng số cuối ca trước, hoàn tác) gửi `{}`.
  const body: unknown = await request.json().catch(() => ({}));
  // "★ Dùng lại số lần này" (08/12): chép đúng lần `nguon_id`. Rơi tham số này thì máy
  // chủ chép lần ★ gần nhất — nhân viên tưởng đã lấy lại số lần cũ (bấm thử 08/12).
  const nguon = new URL(request.url).searchParams.get("nguon_id");
  const qs = buoc === "chep-lan-gan-nhat" && nguon && UUID_RE.test(nguon) ? `?nguon_id=${nguon}` : "";
  // Query nối NGOÀI chuỗi đường dẫn: máy kiểm `test_dashboard_backend_paths` đọc chuỗi này.
  return proxyJsonToBackend("POST", `/api/v1/pharmacy/kiem-ke-ca/${id}/${buoc}` + qs, body);
}
