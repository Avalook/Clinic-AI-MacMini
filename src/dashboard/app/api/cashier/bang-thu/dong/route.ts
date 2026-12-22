// Truy ngược một ô của bảng tiền ở quầy. Proxy mỏng, cùng phạm vi với bảng.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/cashier/bang-thu/dong?${new URL(request.url).searchParams}`, undefined);
}
