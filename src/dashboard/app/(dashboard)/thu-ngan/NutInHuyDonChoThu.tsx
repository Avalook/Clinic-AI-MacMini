"use client";

// "In" + "Huỷ đơn" cạnh "Tạo bill" ở khối thu tiền thuốc (Tuyền 03/12/2026,
// `docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md` việc 3).
//
// - In: mở bản in ĐƠN THUỐC CHƯA THU TIỀN ở tab mới (`/print/don-thuoc-chua-thu`).
// - Huỷ đơn: khách không mua cả đơn → ghi lý do (bắt buộc). DÙNG LẠI đúng đường
//   "Khách không mua đơn này" của nhà thuốc (`/pharmacy/khong-lay-ca-don`), không
//   viết đường thứ hai; máy chủ mở cửa cho quyền thu tiền thuốc.
// - Hoàn tác: lượt huỷ xong rời hàng chờ thu (khối này biến mất), nên dải "Đã huỷ
//   đơn · [Mở lại đơn]" sống ở kho nhỏ trong bộ nhớ trang và vẽ ở `DonVuaHuy` (gắn
//   một lần ở QuayThuNgan) — không tự tắt; nhà thuốc vẫn "Mở lại cả đơn" được.

import { useState, useSyncExternalStore } from "react";
import { Undo2, X } from "lucide-react";

import Button from "@/components/ui/Button";
import NutInPhieu from "@/components/ui/NutInPhieu";
import XacNhanTaiCho from "@/components/ui/XacNhanTaiCho";
import { INPUT } from "../form-ui";
import { dinhDanhThaoTac, khoaThaoTac, xongThaoTac } from "../customers/khoa-mot-lan";

/** Gửi một lệnh nhà thuốc; trả câu lỗi của máy chủ, null = xong. */
async function goi(action: string, body: Record<string, unknown>): Promise<string | null> {
  const thaoTac = dinhDanhThaoTac(action, JSON.stringify(body));
  const res = await fetch(`/api/pharmacy/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": khoaThaoTac(thaoTac) },
    body: JSON.stringify(body),
  }).catch(() => null);
  if (!res) return "Mất kết nối — thử lại giúp em.";
  const d = (await res.json().catch(() => null)) as { message?: string; detail?: string; error?: string } | null;
  if (!res.ok) return d?.message ?? d?.detail ?? d?.error ?? "Không lưu được. Thử lại giúp em.";
  xongThaoTac(thaoTac);
  return null;
}

// Kho nhỏ: lượt vừa huỷ (một lượt — huỷ lượt khác thì thay).
let vuaHuy: string | null = null;
const nghe = new Set<() => void>();
const datVuaHuy = (v: string | null) => {
  vuaHuy = v;
  nghe.forEach((f) => f());
};
const dangKy = (f: () => void) => {
  nghe.add(f);
  return () => {
    nghe.delete(f);
  };
};

export default function NutInHuyDonChoThu({ visitId, onDoi }: { visitId: string; onDoi: (cau?: string) => void }) {
  const [mo, setMo] = useState(false);
  const [lyDo, setLyDo] = useState("");
  const [dang, setDang] = useState(false);
  const [loi, setLoi] = useState<string | null>(null);

  const huy = async () => {
    setDang(true);
    setLoi(null);
    const l = await goi("khong-lay-ca-don", { visit_id: visitId, ly_do: lyDo.trim() });
    setDang(false);
    if (l) return setLoi(l);
    setMo(false);
    setLyDo("");
    datVuaHuy(visitId);
    onDoi("Đã huỷ đơn thuốc chờ thu.");
  };

  return (
    <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
      <NutInPhieu href={`/print/don-thuoc-chua-thu/${visitId}`} size="lg">
        In
      </NutInPhieu>
      {!mo ? (
        <Button size="lg" variant="ghost" onClick={() => setMo(true)}>
          Huỷ đơn
        </Button>
      ) : (
        <XacNhanTaiCho
          cau="Khách không mua cả đơn thuốc này? Đơn rời hàng chờ thu — mở lại được."
          nhanDongY="Huỷ đơn"
          onDongY={() => void huy()}
          onThoi={() => {
            setMo(false);
            setLoi(null);
          }}
          dangGui={dang}
          choDongY={!!lyDo.trim()}
        >
          <label className="block text-meta text-ink-muted">
            Lý do (bắt buộc)
            <input
              value={lyDo}
              onChange={(e) => setLyDo(e.target.value)}
              placeholder="Khách đã có thuốc ở nhà…"
              className={`${INPUT} mt-1`}
            />
          </label>
          {loi ? (
            <p role="alert" className="mt-1 text-meta text-danger">
              {loi}
            </p>
          ) : null}
        </XacNhanTaiCho>
      )}
    </div>
  );
}

/** Dải "Đã huỷ đơn thuốc · [Mở lại đơn]" — gắn một lần ở màn quầy thu. */
export function DonVuaHuy({ onDoi }: { onDoi: (cau?: string) => void }) {
  const visitId = useSyncExternalStore(dangKy, () => vuaHuy, () => null);
  const [dang, setDang] = useState(false);
  const [loi, setLoi] = useState<string | null>(null);
  if (!visitId) return null;
  const moLai = async () => {
    setDang(true);
    setLoi(null);
    const l = await goi("mo-lai-ca-don", { visit_id: visitId });
    setDang(false);
    if (l) return setLoi(l);
    datVuaHuy(null);
    onDoi("Đã mở lại đơn thuốc — lượt về lại hàng chờ thu.");
  };
  return (
    <div
      role="status"
      className="fixed inset-x-4 bottom-4 z-40 mx-auto flex max-w-lg flex-wrap items-center gap-2 rounded-card bg-surface px-4 py-3 shadow-panel ring-1 ring-line sm:inset-x-auto sm:left-1/2 sm:-translate-x-1/2"
    >
      <span className="min-w-0 flex-1 text-body text-ink">Đã huỷ đơn thuốc chờ thu.</span>
      <Button size="sm" variant="secondary" disabled={dang} onClick={() => void moLai()}>
        <Undo2 className="size-4" aria-hidden="true" /> {dang ? "Đang mở lại…" : "Mở lại đơn"}
      </Button>
      <button
        type="button"
        onClick={() => datVuaHuy(null)}
        aria-label="Đóng thông báo"
        className="grid size-7 place-items-center rounded-control text-ink-muted hover:bg-surface-sunken"
      >
        <X className="size-4" aria-hidden="true" />
      </button>
      {loi ? (
        <p role="alert" className="w-full text-meta text-danger">
          {loi}
        </p>
      ) : null}
    </div>
  );
}
