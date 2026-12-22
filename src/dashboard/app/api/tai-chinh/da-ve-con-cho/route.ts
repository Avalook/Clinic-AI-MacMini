// Việc tồn: "Dịch vụ đã về còn chờ" (tài chính chặng 5, Q4). Proxy mỏng — danh sách,
// số tiền, cờ bấm được đều do máy chủ tính; cơ sở rác máy chủ coi như không chọn.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function GET(request: Request) {
  const coSo = new URL(request.url).searchParams.get("co_so") ?? "";
  const q = coSo ? `?co_so=${encodeURIComponent(coSo)}` : "";
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/da-ve-con-cho${q}`, undefined);
}
