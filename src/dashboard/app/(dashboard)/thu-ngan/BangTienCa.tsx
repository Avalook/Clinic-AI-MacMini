"use client";

// Tiền ở quầy theo tiền mặt / từng tài khoản, để thu ngân đối chiếu trước khi kiểm tiền
// cuối ca. Cùng bảng với Báo cáo tài chính; ai xem được của ai do máy chủ quyết.

import { useCallback, useEffect, useState } from "react";

import NganGap from "@/components/ui/NganGap";

import BangThuNgan from "../bao-cao-tai-chinh/BangThuNgan";
import HopTruyNguon from "../bao-cao-tai-chinh/HopTruyNguon";
import type { BangNguoiThu, Mo } from "../bao-cao-tai-chinh/kieu";
import { useNgheBang } from "../dung-nghe-bang";
import TienLeDauCa, { type TienLe } from "./TienLeDauCa";

const BANG = ["payment_cycle", "payment_refund", "payment_cycle_doi_hinh_thuc", "tai_khoan_nhan"] as const;

type Goi = { bang: BangNguoiThu[]; chi_cua_minh: boolean; tien_le: TienLe[]; ghi_tien_le_duoc: boolean };

export default function BangTienCa({ quay, tu, den, ca, coSo }: {
  quay: "dich_vu" | "thuoc"; tu: string; den: string; ca?: string; coSo?: string;
}) {
  const pham = new URLSearchParams({ kind: quay, tu, den, ...(ca ? { ca } : {}), ...(coSo ? { co_so: coSo } : {}) }).toString();
  // Gắn kết quả với phạm vi đã hỏi: đổi ngày thì số cũ không đứng dưới ngày mới.
  const [kq, setKq] = useState<{ pham: string; goi: Goi | null; loi: string | null } | null>(null);
  const [mo, setMo] = useState<Mo | null>(null);

  const tai = useCallback(async () => {
    try {
      const r = await fetch(`/api/cashier/bang-thu?${pham}`, { cache: "no-store" });
      const d = (await r.json().catch(() => null)) as (Goi & { message?: string; error?: string }) | null;
      setKq(r.ok && d
        ? { pham, goi: d, loi: null }
        : { pham, goi: null, loi: d?.message ?? d?.error ?? "Không đọc được bảng tiền theo thu ngân." });
    } catch {
      setKq({ pham, goi: null, loi: "Mất kết nối tới máy chủ." });
    }
  }, [pham]);
  useEffect(() => {
    const t = setTimeout(() => void tai(), 250);
    return () => clearTimeout(t);
  }, [tai]);
  useNgheBang(BANG, tai);

  const { goi, loi } = kq?.pham === pham ? kq : { goi: null, loi: null };
  return (
    <section aria-label="Đối chiếu tiền" className="rounded-card border border-line bg-surface p-3 shadow-card">
      <NganGap co="the" moSan nhoKhoa={`doi-chieu-tien-${quay}`} tieuDe="Đối chiếu tiền theo thu ngân">
      <div className="space-y-3">
      {loi ? <p role="alert" className="text-body text-danger">{loi}</p> : null}
      {!goi && !loi ? <p role="status" className="text-body text-ink-muted">Đang tải bảng tiền…</p> : null}
      {goi ? (
        <>
          {goi.chi_cua_minh ? (
            <p className="text-meta text-ink-muted">Chỉ gồm tiền bạn thu, hoàn, huỷ trong ngày và quầy được phân công.</p>
          ) : null}
          {goi.bang.length > 0
            ? <BangThuNgan ds={goi.bang} onMo={setMo} />
            : <p className="text-body text-ink-muted">Chưa có khoản tiền nào trong khoảng này.</p>}
          <TienLeDauCa ds={goi.tien_le} ghiDuoc={goi.ghi_tien_le_duoc} quay={quay} coSo={coSo}
            nhieuNgay={tu !== den} onXong={() => void tai()} />
        </>
      ) : null}
      </div>
      </NganGap>
      {mo ? (
        <HopTruyNguon mo={mo} tu={tu} den={den} onDong={() => setMo(null)}
          cuaTien={them => `/api/cashier/bang-thu/dong?${pham}&${new URLSearchParams(them)}`} />
      ) : null}
    </section>
  );
}
