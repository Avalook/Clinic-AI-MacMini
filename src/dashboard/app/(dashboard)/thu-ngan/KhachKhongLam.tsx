"use client";

// "KHÁCH KHÔNG LÀM DỊCH VỤ NÀY" ở quầy thu (tài chính chặng 5, Q1 — Tuyền chốt
// 22/12/2026). Khách báo ở quầy là không làm một dịch vụ đã trả tiền → bỏ chỉ
// định ngay tại đây (đúng lệnh bỏ chỉ định có sẵn), tiền đã thu TỰ VÀO VÍ khách;
// buổi lẻ của liệu trình thì tiền giữ trong gói. [Hoàn cho khách] và [Hoàn tác]
// hiện ở đầu màn (`KetQuaKhongLam`).
//
// Ai bấm được, dòng nào bấm được, bao nhiêu tiền: máy chủ tính
// (`/api/tai-chinh/dong-da-thu`). Màn chỉ vẽ cờ và gửi lệnh. Danh sách chỉ tải
// khi bấm mở — bảng quầy tải lại liên tục, không gọi thêm cho mọi khách.

import { useState } from "react";

import Button from "@/components/ui/Button";
import ONhap from "@/components/ui/ONhap";
import XacNhanTaiCho from "@/components/ui/XacNhanTaiCho";
import { tien } from "@/lib/hinh-thuc-thu";
import { loiDocDuoc } from "@/lib/loi-doc-duoc";

import { guiThaoTac } from "../_lam-viec/api";
import type { KetQuaBo } from "./KetQuaKhongLam";

type Dong = {
  order_id: string;
  ten: string | null;
  so_tien: number;
  giu_trong_goi: boolean;
  duoc: boolean;
  ly_do_khong: string | null;
};
type DanhSach = { co_quyen: boolean; dong: Dong[] };

export default function KhachKhongLam({
  visitId,
  khach,
  onBo,
}: {
  visitId: string;
  khach: string | null;
  /** Bỏ xong: màn quầy giữ kết quả và vẽ `KetQuaKhongLam`. */
  onBo: (kq: KetQuaBo) => void;
}) {
  const [ds, setDs] = useState<DanhSach | null>(null);
  const [mo, setMo] = useState(false);
  const [chon, setChon] = useState<Dong | null>(null);
  const [lyDo, setLyDo] = useState("");
  const [dang, setDang] = useState(false);
  const [loi, setLoi] = useState<string | null>(null);

  async function tai() {
    setLoi(null);
    try {
      const r = await fetch(`/api/tai-chinh/dong-da-thu?visit_id=${encodeURIComponent(visitId)}`);
      const d = (await r.json().catch(() => null)) as DanhSach | null;
      if (!r.ok || !d) setLoi(loiDocDuoc(d, `Chưa tải được (HTTP ${r.status}).`));
      else setDs(d);
    } catch {
      setLoi("Mất kết nối — chưa tải được.");
    }
  }

  async function bo(d: Dong) {
    setDang(true);
    setLoi(null);
    const r = await guiThaoTac("huy-chi-dinh", d.order_id, { ly_do: lyDo.trim(), xac_nhan: true });
    setDang(false);
    if (!r.ok) return setLoi(r.loi);
    setChon(null);
    setLyDo("");
    setDs(null);
    setMo(false);
    onBo({
      visitId,
      khach,
      ten: d.ten ?? "dịch vụ",
      vaoVi: Number(r.data.tien_thua ?? 0),
      hoanDuoc: (r.data.hoan_duoc ?? {}) as Record<string, number>,
      dangThua: Number(r.data.dang_thua ?? 0),
      buNo: Number(r.data.bu_no ?? 0),
      giu: Number(r.data.giu_trong_lieu_trinh ?? 0),
      soSuaId: typeof r.data.so_sua_id === "string" ? r.data.so_sua_id : null,
      lyDoKhong: typeof r.data.ly_do_khong_hoan === "string" ? r.data.ly_do_khong_hoan : null,
    });
  }

  if (!mo) {
    return (
      <Button
        type="button"
        size="sm"
        variant="ghost"
        onClick={() => {
          setMo(true);
          void tai();
        }}
      >
        Khách không làm dịch vụ đã trả tiền?
      </Button>
    );
  }

  return (
    <div className="space-y-2 rounded-card bg-surface-sunken p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-meta font-semibold uppercase tracking-wide text-ink-muted">
          Dịch vụ đã trả tiền
        </p>
        <Button type="button" size="sm" variant="ghost" onClick={() => (setMo(false), setChon(null))}>
          Đóng
        </Button>
      </div>
      {loi ? <p className="text-meta text-danger">{loi}</p> : null}
      {ds === null && !loi ? <p className="text-meta text-ink-muted">Đang tải…</p> : null}
      {ds && ds.dong.length === 0 ? (
        <p className="text-meta text-ink-muted">Không còn dịch vụ nào đã trả tiền mà chưa làm.</p>
      ) : null}
      {ds && !ds.co_quyen && ds.dong.length > 0 ? (
        <p className="text-meta text-ink-muted">Bạn chưa có quyền thu tiền dịch vụ nên không ghi được.</p>
      ) : null}
      <ul className="divide-y divide-line">
        {ds?.dong.map((d) => (
          <li key={d.order_id} className="space-y-1 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-body text-ink">
                {d.ten ?? "—"} <span className="tabular-nums text-ink-muted">· {tien(d.so_tien)}</span>
              </span>
              {d.duoc ? (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={dang}
                  onClick={() => (setChon(d), setLyDo(""))}
                >
                  Khách không làm dịch vụ này
                </Button>
              ) : d.ly_do_khong ? (
                <span className="text-meta text-ink-muted">{d.ly_do_khong}</span>
              ) : null}
            </div>
            {chon?.order_id === d.order_id ? (
              <XacNhanTaiCho
                cau={
                  d.giu_trong_goi
                    ? `${tien(d.so_tien)} giữ lại trong liệu trình (thành 1 buổi đã trả trước).`
                    : `${tien(d.so_tien)} trừ phần khách còn thiếu của lượt này (nếu có), còn lại vào ví khách — dùng trả lần sau, hoặc hoàn cho khách ngay sau bước này.`
                }
                nhanDongY="Ghi khách không làm"
                onDongY={() => void bo(d)}
                onThoi={() => setChon(null)}
                dangGui={dang}
                choDongY={lyDo.trim().length > 0}
              >
                <ONhap
                  id={`ly-do-khong-lam-${d.order_id}`}
                  className="w-full"
                  placeholder="Lý do (bắt buộc) — vd khách đổi ý, hẹn làm nơi khác"
                  value={lyDo}
                  maxLength={500}
                  onChange={(e) => setLyDo(e.target.value)}
                />
              </XacNhanTaiCho>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
