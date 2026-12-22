// Quầy thu: dòng dịch vụ ĐÃ THU của một lượt, cho nút "Khách không làm dịch vụ này"
// (tài chính chặng 5, Q1). Proxy mỏng — quyền, số tiền, bấm được hay không đều do
// máy chủ tính; lượt rác thì máy chủ trả danh sách rỗng.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function GET(request: Request) {
  const luot = new URL(request.url).searchParams.get("visit_id") ?? "";
  return proxyJsonToBackend(
    "GET",
    `/api/v1/tai-chinh/luot/${encodeURIComponent(luot)}/dong-da-thu`,
    undefined,
  );
}
