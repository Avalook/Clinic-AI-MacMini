// [Làm đợt sau] cho dịch vụ đã thu mà khách về chưa làm (tài chính chặng 5, Q4).
// Proxy mỏng — quyền và chặn bấm trùng ở máy chủ.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  return proxyJsonToBackend("POST", "/api/v1/tai-chinh/hen-lam-dot-sau", body);
}
