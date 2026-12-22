// Truy ngược: khách đang có số dư ở một ô nghĩa vụ. Proxy mỏng.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/bao-cao/nghia-vu?${new URL(request.url).searchParams}`, undefined);
}
