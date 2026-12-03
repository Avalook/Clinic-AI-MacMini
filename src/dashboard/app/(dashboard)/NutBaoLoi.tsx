"use client";

/**
 * NÚT BÁO LỖI NỔI — có ở MỌI màn (Tuyền 03/12/2026, thay form Notion "Phiếu báo
 * lỗi hệ thống"). Bong bóng góc phải dưới → bảng điền 3 câu + mức độ + ảnh/video.
 *
 * Điền sẵn họ tên và vai theo tài khoản; sửa được (có người báo hộ), không sửa
 * thì giữ mặc định. Người gửi THẬT vẫn do máy chủ ghi theo phiên đăng nhập.
 * Màn đang mở, trình duyệt, cỡ màn tự gửi kèm — không bắt gõ.
 *
 * Gửi hai bước: tạo phiếu (chữ) rồi tải TỪNG tệp có thanh tiến độ. Tệp nào hỏng
 * thì phiếu vẫn còn, nút "Gửi lại tệp lỗi" gắn tiếp vào ĐÚNG phiếu ấy.
 * Đóng bảng giữa chừng không mất bản nháp.
 */

import { useId, useState, type ClipboardEvent } from "react";
import { Bug, X } from "lucide-react";

import Button from "@/components/ui/Button";
import ChipChon from "@/components/ui/ChipChon";
import Dropzone from "@/components/ui/Dropzone";
import ONhap from "@/components/ui/ONhap";
import { taiTepCoTienDo } from "../../lib/tai-tep-co-tien-do";

const MUC_DO = [
  { ma: "khong_lam_tiep", ten: "Không làm tiếp được" },
  { ma: "mat_thoi_gian", ten: "Làm được nhưng mất thời gian" },
  { ma: "gop_y", ten: "Góp ý" },
] as const;

// Chỉ để BÁO SỚM trước khi tốn cả phút tải — máy chủ mới là luật (bao_loi_luat.py).
const TRAN_MB = 100;
const TOI_DA_TEP = 20;

type Tep = { file: File; phan: number; loi: string | null; xong: boolean };

const O_CHU =
  "mt-1 block w-full rounded-control bg-surface px-3 py-2 text-body text-ink ring-1 ring-inset ring-line-strong focus:outline-none focus:ring-2 focus:ring-brand-600";

function coMb(byte: number): string {
  if (byte < 1024 * 1024) return `${Math.max(1, Math.round(byte / 1024))} KB`;
  return `${(byte / 1024 / 1024).toFixed(1)} MB`;
}

export default function NutBaoLoi({ hoTen, vaiTro }: { hoTen: string; vaiTro: string }) {
  const id = useId();
  const [mo, setMo] = useState(false);
  const [ten, setTen] = useState(hoTen);
  const [vai, setVai] = useState(vaiTro);
  const [dangLam, setDangLam] = useState("");
  const [khoOBuoc, setKhoOBuoc] = useState("");
  const [anhHuong, setAnhHuong] = useState("");
  const [mucDo, setMucDo] = useState<string | null>(null);
  const [teps, setTeps] = useState<Tep[]>([]);
  const [phieuId, setPhieuId] = useState<string | null>(null);
  const [dangGui, setDangGui] = useState(false);
  const [loi, setLoi] = useState<string | null>(null);
  const [daGui, setDaGui] = useState(false);

  function themTep(ds: File[]) {
    const hop = ds.filter((f) => /^(image|video)\//.test(f.type) || f.type === "");
    const to = hop.filter((f) => f.size > TRAN_MB * 1024 * 1024);
    const nhan = hop.filter((f) => f.size <= TRAN_MB * 1024 * 1024);
    const du = teps.length + nhan.length > TOI_DA_TEP;
    setLoi(
      to.length
        ? `Tệp quá ${TRAN_MB}MB: ${to.map((f) => f.name).join(", ")}`
        : hop.length < ds.length
          ? "Chỉ gửi được ảnh hoặc video."
          : du
            ? `Tối đa ${TOI_DA_TEP} tệp một phiếu.`
            : null,
    );
    setTeps((cu) =>
      [...cu, ...nhan.map((file) => ({ file, phan: 0, loi: null, xong: false }))].slice(
        0,
        TOI_DA_TEP,
      ),
    );
  }

  // Ctrl+V dán ảnh chụp màn hình khi đang ở trong bảng — không phải lưu ra tệp trước.
  function onPaste(e: ClipboardEvent) {
    const anh = [...e.clipboardData.files].filter((f) => f.type.startsWith("image/"));
    if (!anh.length) return;
    e.preventDefault();
    themTep(
      anh.map(
        (f, i) => new File([f], f.name || `anh-dan-${Date.now()}-${i}.png`, { type: f.type }),
      ),
    );
  }

  async function taiCacTep(pid: string, ds: Tep[]) {
    let hong = 0;
    for (let i = 0; i < ds.length; i++) {
      if (ds[i].xong) continue;
      const f = ds[i].file;
      const doi = (sua: Partial<Tep>) =>
        setTeps((cu) => cu.map((t) => (t.file === f ? { ...t, ...sua } : t)));
      doi({ loi: null, phan: 0 });
      const cau = await taiTepCoTienDo(
        `/api/bao-loi/tep?phieu_id=${encodeURIComponent(pid)}`,
        f,
        (phan) => doi({ phan }),
      );
      if (cau) hong++;
      doi(cau ? { loi: cau } : { xong: true, phan: 100 });
    }
    return hong;
  }

  async function gui() {
    setDangGui(true);
    setLoi(null);
    try {
      let pid = phieuId;
      if (!pid) {
        const r = await fetch("/api/bao-loi", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ho_ten: ten,
            vai_tro: vai,
            dang_lam: dangLam,
            kho_o_buoc: khoOBuoc,
            anh_huong: anhHuong,
            muc_do: mucDo,
            man_hinh: `${window.location.pathname}${window.location.search}`,
            trinh_duyet: navigator.userAgent,
            co_man: `${window.innerWidth}x${window.innerHeight}`,
            so_tep_chon: teps.length,
          }),
        }).catch(() => null);
        const j = (await r?.json().catch(() => null)) as { id?: string; error?: string } | null;
        if (!r?.ok || !j?.id) {
          setLoi(j?.error ?? "Không gửi được — kiểm tra mạng rồi thử lại.");
          return;
        }
        pid = j.id;
        setPhieuId(pid);
      }
      const hong = await taiCacTep(pid, teps);
      if (hong) {
        setLoi(`Phiếu đã gửi, nhưng ${hong} tệp chưa lên. Bấm "Gửi lại tệp lỗi".`);
        return;
      }
      setDaGui(true);
    } finally {
      setDangGui(false);
    }
  }

  function phieuMoi() {
    setDangLam("");
    setKhoOBuoc("");
    setAnhHuong("");
    setMucDo(null);
    setTeps([]);
    setPhieuId(null);
    setLoi(null);
    setDaGui(false);
  }

  const conTepLoi = phieuId !== null && teps.some((t) => t.loi);

  return (
    <>
      <button
        type="button"
        onClick={() => setMo((m) => !m)}
        aria-expanded={mo}
        aria-controls={`${id}-bang`}
        aria-label="Báo lỗi hệ thống"
        title="Báo lỗi hệ thống"
        className="fixed bottom-[calc(env(safe-area-inset-bottom)+4.5rem)] right-3 z-30 flex size-12 items-center justify-center rounded-full bg-brand-600 text-white shadow-panel ring-4 ring-surface transition-colors hover:bg-brand-700 active:bg-brand-800 md:bottom-6 md:right-6 print:hidden"
      >
        {mo ? <X className="size-5" aria-hidden /> : <Bug className="size-6" aria-hidden />}
      </button>

      {mo ? (
        <section
          id={`${id}-bang`}
          role="dialog"
          aria-labelledby={`${id}-tieu-de`}
          onPaste={onPaste}
          onKeyDown={(e) => {
            if (e.key === "Escape" && !dangGui) setMo(false);
          }}
          className="fixed inset-0 z-50 flex flex-col bg-surface md:inset-auto md:bottom-24 md:right-6 md:max-h-[min(44rem,calc(100vh-8rem))] md:w-[26rem] md:rounded-card md:shadow-panel md:ring-1 md:ring-line print:hidden"
        >
          <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
            <h2 id={`${id}-tieu-de`} className="flex items-center gap-2 text-title font-semibold text-ink">
              <Bug className="size-5 text-brand-600" aria-hidden />
              Báo lỗi hệ thống
            </h2>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setMo(false)}
              disabled={dangGui}
              aria-label="Đóng"
            >
              <X className="size-4" aria-hidden />
            </Button>
          </header>

          {daGui ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
              <p className="text-emph font-semibold text-ink">Đã gửi phiếu báo lỗi</p>
              <p className="text-body text-ink-muted">
                Cảm ơn bạn. Quản lý sẽ xem ở mục Vận hành hệ thống.
              </p>
              <div className="flex gap-2">
                <Button type="button" variant="secondary" onClick={phieuMoi}>
                  Gửi phiếu khác
                </Button>
                <Button
                  type="button"
                  onClick={() => {
                    phieuMoi();
                    setMo(false);
                  }}
                >
                  Đóng
                </Button>
              </div>
            </div>
          ) : (
            <>
              <div className="flex-1 space-y-4 overflow-y-auto px-4 py-3">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <label className="block text-body font-medium text-ink">
                    Họ tên
                    <ONhap value={ten} onChange={(e) => setTen(e.target.value)} className="mt-1 w-full" maxLength={200} />
                  </label>
                  <label className="block text-body font-medium text-ink">
                    Vai trò
                    <ONhap value={vai} onChange={(e) => setVai(e.target.value)} className="mt-1 w-full" maxLength={100} />
                  </label>
                </div>

                <label className="block text-body font-medium text-ink">
                  Bạn đang làm việc gì?
                  <textarea
                    value={dangLam}
                    onChange={(e) => setDangLam(e.target.value)}
                    rows={2}
                    maxLength={4000}
                    placeholder="Ví dụ: Lấy thêm thuốc từ kho để bán cho khách"
                    className={O_CHU}
                  />
                </label>
                <label className="block text-body font-medium text-ink">
                  Bạn gặp khó khăn ở bước nào? <span className="text-danger">*</span>
                  <textarea
                    value={khoOBuoc}
                    onChange={(e) => setKhoOBuoc(e.target.value)}
                    rows={3}
                    maxLength={4000}
                    placeholder="Ví dụ: Phải tạo phiếu chuyển kho trước khi bán"
                    className={O_CHU}
                  />
                </label>
                <label className="block text-body font-medium text-ink">
                  Ảnh hưởng thế nào đến công việc?
                  <textarea
                    value={anhHuong}
                    onChange={(e) => setAnhHuong(e.target.value)}
                    rows={2}
                    maxLength={4000}
                    placeholder="Ví dụ: Khách phải chờ lâu, phải làm nhiều lần trong ngày"
                    className={O_CHU}
                  />
                </label>

                <fieldset>
                  <legend className="text-body font-medium text-ink">
                    Mức độ ảnh hưởng <span className="text-danger">*</span>
                  </legend>
                  <div className="mt-1 flex flex-wrap gap-2">
                    {MUC_DO.map((m) => (
                      <ChipChon
                        key={m.ma}
                        kieu="mot"
                        ten={`${id}-muc-do`}
                        chon={mucDo === m.ma}
                        onDoi={() => setMucDo(m.ma)}
                      >
                        {m.ten}
                      </ChipChon>
                    ))}
                  </div>
                </fieldset>

                <div>
                  <p className="mb-1 text-body font-medium text-ink">Hình ảnh / video ghi lại lỗi</p>
                  <Dropzone
                    onChon={themTep}
                    accept="image/*,video/*"
                    gon={teps.length > 0}
                    disabled={dangGui || teps.length >= TOI_DA_TEP}
                    nhan="Chọn ảnh hoặc video"
                    phu={`Hoặc bấm vào bảng này rồi Ctrl+V để dán ảnh chụp màn hình · tối đa ${TOI_DA_TEP} tệp, mỗi tệp ${TRAN_MB}MB`}
                  />
                  {teps.length > 0 ? (
                    <ul className="mt-2 space-y-1.5">
                      {teps.map((t, i) => (
                        <li key={`${t.file.name}-${t.file.size}-${i}`} className="rounded-control bg-surface-muted px-2.5 py-1.5">
                          <div className="flex items-center gap-2 text-meta">
                            <span className="min-w-0 flex-1 truncate text-ink">{t.file.name}</span>
                            <span className="shrink-0 text-ink-muted">
                              {t.xong ? "Đã lên" : dangGui && t.phan > 0 ? `${t.phan}%` : coMb(t.file.size)}
                            </span>
                            {!t.xong && !dangGui ? (
                              <button
                                type="button"
                                onClick={() => setTeps((cu) => cu.filter((x) => x !== t))}
                                aria-label={`Bỏ tệp ${t.file.name}`}
                                className="shrink-0 rounded-control p-1 text-ink-muted hover:bg-surface-sunken hover:text-ink"
                              >
                                <X className="size-3.5" aria-hidden />
                              </button>
                            ) : null}
                          </div>
                          {dangGui || t.xong ? (
                            <progress
                              value={t.phan}
                              max={100}
                              aria-label={`Tiến độ gửi ${t.file.name}`}
                              className="mt-1 block h-1 w-full accent-brand-600"
                            />
                          ) : null}
                          {t.loi ? <p className="mt-1 text-meta text-danger">{t.loi}</p> : null}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              </div>

              <footer className="space-y-2 border-t border-line px-4 py-3 pb-[calc(env(safe-area-inset-bottom)+0.75rem)] md:pb-3">
                {loi ? (
                  <p role="alert" className="text-body text-danger">
                    {loi}
                  </p>
                ) : null}
                <Button type="button" size="lg" className="w-full" onClick={() => void gui()} disabled={dangGui}>
                  {dangGui ? "Đang gửi…" : conTepLoi ? "Gửi lại tệp lỗi" : "Gửi"}
                </Button>
              </footer>
            </>
          )}
        </section>
      ) : null}
    </>
  );
}
