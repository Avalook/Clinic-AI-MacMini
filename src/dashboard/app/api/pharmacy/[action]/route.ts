// Proxy các thao tác nhà thuốc xuống FastAPI.
//
// Trước đây bốn màn /pharmacy đọc thẳng Supabase và KHÔNG có đường ghi nào —
// RLS chỉ cấp SELECT, nên kể cả gắn nút thì trình duyệt cũng không ghi được.
// Mọi thao tác kho đi qua đây.
//
// Danh sách trắng ở dưới quyết định đường nào hợp lệ. Một `[action]` trần sẽ
// mở luôn cả những đường thêm sau này mà chưa ai cân nhắc có nên cho trình
// duyệt gọi không.

import { NextResponse } from "next/server";
import { getSupabaseServer } from "../../../../lib/supabase-server";
import { getCallerAuthHeaders, proxyJsonToBackend } from "../../../../lib/backend-proxy";

/** Thao tác cho phép → đường backend. */
const ACTIONS: Record<string, string> = {
  "sua-lo": "/api/v1/pharmacy/sua-lo",
  "huy-lo-het-han": "/api/v1/pharmacy/huy-lo-het-han",
  "hoan-huy-lo": "/api/v1/pharmacy/hoan-huy-lo",
  "so-ngay-canh-bao": "/api/v1/pharmacy/so-ngay-canh-bao",
  receive: "/api/v1/pharmacy/receive",
  dispense: "/api/v1/pharmacy/dispense",
  refuse: "/api/v1/pharmacy/refuse",
  // 16/11: khách không mua cả đơn · mở lại dòng / cả đơn đã ghi "khách không lấy".
  "khong-lay-ca-don": "/api/v1/pharmacy/khong-lay-ca-don",
  "mo-lai-dong": "/api/v1/pharmacy/mo-lai-dong",
  "mo-lai-ca-don": "/api/v1/pharmacy/mo-lai-ca-don",
  "close-line": "/api/v1/pharmacy/close-line",
  adjust: "/api/v1/pharmacy/adjust",
  discard: "/api/v1/pharmacy/discard",
  // Contract tiền–thuốc CP4: xác định thuốc kho, số mua, chọn / bỏ / đổi lô.
  "xac-dinh-thuoc": "/api/v1/pharmacy/xac-dinh-thuoc",
  "so-luong-mua": "/api/v1/pharmacy/so-luong-mua",
  "phan-lo": "/api/v1/pharmacy/phan-lo",
  "bo-phan-lo": "/api/v1/pharmacy/bo-phan-lo",
  "doi-lo": "/api/v1/pharmacy/doi-lo",
  // CP5: huỷ phần đã bán chưa giao (cần căn cứ).
  "huy-phan-chua-giao": "/api/v1/pharmacy/huy-phan-chua-giao",
  // 25/09: Kho thuốc — thêm / sửa thuốc trong danh mục (tên, giá, hướng dẫn).
  "luu-thuoc": "/api/v1/pharmacy/danh-muc",
  // 26/11 (PR C): đổi TÊN đơn vị gốc ("hộp 60 viên" → "viên" + hộp = 60) · hoàn tác.
  "doi-ten-goc": "/api/v1/pharmacy/doi-ten-goc",
  "hoan-tac-doi-ten-goc": "/api/v1/pharmacy/hoan-tac-doi-ten-goc",
  // 28/09: giao không lô → gán lô sau ở Kho thuốc (từ 27/10 chỉ còn khi kho chưa đủ lô để máy tự trừ).
  "gan-lo": "/api/v1/pharmacy/gan-lo",
  // 29/09: phiếu nhập nhiều dòng · phiếu kiểm kho (bắt buộc Idempotency-Key).
  "phieu-nhap": "/api/v1/pharmacy/phieu-nhap",
  "kiem-kho": "/api/v1/pharmacy/kiem-kho",
  // 30/09 (V8): khách chỉ đến mua thuốc — mở / lấy lại lượt Bán lẻ.
  "ban-le": "/api/v1/pharmacy/ban-le",
  // 14/10 (G3b): gắn / gỡ mã vạch của thuốc (người có quyền kho).
  "gan-ma-vach": "/api/v1/pharmacy/gan-ma-vach",
  "go-ma-vach": "/api/v1/pharmacy/go-ma-vach",
  // 14/10 (G7): tách KHO / QUẦY — phiếu chuyển (bắt buộc Idempotency-Key), hoàn tác,
  // bật / tắt tách theo cơ sở (máy chủ kiểm `config.clinic.manage`).
  "chuyen-kho": "/api/v1/pharmacy/chuyen-kho",
  "hoan-tac-chuyen-kho": "/api/v1/pharmacy/hoan-tac-chuyen-kho",
  // 31/10: hoàn tác giao (thuốc về quầy, tiền giữ) · hoàn tác phiếu kiểm kho · quản lý sửa số.
  "hoan-tac-giao": "/api/v1/pharmacy/hoan-tac-giao",
  "hoan-tac-giao-vat-tu": "/api/v1/pharmacy/hoan-tac-giao-vat-tu",
  "huy-cho-gan-lo": "/api/v1/pharmacy/huy-cho-gan-lo",
  "hoan-tac-kiem-kho": "/api/v1/pharmacy/hoan-tac-kiem-kho",
  "sua-so-kiem-ke": "/api/v1/pharmacy/sua-so-kiem-ke",
  "tach-kho-quay": "/api/v1/pharmacy/tach-kho-quay",
  // 09/10: bán theo đơn khám cũ — nối / gỡ nối đơn gốc của lượt Bán lẻ.
  "ban-le-theo-don": "/api/v1/pharmacy/ban-le/theo-don",
  "ban-le-go-don": "/api/v1/pharmacy/ban-le/go-don",
  // Từ khung chọn khách: mở lượt + nối đơn + thêm dòng trong một giao dịch.
  "ban-le-mo-theo-don": "/api/v1/pharmacy/ban-le/mo-theo-don",
  // Khách trả thuốc ở QUẦY (tab Khách trả thuốc): xem trước tiền · ghi phiếu HT- · hoàn tác.
  "khach-tra-xem-truoc": "/api/v1/pharmacy/khach-tra-thuoc/xem-truoc",
  "khach-tra-ghi": "/api/v1/pharmacy/khach-tra-thuoc/ghi",
  "khach-tra-hoan-tac": "/api/v1/pharmacy/khach-tra-thuoc/hoan-tac",
};

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Bộ lọc Theo dõi thuốc: chuyển nguyên văn, máy chủ đọc lại (rác → rỗng, không ném). */
const locTheoDoi = (q: URLSearchParams, them: string[] = []) =>
  new URLSearchParams(
    ["thuoc", "tu", "den", "hanh_dong", "noi", "lo", "nguoi", ...them].map((k) => [k, q.get(k) ?? ""]),
  );

/** Đường ĐỌC cho phép (29/09/2026 — kho kiểu KiotViet) → đường backend. Tham
 *  số chỉ chuyển nguyên văn; máy chủ đọc lại (ngày rác → hôm nay). */
const DOC: Record<string, (q: URLSearchParams) => string | null> = {
  "so-ngay-canh-bao": () => "/api/v1/pharmacy/so-ngay-canh-bao",
  // 31/10: Theo dõi thuốc — gợi ý thuốc / số lô, rồi "đang ở đâu" + dòng thời gian.
  "tim-theo-doi": (q) =>
    `/api/v1/pharmacy/theo-doi-thuoc/tim?${new URLSearchParams({ q: q.get("q") ?? "" })}`,
  "theo-doi-thuoc": (q) => `/api/v1/pharmacy/theo-doi-thuoc?${locTheoDoi(q, ["trang"])}`,
  "xuat-nhap-ton": (q) =>
    `/api/v1/pharmacy/xuat-nhap-ton?${new URLSearchParams({
      tu: q.get("tu") ?? "",
      den: q.get("den") ?? "",
    })}`,
  "bao-cao-tong-hop": (q) =>
    `/api/v1/pharmacy/bao-cao-tong-hop?${new URLSearchParams({
      tu: q.get("tu") ?? "",
      den: q.get("den") ?? "",
    })}`,
  "lech-kiem-ke": (q) =>
    `/api/v1/pharmacy/lech-kiem-ke?${new URLSearchParams({
      tu: q.get("tu") ?? "",
      den: q.get("den") ?? "",
    })}`,
  "phieu-kho": (q) =>
    `/api/v1/pharmacy/phieu-kho?${new URLSearchParams({ loai: q.get("loai") ?? "NHAP" })}`,
  // 30/09 (V8): tìm khách để mở lượt mua thuốc · hoá đơn thuốc của lượt Bán lẻ.
  "tim-khach": (q) =>
    `/api/v1/pharmacy/ban-le/tim-khach?${new URLSearchParams({ q: q.get("q") ?? "" })}`,
  "ban-le": (q) => {
    const id = q.get("id") ?? "";
    return UUID_RE.test(id) ? `/api/v1/pharmacy/ban-le/${id}` : null;
  },
  // 14/10 (G3b): quét mã → thuốc / lô · dữ liệu in tem lô.
  "tra-ma": (q) => `/api/v1/pharmacy/tra-ma?${new URLSearchParams({ ma: q.get("ma") ?? "" })}`,
  // 17/10: nhập khác đơn vị bán → xem trước quy đổi (chỉ đọc, không nhớ hệ số).
  "quy-doi": (q) => {
    const id = q.get("drug_catalog_id") ?? "";
    return UUID_RE.test(id)
      ? `/api/v1/pharmacy/quy-doi?${new URLSearchParams({
          drug_catalog_id: id,
          unit: q.get("unit") ?? "",
          he_so: q.get("he_so") ?? "",
          so_luong: q.get("so_luong") ?? "",
        })}`
      : null;
  },
  "tem-lo": (q) =>
    `/api/v1/pharmacy/tem-lo?${new URLSearchParams({
      ids: q.get("ids") ?? "",
      phieu: q.get("phieu") ?? "",
    })}`,
  "khach-tra-tim": (q) =>
    `/api/v1/pharmacy/khach-tra-thuoc/tim-khach?${new URLSearchParams({ q: q.get("q") ?? "" })}`,
  "khach-tra-don": (q) => {
    const id = q.get("clinic_patient_id") ?? "";
    return UUID_RE.test(id)
      ? `/api/v1/pharmacy/khach-tra-thuoc/don?${new URLSearchParams({ clinic_patient_id: id })}`
      : null;
  },
  "khach-tra-phieu": () => "/api/v1/pharmacy/khach-tra-thuoc/phieu",
  "khach-tra-phieu-cua-khach": (q) => {
    const id = q.get("clinic_patient_id") ?? "";
    return UUID_RE.test(id) ? `/api/v1/pharmacy/khach-tra-thuoc/phieu-cua-khach?clinic_patient_id=${id}` : null;
  },
  "khach-tra-phieu-in": (q) => {
    const phieu = q.get("phieu_id") ?? "";
    const luot = q.get("visit_id") ?? "";
    if (UUID_RE.test(phieu)) return `/api/v1/pharmacy/khach-tra-thuoc/phieu-in?phieu_id=${phieu}`;
    if (UUID_RE.test(luot)) return `/api/v1/pharmacy/khach-tra-thuoc/phieu-in?visit_id=${luot}`;
    return null;
  },
  // 09/10: chọn khách cũ → lịch sử đơn thuốc theo trang (chưa mở lượt).
  "lich-su-don": (q) => {
    const id = q.get("clinic_patient_id") ?? "";
    return UUID_RE.test(id)
      ? `/api/v1/pharmacy/ban-le/lich-su-don?${new URLSearchParams({
          clinic_patient_id: id,
          trang: q.get("trang") ?? "0",
        })}`
      : null;
  },
};

export async function GET(
  request: Request,
  { params }: { params: Promise<{ action: string }> },
) {
  const caller = await getSupabaseServer();
  const {
    data: { user },
  } = await caller.auth.getUser();
  if (!user) return NextResponse.json({ error: "Unauthorised" }, { status: 401 });
  const { action } = await params;
  if (action === "xuat-nhap-ton-xlsx" || action === "lech-kiem-ke-xlsx" || action === "theo-doi-thuoc-xlsx") {
    const query = new URL(request.url).searchParams;
    const khoang = new URLSearchParams({ tu: query.get("tu") ?? "", den: query.get("den") ?? "" });
    const tep =
      action === "theo-doi-thuoc-xlsx"
        ? `/api/v1/pharmacy/theo-doi-thuoc.xlsx?${locTheoDoi(query)}`
        : action === "lech-kiem-ke-xlsx"
          ? `/api/v1/pharmacy/lech-kiem-ke.xlsx?${khoang}`
          : `/api/v1/pharmacy/xuat-nhap-ton.xlsx?${khoang}`;
    const headers = await getCallerAuthHeaders();
    const base = process.env.CLINIC_API_URL;
    if (!headers || !base) return NextResponse.json({ error: "Chưa đăng nhập hoặc thiếu CLINIC_API_URL" }, { status: 401 });
    const res = await fetch(`${base}${tep}`, { headers, cache: "no-store" });
    return new NextResponse(res.body, { status: res.status, headers: {
      "Content-Type": res.headers.get("Content-Type") ?? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "Content-Disposition": res.headers.get("Content-Disposition") ?? `attachment; filename="${action.replace("-xlsx", "")}.xlsx"`,
      "Cache-Control": "private, no-store",
    } });
  }
  const path = DOC[action]?.(new URL(request.url).searchParams) ?? null;
  if (!path) {
    return NextResponse.json({ error: `Không đọc được: ${action}` }, { status: 400 });
  }
  return proxyJsonToBackend("GET", path, undefined);
}

export async function POST(
  request: Request,
  { params }: { params: Promise<{ action: string }> },
) {
  const caller = await getSupabaseServer();
  const {
    data: { user },
  } = await caller.auth.getUser();
  if (!user) return NextResponse.json({ error: "Unauthorised" }, { status: 401 });

  // Không gác vai ở proxy (24/09/2026): backend hỏi QUYỀN "Nhà thuốc"
  // (`pharmacy.dispense`) — người được cấp khối trên màn Phân quyền làm được
  // ngay, không ăn 403 ở cửa ngoài.

  const { action } = await params;
  const path = ACTIONS[action];
  if (!path) {
    return NextResponse.json(
      { error: `Thao tác không hợp lệ: ${action}` },
      { status: 400 },
    );
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON" }, { status: 400 });
  }

  // Chuyển tiếp khoá chống-gửi-trùng (review CP5 P1-A). Trước bản này proxy
  // KHÔNG chuyển header, nên chốt chống trùng của /pharmacy/dispense (16/09)
  // chưa từng chạy khi bấm từ giao diện.
  const khoa = request.headers.get("Idempotency-Key") ?? undefined;
  return proxyJsonToBackend("POST", path, body, khoa);
}
