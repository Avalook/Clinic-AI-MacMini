// Truy ngược: các dòng sổ doanh thu của một dịch vụ trong kỳ. Proxy mỏng.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/bao-cao/dich-vu?${new URL(request.url).searchParams}`, undefined);
}
