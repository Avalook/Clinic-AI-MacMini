"use client";

// Tab "Báo lỗi nhân viên" (03/12/2026) — phiếu gửi từ nút báo lỗi nổi ở mọi màn.
//
// Mỗi phiếu một thẻ: ai gửi, vai, màn đang mở, 3 câu trả lời, ảnh/video. Quản lý
// đánh dấu Đang sửa / Đã sửa / Bỏ qua (kèm ghi chú); "Hoàn tác" trả về trạng thái
// ngay trước — máy chủ tính sẵn (`trang_thai_truoc`), màn chỉ vẽ và gửi lệnh.
// Phiếu mới tới thì tự hiện (nghe bảng qua SSE), không cần tải lại trang.

import { useCallback, useEffect, useState } from "react";
import { Play } from "lucide-react";

import Button from "@/components/ui/Button";
import Chip, { type ChipTone } from "@/components/ui/Chip";
import Lightbox, { type TepXem } from "@/components/ui/Lightbox";
import ONhap from "@/components/ui/ONhap";
import { fmtTime } from "@/lib/datetime";
import { useNgheBang } from "../dung-nghe-bang";

type TrangThai = "moi" | "dang_sua" | "da_sua" | "bo_qua";

interface Phieu {
  id: string;
  gui_luc: string | null;
  ho_ten: string;
  vai_tro: string;
  tai_khoan: string | null;
  dang_lam: string | null;
  kho_o_buoc: string;
  anh_huong: string | null;
  muc_do: string;
  muc_do_ten: string;
  man_hinh: string | null;
  co_man: string | null;
  trang_thai: TrangThai;
  trang_thai_ten: string;
  trang_thai_truoc: TrangThai | null;
  lich_su: { trang_thai: string; ghi_chu: string | null; luc: string | null; boi: string | null }[];
  tep: { id: string; loai: string; mime: string; ten_goc: string | null; so_byte: number }[];
  thieu_tep: number;
}

const TONE_TT: Record<TrangThai, ChipTone> = {
  moi: "danger",
  dang_sua: "warning",
  da_sua: "success",
  bo_qua: "neutral",
};
const TONE_MUC: Record<string, ChipTone> = {
  khong_lam_tiep: "danger",
  mat_thoi_gian: "warning",
  gop_y: "neutral",
};
const NUT: { ma: TrangThai; ten: string }[] = [
  { ma: "dang_sua", ten: "Đang sửa" },
  { ma: "da_sua", ten: "Đã sửa" },
  { ma: "bo_qua", ten: "Bỏ qua" },
];
const LOC: { ma: TrangThai | ""; ten: string }[] = [
  { ma: "", ten: "Tất cả" },
  { ma: "moi", ten: "Mới" },
  { ma: "dang_sua", ten: "Đang sửa" },
  { ma: "da_sua", ten: "Đã sửa" },
  { ma: "bo_qua", ten: "Bỏ qua" },
];
const BANG = ["phieu_bao_loi", "phieu_bao_loi_xu_ly", "phieu_bao_loi_tep"] as const;

function ngayGio(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getDate()}/${d.getMonth() + 1} ${fmtTime(iso)}`;
}

function srcTep(id: string): string {
  return `/api/ops/bao-loi/tep?id=${id}`;
}

export default function BaoLoiNhanVien() {
  const [loc, setLoc] = useState<TrangThai | "">("moi");
  const [ds, setDs] = useState<Phieu[] | null>(null);
  const [loi, setLoi] = useState<string | null>(null);
  const [dang, setDang] = useState<string | null>(null);
  const [ghiChu, setGhiChu] = useState<Record<string, string>>({});
  const [xem, setXem] = useState<{ phieu: Phieu; batDau: number } | null>(null);

  const nap = useCallback(async () => {
    const r = await fetch(`/api/ops/bao-loi${loc ? `?trang_thai=${loc}` : ""}`, {
      cache: "no-store",
    }).catch(() => null);
    const j = r?.ok ? ((await r.json()) as { phieu: Phieu[] }) : null;
    setLoi(j ? null : "Không đọc được danh sách phiếu — thử tải lại.");
    setDs(j?.phieu ?? []);
  }, [loc]);

  useEffect(() => {
    let huy = false;
    const chay = () => {
      if (!huy) void nap();
    };
    chay();
    return () => {
      huy = true;
    };
  }, [nap]);
  useNgheBang(BANG, nap);

  const doi = async (p: Phieu, trangThai: TrangThai) => {
    setDang(p.id);
    const r = await fetch("/api/ops/bao-loi", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phieu_id: p.id, trang_thai: trangThai, ghi_chu: ghiChu[p.id] ?? null }),
    }).catch(() => null);
    setDang(null);
    if (!r?.ok) {
      const j = (await r?.json().catch(() => null)) as { error?: string } | null;
      setLoi(j?.error ?? "Không đổi được trạng thái phiếu.");
      return;
    }
    setGhiChu((g) => ({ ...g, [p.id]: "" }));
    await nap();
  };

  return (
    <div className="space-y-4 p-4 lg:p-5">
      <div className="flex flex-wrap items-center gap-2">
        {LOC.map((l) => (
          <Button
            key={l.ma || "tat-ca"}
            type="button"
            size="sm"
            variant={loc === l.ma ? "primary" : "ghost"}
            aria-pressed={loc === l.ma}
            onClick={() => setLoc(l.ma)}
          >
            {l.ten}
          </Button>
        ))}
      </div>
      <p className="text-meta text-ink-muted">
        Phiếu nhân viên gửi từ nút báo lỗi (hình con bọ) ở góc mỗi màn. Họ tên và vai là chữ người gửi
        điền; tài khoản đã gửi ghi bên cạnh nếu khác.
      </p>
      {loi ? (
        <p role="alert" className="rounded-control border border-danger bg-danger-bg px-3 py-2 text-meta text-danger">
          {loi}
        </p>
      ) : null}

      {ds === null ? (
        <p className="text-body text-ink-muted">Đang tải…</p>
      ) : ds.length === 0 ? (
        <p className="rounded-control bg-success-bg px-3 py-2 text-body text-success">
          Không có phiếu nào{loc ? ` ở mục “${LOC.find((l) => l.ma === loc)?.ten}”` : ""}.
        </p>
      ) : (
        <ul className="space-y-3">
          {ds.map((p) => (
            <li key={p.id} className="rounded-card border border-hairline bg-surface p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Chip tone={TONE_TT[p.trang_thai]}>{p.trang_thai_ten}</Chip>
                <Chip tone={TONE_MUC[p.muc_do] ?? "neutral"}>{p.muc_do_ten}</Chip>
                <span className="text-body font-semibold text-ink">{p.ho_ten}</span>
                <span className="text-meta text-ink-muted">
                  {p.vai_tro} · {ngayGio(p.gui_luc)}
                  {p.tai_khoan && p.tai_khoan !== p.ho_ten ? ` · tài khoản ${p.tai_khoan}` : ""}
                </span>
              </div>
              {p.man_hinh ? (
                <p className="mt-1 break-all text-meta text-ink-muted">
                  Màn: <code>{p.man_hinh}</code>
                  {p.co_man ? ` · cỡ ${p.co_man}` : ""}
                </p>
              ) : null}
              <dl className="mt-2 grid gap-1.5 text-body">
                {p.dang_lam ? (
                  <div>
                    <dt className="text-meta text-ink-muted">Đang làm</dt>
                    <dd className="whitespace-pre-wrap break-words text-ink">{p.dang_lam}</dd>
                  </div>
                ) : null}
                <div>
                  <dt className="text-meta text-ink-muted">Khó ở bước</dt>
                  <dd className="whitespace-pre-wrap break-words text-ink">{p.kho_o_buoc}</dd>
                </div>
                {p.anh_huong ? (
                  <div>
                    <dt className="text-meta text-ink-muted">Ảnh hưởng</dt>
                    <dd className="whitespace-pre-wrap break-words text-ink">{p.anh_huong}</dd>
                  </div>
                ) : null}
              </dl>

              {p.tep.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-2">
                  {p.tep.map((t, i) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setXem({ phieu: p, batDau: i })}
                      aria-label={`Xem ${t.ten_goc ?? (t.loai === "VIDEO" ? "video" : "ảnh")}`}
                      className="relative size-20 overflow-hidden rounded-control bg-surface-sunken ring-1 ring-line hover:ring-brand-600"
                    >
                      {t.loai === "VIDEO" ? (
                        <>
                          <video src={`${srcTep(t.id)}#t=0.5`} preload="metadata" muted playsInline className="size-full object-cover" />
                          <Play className="absolute inset-0 m-auto size-6 text-white drop-shadow" aria-hidden />
                        </>
                      ) : (
                        // eslint-disable-next-line @next/next/no-img-element -- ảnh đi qua cửa XÁC THỰC; bộ tối ưu ảnh không mang cookie phiên.
                        <img src={srcTep(t.id)} alt="" loading="lazy" className="size-full object-cover" />
                      )}
                    </button>
                  ))}
                </div>
              ) : null}
              {p.thieu_tep > 0 ? (
                <p className="mt-1 text-meta text-warning">
                  Người gửi chọn {p.thieu_tep + p.tep.length} tệp, mới lên {p.tep.length} — {p.thieu_tep} tệp chưa lên được.
                </p>
              ) : null}

              <div className="mt-3 flex flex-wrap items-center gap-2">
                <ONhap
                  value={ghiChu[p.id] ?? ""}
                  onChange={(e) => setGhiChu((g) => ({ ...g, [p.id]: e.target.value }))}
                  placeholder="Ghi chú xử lý (tuỳ chọn)"
                  maxLength={2000}
                  aria-label="Ghi chú xử lý"
                  className="min-w-0 flex-1 basis-56"
                />
                {NUT.filter((n) => n.ma !== p.trang_thai).map((n) => (
                  <Button
                    key={n.ma}
                    type="button"
                    size="sm"
                    variant={n.ma === "da_sua" ? "soft" : "ghost"}
                    disabled={dang === p.id}
                    onClick={() => void doi(p, n.ma)}
                  >
                    {n.ten}
                  </Button>
                ))}
                {p.trang_thai_truoc ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={dang === p.id}
                    onClick={() => void doi(p, p.trang_thai_truoc as TrangThai)}
                  >
                    Hoàn tác
                  </Button>
                ) : null}
              </div>

              {p.lich_su.length > 0 ? (
                <details className="mt-2">
                  <summary className="cursor-pointer text-meta text-ink-muted">
                    Lịch sử xử lý ({p.lich_su.length})
                  </summary>
                  <ul className="mt-1 space-y-0.5 text-meta text-ink-muted">
                    {p.lich_su.map((x, i) => (
                      <li key={`${x.luc}-${i}`}>
                        {ngayGio(x.luc)} · {x.boi ?? "—"} → {LOC.find((l) => l.ma === x.trang_thai)?.ten ?? x.trang_thai}
                        {x.ghi_chu ? ` · ${x.ghi_chu}` : ""}
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      {xem ? (
        <Lightbox
          tieuDe={`Phiếu của ${xem.phieu.ho_ten}`}
          phuDe={ngayGio(xem.phieu.gui_luc)}
          batDau={xem.batDau}
          tep={xem.phieu.tep.map<TepXem>((t) => ({
            id: t.id,
            src: srcTep(t.id),
            ten: t.ten_goc ?? (t.loai === "VIDEO" ? "Video" : "Ảnh"),
            loai: t.loai,
            taiVe: srcTep(t.id),
          }))}
          onDong={() => setXem(null)}
        />
      ) : null}
    </div>
  );
}
