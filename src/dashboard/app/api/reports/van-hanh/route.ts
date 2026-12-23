// Báo cáo vận hành một ngày. Proxy mỏng — cửa report.view ở máy chủ.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/reports/van-hanh?${new URL(request.url).searchParams}`, undefined);
}
