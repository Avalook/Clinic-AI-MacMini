// Dịch vụ khách đã chốt (chốt mới trong kỳ, đã chốt chưa làm). Proxy mỏng.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/bao-cao/da-chot?${new URL(request.url).searchParams}`, undefined);
}
