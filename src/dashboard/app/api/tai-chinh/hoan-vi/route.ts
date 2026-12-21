// Quản lý hoàn tiền ví của một lượt (tài chính M14, 3c). Proxy mỏng — lý do, quyền,
// số tiền và chặn ví âm đều ở máy chủ.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  return proxyJsonToBackend("POST", "/api/v1/tai-chinh/hoan-vi", body);
}
