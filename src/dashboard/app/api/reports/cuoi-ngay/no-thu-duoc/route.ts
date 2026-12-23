// Từng lần khách trả nợ trong kỳ của Báo cáo cuối ngày. Proxy mỏng.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/reports/cuoi-ngay/no-thu-duoc?${new URL(request.url).searchParams}`, undefined);
}
