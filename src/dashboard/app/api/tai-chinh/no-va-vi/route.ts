// Màn "Nợ và ví khách" (tài chính M14): nợ theo tuổi + các lần xoá nợ + số ngày nhắc.
// Proxy mỏng — quyền `accounting.debt.manage` và mọi con số do máy chủ tính.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function GET() {
  return proxyJsonToBackend("GET", "/api/v1/tai-chinh/no-va-vi", undefined);
}
