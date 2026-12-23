// Khung "Sổ tiền của khách" ở màn Nợ và ví khách. Proxy mỏng — quyền
// `accounting.debt.manage` và mọi con số do máy chủ tính; mã rác máy chủ trả 404.

import { proxyJsonToBackend } from "../../../../../lib/backend-proxy";

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyJsonToBackend("GET", `/api/v1/tai-chinh/so-khach/${encodeURIComponent(id)}`, undefined);
}
