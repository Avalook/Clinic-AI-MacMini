// Truy ngược một con số tiền của Báo cáo cuối ngày. Proxy mỏng, quyền như báo cáo.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/reports/cuoi-ngay/dong?${new URL(request.url).searchParams}`, undefined);
}
