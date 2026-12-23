// [Bỏ hẹn] — lệnh bù của [Làm đợt sau] (tài chính chặng 5, Q4). Proxy mỏng — mã rác
// máy chủ trả 422.

import { proxyJsonToBackend } from "../../../../../../lib/backend-proxy";

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const body = await request.json().catch(() => ({}));
  return proxyJsonToBackend("POST", `/api/v1/tai-chinh/hen-lam-dot-sau/${encodeURIComponent(id)}/bo`, body);
}
