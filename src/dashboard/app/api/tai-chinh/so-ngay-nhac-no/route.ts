// Đặt số ngày nhắc nợ (tài chính M14). Proxy mỏng — máy chủ đọc số, chặn rác.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function PUT(request: Request) {
  const body = await request.json().catch(() => ({}));
  return proxyJsonToBackend("PUT", "/api/v1/tai-chinh/so-ngay-nhac-no", body);
}
