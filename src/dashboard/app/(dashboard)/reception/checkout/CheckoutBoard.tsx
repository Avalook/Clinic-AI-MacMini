"use client";

// Màn CHECK-OUT của Lễ tân — đối soát trước, đóng sau.
//
// Nút "Đóng lượt" chỉ sáng khi lượt khám sạch vướng mắc. Còn vướng thì nó vẫn
// bấm được, nhưng bắt buộc gõ lý do — Notion §2 gọi đó là "ghi nhận ngoại lệ",
// và điều quan trọng là lý do ĐI KÈM ảnh chụp những gì còn dở tại thời điểm
// đóng, để sau này đọc lại được người đóng đã nhìn thấy gì mà vẫn quyết định.
//
// Không có nút thu tiền ở đây. Notion: *"Lễ tân chỉ được xem trạng thái thanh
// toán"* — màn này nói còn thiếu khoản nào, việc thu là của Thu ngân.
//
// CÒN NỢ (01/10/2026): còn khoản đã làm / đã mua chưa thu thì máy chủ CHẶN cả
// hai nút đóng (lý do không vượt được). Khối `KhoanNoKhiVe` dẫn sang quầy thu
// (chọn sẵn lượt) hoặc "Ghi nợ" kèm lý do — ghi xong là đóng được.

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useNgheBang } from "../../dung-nghe-bang";
import ChiTietLuot from "./ChiTietLuot";
import LuotTonDong from "./LuotTonDong";
import KhoanNoKhiVe, { coNo, type NoKhiVe } from "../../_lam-viec/KhoanNoKhiVe";
import { nhipKhiHien } from "@/lib/nhip-khi-hien";
import TenKhachSdt from "@/components/ui/TenKhachSdt";

export interface Blocker {
  type: string;
  message: string;
  /** Vướng cứng (còn nợ) — lý do không vượt được. */
  chan?: boolean;
}

export interface CheckoutRow {
  visit_id: string;
  patient_name: string | null;
  patient_code: string | null;
  phone_primary?: string | null;
  room_name: string | null;
  already_closed: boolean;
  checked_in_at: string | null;
  blockers: Blocker[];
  can_close: boolean;
  no_khi_ve?: NoKhiVe | null;
}

/** Bảng quyết định danh sách check-out — đều có trigger `trg_notify_*`. */
const BANG_CHECKOUT = [
  "visit",
  "work_item",
  "payment_cycle",
  "service_order",
  "consultation",
  // Ghi nợ / huỷ ghi nợ / thu nợ (01/10/2026) — thu nợ báo qua `payment_cycle`.
  "cong_no",
] as const;

export default function CheckoutBoard({
  initial,
  ok,
  luotMoSan,
}: {
  initial: CheckoutRow[];
  ok: boolean;
  /** `?luot=` từ nút "Xử lý" của việc tồn: chọn sẵn / tô sáng đúng lượt ấy. */
  luotMoSan?: string;
}) {
  const router = useRouter();
  const [rows, setRows] = useState(initial);
  const [live, setLive] = useState(ok);
  const [dangChon, setDangChon] = useState<string | null>(
    () => (luotMoSan && initial.some((r) => r.visit_id === luotMoSan) ? luotMoSan : null),
  );
  const [tab, setTab] = useState<"tat_ca" | "san_sang" | "bi_chan">("tat_ca");
  const [timKiem, setTimKiem] = useState("");
  // Lý do đi theo ĐÚNG lượt đã gõ — không bao giờ sang lượt khác.
  const [lyDo, setLyDo] = useState<{ luot: string; chu: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const r = await fetch("/api/reception/checkout");
      const d = (await r.json()) as { ok?: boolean; items?: CheckoutRow[] };
      if (d.ok === false) {
        setLive(false);
        return;
      }
      setRows(d.items ?? []);
      setLive(true);
    } catch {
      setLive(false);
    }
  }, []);

  // ĐỔI Ở ĐÂU THÌ HIỆN NGAY Ở ĐÂY — nghe tin thay đổi, không đếm giây.
  // NGUỒN TIN: dòng SSE chung (LISTEN/NOTIFY → RealtimeRefresher →
  // SU_KIEN_BANG), không mở kết nối riêng.
  //
  // Bảng: `visit` (đóng lượt), `work_item` (bước còn dở), `payment` (đã thu
  // chưa), cộng `service_order` và `consultation` — vướng mắc của luồng khám
  // mới (checkout_service.py đọc cả hai).
  //
  // KHÔNG dựa vào router.refresh() của RealtimeRefresher: nó vẽ lại server
  // component — mà `rows` ở đây là state của client, khởi tạo MỘT LẦN từ prop
  // `initial`. Server có dữ liệu mới cũng không chảy vào được.
  useNgheBang(BANG_CHECKOUT, () => void reload());

  useEffect(() => {
    // Lưới an toàn cho lúc dòng SSE rớt — không phải đường đồng bộ chính, nên
    // thưa. 60 giây, cùng nhịp với RealtimeRefresher.
    // Tab ẩn thì huỷ hẳn nhịp; hiện lại thì tin `null` của RealtimeRefresher (qua
    // `useNgheBang`) đã hỏi lại một lần — nhịp không hỏi thêm (30/09/2026).
    return nhipKhiHien(() => void reload(), 60_000, { hoiKhiHien: false });
  }, [reload]);

  function flash(m: string) {
    setToast(m);
    setTimeout(() => setToast(null), 3500);
  }

  async function close(row: CheckoutRow, khamDo = false) {
    // Còn việc dở vẫn cho về (24/09/2026): lý do TUỲ CHỌN — không gõ thì máy
    // chủ tự ghi kèm danh sách việc còn dở. "Khách về giữa chừng" vẫn bắt lý do.
    const needReason = khamDo;
    if (needReason && !reason.trim()) return;
    setBusy(true);
    const res = await fetch("/api/reception/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        visit_id: row.visit_id,
        override_reason: khamDo ? null : reason.trim() || null,
        incomplete: khamDo,
        incomplete_reason: khamDo ? reason.trim() : null,
      }),
    });
    const out = (await res.json().catch(() => ({}))) as {
      ok?: boolean;
      error?: string;
      already_closed?: boolean;
    };
    setBusy(false);
    if (!res.ok || !out.ok) {
      flash(`✗ ${out.error ?? `Lỗi máy chủ (${res.status})`}`);
      return;
    }
    flash(
      out.already_closed
        ? "Lượt khám này đã được đóng trước đó."
        : khamDo
          ? "✓ Đã đóng — đánh dấu khám dở, CSKH sẽ gọi lại"
          : needReason
            ? "✓ Đã đóng lượt (ngoại lệ, đã ghi lý do)"
            : "✓ Đã đóng lượt khám",
    );
    setLyDo((cu) => (cu?.luot === row.visit_id ? null : cu));
    await reload();
    router.refresh();
  }

  const pending = rows.filter((r) => !r.already_closed);
  const done = rows.filter((r) => r.already_closed);

  const needle = timKiem.trim().toLocaleLowerCase("vi-VN");
  const hienThi = pending
    .filter((r) => {
      if (tab === "san_sang" && !r.can_close) return false;
      if (tab === "bi_chan" && r.can_close) return false;
      if (!needle) return true;
      return [r.patient_name, r.patient_code, r.phone_primary]
        .filter(Boolean)
        .join(" ")
        .toLocaleLowerCase("vi-VN")
        .includes(needle);
    })
    .sort((a, b) => (a.checked_in_at ?? "").localeCompare(b.checked_in_at ?? ""));

  // GHIM KHÁCH ĐANG HIỆN (cùng luật Bàn khám, phòng dịch vụ): lượt ấy rời danh
  // sách đang hiện (máy khác đóng, mình vừa đóng, gõ tìm người khác) thì khung
  // trống, KHÔNG nhảy sang người khác — nút đóng chỉ ăn vào dòng đang tô đậm.
  const chon = dangChon
    ? (hienThi.find((r) => r.visit_id === dangChon) ?? null)
    : (hienThi[0] ?? null);
  if (chon && chon.visit_id !== dangChon) setDangChon(chon.visit_id);
  const reason = lyDo && lyDo.luot === chon?.visit_id ? lyDo.chu : "";

  const TABS = [
    { key: "tat_ca" as const, nhan: `Tất cả (${pending.length})` },
    {
      key: "san_sang" as const,
      nhan: `Đủ điều kiện (${pending.filter((r) => r.can_close).length})`,
    },
    // "Còn việc", không phải "Bị chặn" (Claude chốt 24/09, câu hỏi để ngỏ từ
    // 23/09): lượt còn việc vẫn đóng được — ghi lý do là xong (không khoá).
    {
      key: "bi_chan" as const,
      nhan: `Còn việc (${pending.filter((r) => !r.can_close).length})`,
    },
  ];

  return (
    <div className="space-y-3">
      {!live && (
        <div
          role="alert"
          className="rounded-card border border-danger bg-danger-bg px-4 py-3 text-sm text-danger"
        >
          Không đọc được danh sách check-out. Danh sách bên dưới có thể đã cũ —
          tải lại trang.
        </div>
      )}

      {toast && (
        <div className="rounded-card border border-line bg-surface px-4 py-2.5 text-sm text-ink shadow-card">
          {toast}
        </div>
      )}

      {/* Lượt còn mở từ HÔM TRƯỚC (đợt 3, 27/09/2026) — danh sách dưới chỉ là
          lượt hôm nay; không có khối này thì lượt treo không hiện ở đâu. */}
      <LuotTonDong
        onDaDong={() => void reload()}
        luotNoiBat={
          luotMoSan && !initial.some((r) => r.visit_id === luotMoSan) ? luotMoSan : undefined
        }
      />

      {pending.length === 0 ? (
        <div className="rounded-card border border-line bg-surface px-4 py-10 text-center">
          <p className="font-medium text-ink">Không còn lượt nào cần đóng</p>
          <p className="mt-1 text-sm text-ink-muted">
            {done.length > 0
              ? `Đã đóng ${done.length} lượt hôm nay.`
              : "Hôm nay chưa có lượt khám nào."}
          </p>
        </div>
      ) : (
        <div className="grid min-w-0 items-start gap-3 xl:grid-cols-[minmax(260px,0.85fr)_minmax(0,2.5fr)]">
          {/* ── Cột trái: danh sách ────────────────────────────────────── */}
          <section
            aria-label="Danh sách lượt khám"
            className="min-w-0 overflow-hidden rounded-card border border-line bg-surface shadow-card"
          >
            <div className="border-b border-line p-3">
              <h2 className="text-sm font-semibold text-ink">
                Danh sách lượt khám
              </h2>
              <div className="mt-3 flex border-b border-line text-xs">
                {TABS.map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setTab(t.key)}
                    aria-pressed={tab === t.key}
                    className={`shrink-0 border-b-2 px-2.5 py-2 font-medium transition-colors ${
                      tab === t.key
                        ? "border-brand-600 text-brand-700"
                        : "border-transparent text-ink-muted hover:text-ink"
                    }`}
                  >
                    {t.nhan}
                  </button>
                ))}
              </div>
              <input
                type="search"
                value={timKiem}
                onChange={(e) => setTimKiem(e.target.value)}
                placeholder="Tìm tên hoặc mã BN"
                className="mt-3 h-9 w-full rounded-control border border-line bg-surface px-3 text-xs text-ink outline-none focus:border-brand-500"
              />
            </div>

            <ul className="max-h-[70vh] divide-y divide-line overflow-y-auto">
              {hienThi.length === 0 ? (
                <li className="px-4 py-8 text-center text-sm text-ink-muted">
                  Không có lượt nào trong nhóm này.
                </li>
              ) : (
                hienThi.map((r) => {
                  const active = chon?.visit_id === r.visit_id;
                  return (
                    <li key={r.visit_id}>
                      <button
                        type="button"
                        onClick={() => setDangChon(r.visit_id)}
                        aria-pressed={active}
                        className={`w-full px-3 py-3 text-left transition-colors ${
                          active
                            ? "border-l-3 border-brand-600 bg-surface-selected pl-[9px]"
                            : "hover:bg-surface-sunken"
                        }`}
                      >
                        <span className="flex items-start justify-between gap-2">
                          <span className="min-w-0">
                            <TenKhachSdt
                              ten={r.patient_name ?? "Chưa rõ tên"}
                              sdt={r.phone_primary}
                              ma={r.patient_code ?? "—"}
                              tenClassName="text-sm font-semibold text-ink"
                            />
                          </span>
                          <span className="shrink-0 text-label tabular-nums text-ink-muted">
                            {r.checked_in_at
                              ? new Date(r.checked_in_at).toLocaleTimeString(
                                  "vi-VN",
                                  { hour: "2-digit", minute: "2-digit" },
                                )
                              : "—"}
                          </span>
                        </span>
                        <span
                          className={`mt-1.5 inline-flex rounded-chip px-2 py-0.5 text-label font-semibold ${
                            r.can_close
                              ? "bg-success-bg text-success"
                              : "bg-warning-bg text-warning"
                          }`}
                        >
                          {r.can_close
                            ? "Đủ điều kiện đóng"
                            : `Còn ${r.blockers.length} việc`}
                        </span>
                      </button>
                    </li>
                  );
                })
              )}
            </ul>
          </section>

          {/* ── Cột giữa + phải ─────────────────────────────────────────── */}
          {chon ? (
            <div className="min-w-0 space-y-3">
              <ChiTietLuot key={chon.visit_id} visitId={chon.visit_id} />

              <div className="rounded-card border border-line bg-surface p-4 shadow-card">
                {coNo(chon.no_khi_ve) ? (
                  <div className="mb-3">
                    <KhoanNoKhiVe
                      key={chon.visit_id}
                      visitId={chon.visit_id}
                      no={chon.no_khi_ve}
                      onDoi={() => void reload()}
                    />
                  </div>
                ) : null}
                {chon.blockers.some((b) => !b.chan) && (
                  <label className="block text-xs text-ink-muted">
                    Lý do đóng khi còn việc chưa xong (không bắt buộc — để trống máy tự ghi)
                    <textarea
                      rows={2}
                      value={reason}
                      onChange={(e) => setLyDo({ luot: chon.visit_id, chu: e.target.value })}
                      placeholder="Vd: khách xin về, đã hẹn quay lại lấy kết quả"
                      className="mt-1 w-full resize-none rounded-control border border-line bg-surface px-3 py-2 text-sm text-ink outline-none focus:border-brand-500"
                    />
                  </label>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy || !!chon.no_khi_ve?.chan}
                    onClick={() => void close(chon)}
                    className="inline-flex min-h-10 items-center justify-center gap-2 rounded-control bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:cursor-not-allowed disabled:bg-surface-sunken disabled:text-ink-faint"
                  >
                    {busy ? "Đang lưu…" : "Xác nhận đóng lượt khám"}
                  </button>
                  <button
                    type="button"
                    disabled={busy || !reason.trim() || !!chon.no_khi_ve?.chan}
                    onClick={() => void close(chon, true)}
                    title="Khách về giữa chừng — vẫn đóng, nhưng đánh dấu là khám dở để CSKH gọi lại"
                    className="inline-flex min-h-10 items-center justify-center gap-2 rounded-control border border-warning px-4 py-2 text-sm font-semibold text-warning hover:bg-warning-bg disabled:cursor-not-allowed disabled:border-line disabled:text-ink-faint"
                  >
                    Đóng — khách về giữa chừng
                  </button>
                </div>
                {chon.no_khi_ve?.chan ? (
                  <p className="mt-2 text-xs text-danger">
                    Khách còn nợ — thu ngay hoặc ghi nợ (kèm lý do) thì hai nút
                    đóng lượt mới mở.
                  </p>
                ) : null}
                {chon.blockers.length === 0 && (
                  <p className="mt-2 text-xs text-ink-muted">
                    Nút &ldquo;khách về giữa chừng&rdquo; cần một lý do — đó là
                    thứ CSKH đọc để biết phải gọi lại nói gì.
                  </p>
                )}
              </div>
            </div>
          ) : dangChon ? (
            <p role="status" className="text-sm text-ink-muted">
              Khách vừa xem không có trong danh sách đang hiện — chọn khách ở danh sách.
            </p>
          ) : null}
        </div>
      )}
    </div>
  );
}
