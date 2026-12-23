"use client";

/**
 * Ô TÊN của một dịch vụ trên Bảng giá (Tuyền 18/12/2026): tên + hộp "Sửa tên"
 * (tên, tên cũ, mô tả); và hai cột "Tên cũ" · "Mô tả" (`CotTenCuMoTa`).
 *
 * Mã dịch vụ là khoá, tên chỉ là nhãn: đổi tên thì MÁY CHỦ dồn tên trước vào
 * "tên cũ" (để nhân viên tìm bằng tên cũ vẫn ra) và ghi nhật ký. Màn chỉ gửi
 * đúng ô đã sửa — không tự ghép tên cũ ở đây.
 */

import { Pencil } from "lucide-react";
import { useState } from "react";

import Button from "@/components/ui/Button";
import ONhap from "@/components/ui/ONhap";
import PopoverNeo from "@/components/ui/PopoverNeo";

const O_CHU =
  "mt-1 block w-full rounded-control bg-surface px-3 py-2 text-body text-ink " +
  "ring-1 ring-inset ring-line-strong focus:outline-none focus:ring-2 focus:ring-brand-600";

export interface TenDv {
  name: string;
  ten_cu: string | null;
  mo_ta: string | null;
}

export default function TenDichVuBangGia({
  d,
  chiXem,
  ban,
  onSua,
}: {
  d: TenDv;
  chiXem: boolean;
  ban: boolean;
  /** Trả câu lỗi khi máy chủ từ chối — hộp giữ chữ đã gõ và hiện câu đó. */
  onSua: (patch: Record<string, unknown>, xong: string) => Promise<true | string> | void;
}) {
  const [neo, setNeo] = useState<HTMLElement | null>(null);
  const [mo, setMo] = useState(false);
  return (
    <>
      <div className="flex items-start gap-1">
        <p className="min-w-0 flex-1 text-emph font-medium text-ink">{d.name}</p>
        {chiXem ? null : (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            aria-label={`Sửa tên ${d.name}`}
            title="Sửa tên · tên cũ · mô tả"
            disabled={ban}
            onClick={(e) => {
              setNeo(e.currentTarget);
              setMo(true);
            }}
            className="min-h-10 shrink-0 lg:min-h-0"
          >
            <Pencil aria-hidden className="size-3.5" />
          </Button>
        )}
      </div>
      {mo ? <HopSuaTen d={d} neo={neo} ban={ban} onSua={onSua} onDong={() => setMo(false)} /> : null}
    </>
  );
}

/**
 * Hai cột "Tên cũ" · "Mô tả" của Bảng giá (Tuyền 18/12/2026: mỗi thứ một cột) —
 * hai ô con của lưới dòng. Máy rộng: luôn có ô ("—" khi trống) cho thẳng cột;
 * dưới 1024px (thẻ): dòng có nhãn, trống thì ẩn. Nhiều tên cũ: mỗi tên một dòng.
 */
export function CotTenCuMoTa({ d, nhan }: { d: TenDv; nhan: string }) {
  const tenCu = (d.ten_cu ?? "").split(";").map((t) => t.trim()).filter(Boolean);
  return (
    <>
      <div className={tenCu.length ? "min-w-0" : "hidden min-w-0 lg:block"}>
        <p className={nhan}>Tên cũ</p>
        {tenCu.length ? (
          tenCu.map((t) => (
            <p key={t} className="break-words text-meta text-ink-muted">
              {t}
            </p>
          ))
        ) : (
          <p className="text-meta text-ink-faint">—</p>
        )}
      </div>
      <div className={d.mo_ta ? "min-w-0" : "hidden min-w-0 lg:block"}>
        <p className={nhan}>Mô tả</p>
        <p className="line-clamp-3 whitespace-pre-line break-words text-meta text-ink-muted" title={d.mo_ta ?? undefined}>
          {d.mo_ta || "—"}
        </p>
      </div>
    </>
  );
}

function HopSuaTen({
  d,
  neo,
  ban,
  onSua,
  onDong,
}: {
  d: TenDv;
  neo: HTMLElement | null;
  ban: boolean;
  onSua: (patch: Record<string, unknown>, xong: string) => Promise<true | string> | void;
  onDong: () => void;
}) {
  const [ten, setTen] = useState(d.name);
  const [tenCu, setTenCu] = useState((d.ten_cu ?? "").split(";").map((t) => t.trim()).join("\n"));
  const [moTa, setMoTa] = useState(d.mo_ta ?? "");
  const [loi, setLoi] = useState<string | null>(null);

  // Chỉ gửi ô đã đổi: đổi tên thì máy chủ tự thêm tên trước vào "tên cũ".
  const patch: Record<string, unknown> = {};
  if (ten.trim() !== d.name) patch.name = ten;
  if (tenCu !== (d.ten_cu ?? "").split(";").map((t) => t.trim()).join("\n")) patch.ten_cu = tenCu;
  if (moTa !== (d.mo_ta ?? "")) patch.mo_ta = moTa;
  const coDoi = Object.keys(patch).length > 0;

  async function luu() {
    const xong = "name" in patch ? `Đã đổi tên “${d.name}” → “${ten.trim()}”.` : `Đã lưu “${d.name}”.`;
    setLoi(null);
    const kq = await onSua(patch, xong);
    if (typeof kq === "string") setLoi(kq || "Chưa lưu được — thử lại.");
    else onDong();
  }

  return (
    <PopoverNeo
      neo={neo}
      onDong={onDong}
      dau={
        <>
          <p className="text-emph font-semibold text-ink">Sửa tên — {d.name}</p>
          <p className="text-meta text-ink-muted">
            Mã dịch vụ giữ nguyên: lượt khám, hoá đơn, báo cáo cũ vẫn là dịch vụ này. Đổi tên thì tên
            hiện tại tự vào “Tên cũ” — nhân viên tìm bằng tên cũ vẫn ra.
          </p>
        </>
      }
      chan={
        <div className="flex flex-wrap items-center gap-2 px-4 py-3">
          <Button type="button" variant="primary" disabled={ban || !coDoi || !ten.trim()} onClick={() => void luu()}>
            {ban ? "Đang lưu…" : "Lưu"}
          </Button>
          <Button type="button" variant="ghost" onClick={onDong}>
            Đóng
          </Button>
          {loi ? (
            <p role="alert" className="basis-full text-meta text-danger">
              Chưa lưu: {loi}
            </p>
          ) : null}
        </div>
      }
    >
      <div className="space-y-3 px-4 py-3">
        <label className="block text-body text-ink-muted">
          Tên dịch vụ
          <ONhap
            value={ten}
            maxLength={300}
            disabled={ban}
            onChange={(e) => setTen(e.target.value)}
            className="mt-1 block w-full"
          />
        </label>
        <label className="block text-body text-ink-muted">
          Tên cũ (mỗi tên một dòng — tìm theo tên nào cũng ra)
          <textarea
            value={tenCu}
            rows={2}
            maxLength={500}
            disabled={ban}
            onChange={(e) => setTenCu(e.target.value)}
            className={O_CHU}
          />
        </label>
        <label className="block text-body text-ink-muted">
          Mô tả (ghi chú tự do)
          <textarea
            value={moTa}
            rows={3}
            maxLength={2000}
            disabled={ban}
            onChange={(e) => setMoTa(e.target.value)}
            className={O_CHU}
          />
        </label>
      </div>
    </PopoverNeo>
  );
}
