// /api/bao-loi/tep?phieu_id=… — MỘT ảnh/video cho phiếu báo lỗi (03/12/2026).
//
// Đi thẳng, KHÔNG qua proxy.ts (matcher loại trừ `api/bao-loi/tep$`): proxy chép
// thân vào RAM và cắt ở 10MB — video quay màn hình 30–100MB sẽ hỏng với câu
// "không kết nối được máy chủ". Chuyển tiếp nguyên văn multipart bằng node:http
// không thời hạn (`chuyenTiepTaiLen`); kiểu tệp, trần 100MB, quyền với phiếu do
// FastAPI kiểm (`bao_loi_service`).
import { NextResponse } from "next/server";

import { chuyenTiepTaiLen } from "@/lib/chuyen-tiep-tai-len";
import { getCallerAuthHeaders } from "../../../../lib/backend-proxy";

const API_BASE = process.env.CLINIC_API_URL;

export async function POST(request: Request) {
  if (!API_BASE) {
    return NextResponse.json({ error: "CLINIC_API_URL chưa được cấu hình." }, { status: 503 });
  }
  const headers = await getCallerAuthHeaders();
  if (!headers) return NextResponse.json({ error: "Chưa đăng nhập" }, { status: 401 });
  const phieuId = new URL(request.url).searchParams.get("phieu_id") ?? "";
  if (!/^[0-9a-f-]{36}$/i.test(phieuId)) {
    return NextResponse.json({ error: "Thiếu mã phiếu báo lỗi." }, { status: 400 });
  }
  // Thiếu Content-Type (boundary) thì FastAPI không đọc được thân.
  const ctIn = request.headers.get("content-type");
  if (ctIn) headers["Content-Type"] = ctIn;
  const clIn = request.headers.get("content-length");
  if (clIn) headers["Content-Length"] = clIn;
  let res: { status: number; text: string };
  try {
    res = await chuyenTiepTaiLen(
      `${API_BASE}/api/v1/bao-loi/${encodeURIComponent(phieuId)}/tep`,
      request,
      headers,
    );
  } catch {
    return NextResponse.json(
      { error: "Mất kết nối giữa chừng — tệp CHƯA được lưu." },
      { status: 502 },
    );
  }
  let payload: unknown = {};
  try {
    payload = res.text ? JSON.parse(res.text) : {};
  } catch {
    payload = { error: res.text || "Lỗi máy chủ" };
  }
  return NextResponse.json(payload, { status: res.status });
}
