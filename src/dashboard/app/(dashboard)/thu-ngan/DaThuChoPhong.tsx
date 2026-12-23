"use client";

// Khách ĐÃ THU ĐỦ nhưng còn dịch vụ chưa làm: lượt rời danh sách chờ thu mà vẫn cần
// chỗ để xếp / đổi phòng (Tuyền 24/09/2026), hoặc để ghi "khách không làm dịch vụ này".
// Phòng bật "Nhận tại phòng" thì không có gì để xếp — khách vẫn phải hiện ở đây nhờ cờ
// `con_dv_da_tra` máy chủ trả, không thì quầy hết chỗ ghi khách đổi ý.

import SoLuot from "@/components/ui/SoLuot";
import { sdtDoc } from "@/lib/sdt";

import NutXemLuot from "../_lam-viec/NutXemLuot";
import type { KetQuaBo } from "./KetQuaKhongLam";
import KhachKhongLam from "./KhachKhongLam";
import XepPhongDaThu, { type DaTraChoPhong } from "./XepPhongDaThu";

export interface LuotDaThu {
  visit_id: string;
  full_name: string | null;
  patient_code: string | null;
  phone: string | null;
  so_booking?: number | null;
  so_tiep_don?: number | null;
  xep_phong?: DaTraChoPhong[];
  /** Máy chủ: lượt còn dịch vụ đã trả tiền mà chưa làm. */
  con_dv_da_tra?: boolean;
}

/** Hai khối "dịch vụ đã chốt, chưa làm" của một lượt: xếp phòng + khách không làm. */
export function ViecChuaLam({ l, onDoi, onBo }: { l: LuotDaThu; onDoi: () => void; onBo: (kq: KetQuaBo) => void }) {
  return (
    <>
      <XepPhongDaThu ds={l.xep_phong ?? []} onDoi={onDoi} visitId={l.visit_id} />
      {l.con_dv_da_tra ? (
        <div className="border-b border-line px-4 py-3 last:border-b-0">
          <KhachKhongLam visitId={l.visit_id} khach={l.full_name} onBo={onBo} />
        </div>
      ) : null}
    </>
  );
}

export default function DaThuChoPhong({
  ds,
  onDoi,
  onBo,
}: {
  ds: LuotDaThu[];
  onDoi: () => void;
  onBo: (kq: KetQuaBo) => void;
}) {
  if (ds.length === 0) return null;
  return (
    <div className="space-y-3">
      <p className="text-body font-semibold text-ink">Đã thu — còn dịch vụ chưa làm xong ({ds.length})</p>
      {ds.map((l) => (
        <article key={l.visit_id} className="rounded-card border border-line bg-surface shadow-card">
          <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b border-line px-4 py-3">
            <div className="min-w-0">
              <p className="flex flex-wrap items-center gap-1.5 text-body font-semibold text-ink">
                {l.full_name ?? "—"}
                {sdtDoc(l.phone) ? <span className="font-normal tabular-nums text-ink-muted">{sdtDoc(l.phone)}</span> : null}
                <SoLuot booking={l.so_booking} checkin={l.so_tiep_don} />
              </p>
              <p className="text-meta text-ink-muted">{l.patient_code ?? ""}</p>
            </div>
            <NutXemLuot visitId={l.visit_id} nhan="Xem hành trình" />
          </header>
          <ViecChuaLam l={l} onDoi={onDoi} onBo={onBo} />
        </article>
      ))}
    </div>
  );
}
