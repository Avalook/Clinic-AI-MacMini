// Ghi / bỏ tiền lẻ đầu ca của chính người bấm. Proxy mỏng: ca và quầy do FastAPI quyết.

import { proxyJsonToBackend } from "../../../../lib/backend-proxy";

export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  return proxyJsonToBackend("POST", "/api/v1/cashier/tien-le", body);
}
