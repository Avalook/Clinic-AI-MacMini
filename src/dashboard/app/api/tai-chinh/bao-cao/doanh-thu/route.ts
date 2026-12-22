// Truy ngược: các dòng cộng ra một ô giá gốc / giảm giá / trả lại / thuần. Proxy mỏng.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/bao-cao/doanh-thu?${new URL(request.url).searchParams}`, undefined);
}
