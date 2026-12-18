"use client";

/**
 * Popover NỔI neo vào một phần tử (29/09/2026 — Đổi lịch tại chỗ, Tuyền chốt).
 *
 * · ≥768px: hộp nổi rộng ~600px, bo `r-modal`, bóng `panel`, mũi tên chỉ về
 *   phần tử neo; mở ngay DƯỚI neo, căn mép phải (neo ở mép trái thì căn mép
 *   trái); thiếu chỗ thì lật lên trên, vẫn thiếu thì đặt bên phải neo.
 * · <768px: thành BOTTOM SHEET dính đáy màn hình, có nền mờ.
 * · Đóng: bấm ra ngoài, Esc, hoặc nút ×.
 * · Thân cuộn trong hộp (cao tối đa ~52vh); `chan` dính đáy hộp.
 *
 * Vẽ qua portal ra `document.body`: bảng chứa neo thường có `overflow-auto`,
 * vẽ bên trong thì bị cắt. Toạ độ ghi vào biến CSS (`--neo-y`, `--neo-x`) bằng
 * ref — lớp Tailwind đọc biến, không có `style={{}}` trong JSX.
 */

import { X } from "lucide-react";
import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

const KHE = 8;
const khongTheoDoi = () => () => {};

export default function PopoverNeo({
  neo,
  onDong,
  dau,
  chan,
  children,
}: {
  /** Phần tử neo (dòng khách, khung vàng…). null → canh giữa đầu màn. */
  neo: HTMLElement | null;
  onDong: () => void;
  /** Đầu hộp — tiêu đề (id gắn cho aria-labelledby). */
  dau: ReactNode;
  /** Chân hộp, dính đáy. */
  chan?: ReactNode;
  children: ReactNode;
}) {
  const hopRef = useRef<HTMLDivElement>(null);
  const tieuDeId = useId();
  const [huong, setHuong] = useState<"duoi" | "tren" | "ben">("duoi");
  // Portal chỉ khi đã ở trình duyệt (trang dựng sẵn ở máy chủ không có document).
  const coThe = useSyncExternalStore(khongTheoDoi, () => true, () => false);

  useLayoutEffect(() => {
    const hop = hopRef.current;
    if (!hop) return;
    function dat() {
      if (!hop) return;
      const cao = hop.offsetHeight;
      const rong = hop.offsetWidth;
      const W = window.innerWidth;
      const H = window.innerHeight;
      const kep = (v: number, a: number, b: number) => Math.min(Math.max(v, a), Math.max(a, b));
      const r = neo?.getBoundingClientRect();
      // x = mép TRÁI hộp. Mặc định căn mép phải hộp theo neo; neo ở nửa trái màn
      // (nút cột đầu bảng) thì căn mép trái theo neo — không bị đẩy sát mép màn
      // đè lên thanh menu.
      let x = W - rong - KHE * 2;
      let y = KHE * 8;
      let h: "duoi" | "tren" | "ben" = "duoi";
      if (r) {
        const duoi = r.bottom + KHE;
        const tren = r.top - KHE - cao;
        if (duoi + cao <= H - KHE) y = duoi;
        else if (tren >= KHE) [y, h] = [tren, "tren"];
        // Trên dưới đều thiếu chỗ: đặt BÊN PHẢI neo để không che dòng đang sửa.
        else if (r.right + KHE + rong <= W - KHE) [y, h] = [kep(r.top - 24, KHE, H - KHE - cao), "ben"];
        else y = Math.max(KHE, H - KHE - cao);
        x = h === "ben" ? r.right + KHE : r.right - rong >= KHE * 2 ? r.right - rong : r.left;
        hop.style.setProperty("--mui-x", `${Math.round(kep(r.left + r.width / 2 - x - 6, 12, rong - 24))}px`);
        hop.style.setProperty("--mui-y", `${Math.round(kep(r.top + r.height / 2 - y - 6, 12, cao - 24))}px`);
      }
      hop.style.setProperty("--neo-y", `${Math.round(y)}px`);
      hop.style.setProperty("--neo-x", `${Math.round(kep(x, KHE * 2, W - rong - KHE * 2))}px`);
      setHuong(h);
    }
    dat();
    const quan = new ResizeObserver(dat);
    quan.observe(hop);
    window.addEventListener("resize", dat);
    window.addEventListener("scroll", dat, true);
    return () => {
      quan.disconnect();
      window.removeEventListener("resize", dat);
      window.removeEventListener("scroll", dat, true);
    };
  }, [neo, coThe]);

  useEffect(() => {
    function esc(e: KeyboardEvent) {
      if (e.key === "Escape") onDong();
    }
    function ngoai(e: PointerEvent) {
      const t = e.target as Node | null;
      if (!t) return;
      if (hopRef.current?.contains(t)) return;
      if (neo?.contains(t)) return;
      onDong();
    }
    window.addEventListener("keydown", esc);
    document.addEventListener("pointerdown", ngoai);
    return () => {
      window.removeEventListener("keydown", esc);
      document.removeEventListener("pointerdown", ngoai);
    };
  }, [neo, onDong]);

  if (!coThe) return null;
  return createPortal(
    <>
      {/* Nền mờ chỉ ở dạng bottom sheet (điện thoại). */}
      <div aria-hidden className="fixed inset-0 z-40 bg-ink/40 md:hidden" />
      <div
        ref={hopRef}
        role="dialog"
        aria-modal="false"
        aria-labelledby={tieuDeId}
        className={
          "fixed z-50 flex flex-col border border-hairline bg-surface shadow-panel " +
          // Điện thoại: bottom sheet.
          "inset-x-0 bottom-0 max-h-[85vh] rounded-t-2xl " +
          // Máy rộng: hộp nổi neo theo biến CSS.
          "md:inset-x-auto md:bottom-auto md:top-(--neo-y) md:left-(--neo-x) " +
          "md:w-150 md:max-w-[calc(100vw-2rem)] md:max-h-[80vh] md:rounded-2xl"
        }
      >
        {/* Mũi tên chỉ về dòng neo (máy rộng). */}
        {neo ? (
          <span
            aria-hidden
            className={`absolute hidden size-3 rotate-45 border-hairline bg-surface md:block ${
              huong === "ben"
                ? "-left-1.5 top-(--mui-y) border-b border-l"
                : huong === "tren"
                  ? "-bottom-1.5 left-(--mui-x) border-b border-r"
                  : "-top-1.5 left-(--mui-x) border-l border-t"
            }`}
          />
        ) : null}
        <div className="flex items-start justify-between gap-3 border-b border-hairline px-4 py-3">
          <div id={tieuDeId} className="min-w-0 flex-1">
            {dau}
          </div>
          <button
            type="button"
            onClick={onDong}
            aria-label="Đóng"
            className="shrink-0 rounded-control p-1 text-ink-muted hover:bg-surface-sunken hover:text-ink"
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3 md:max-h-[52vh]">{children}</div>
        {chan ? (
          <div className="border-t border-hairline bg-surface-muted px-4 py-3 max-md:pb-[max(0.75rem,env(safe-area-inset-bottom))] md:rounded-b-2xl">
            {chan}
          </div>
        ) : null}
      </div>
    </>,
    document.body,
  );
}
