// Khôi phục nợ đã xoá (lệnh bù của xoá nợ, tài chính M14). Proxy mỏng — mã rác
// máy chủ trả 422.

import { proxyJsonToBackend } from "../../../../../../lib/backend-proxy";

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const body = await request.json().catch(() => ({}));
  return proxyJsonToBackend("POST", `/api/v1/tai-chinh/xoa-no/${encodeURIComponent(id)}/khoi-phuc`, body);
}
