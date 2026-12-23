// Màn "Báo cáo tài chính": ba khối của kỳ. Proxy mỏng — quyền `accounting.finance.full`
// và mọi con số do máy chủ tính.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/bao-cao?${new URL(request.url).searchParams}`, undefined);
}
