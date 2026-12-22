// Khách đứng sau một con số của Báo cáo vận hành. Proxy mỏng, quyền như báo cáo.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/reports/van-hanh/khach?${new URL(request.url).searchParams}`, undefined);
}
