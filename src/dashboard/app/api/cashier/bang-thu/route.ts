// Tiền ở quầy theo thu ngân, tiền mặt, từng tài khoản. Proxy mỏng: ai xem được của ai
// do FastAPI quyết.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function GET(request: Request) {
  return proxyJsonToBackend("GET", `/api/v1/cashier/bang-thu?${new URL(request.url).searchParams}`, undefined);
}
