// Truy ngược: các khoản tiền vào / ra của một ô tiền. Proxy mỏng.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/bao-cao/tien?${new URL(request.url).searchParams}`, undefined);
}
