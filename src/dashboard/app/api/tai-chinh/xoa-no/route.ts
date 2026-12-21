// Quản lý xoá nợ của một lượt (tài chính M14). Proxy mỏng — lý do, quyền, số nợ
// và chặn bấm trùng đều ở máy chủ.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  return proxyJsonToBackend("POST", "/api/v1/tai-chinh/xoa-no", body);
}
