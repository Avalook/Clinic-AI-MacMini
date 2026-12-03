"use client";

// Danh sách bệnh nhân → khung "Thông tin lượt khám": mỗi lần khách trả thuốc là một
// dòng, bấm ra phiếu in để xem lại cho nhanh (Tuyền 03/12/2026). Không có phiếu,
// hoặc tài khoản không có quyền xem kho thuốc → không vẽ gì.

import { Undo2 } from "lucide-react";
import { useEffect, useState } from "react";

import { inPhieuHoan } from "../pharmacy/inventory/KhachTraThuoc";
import { docKho, tienVnd } from "../pharmacy/inventory/gui-kho";

interface PhieuHoan {
  id: string;
  ma_phieu: string;
  tao_luc: string;
  da_hoan_tac: boolean;
  tong_tien: number;
  dong: unknown[];
}

const ngayGio = (iso: string) =>
  new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });

export default function PhieuHoanCuaKhach({ clinicPatientId }: { clinicPatientId: string }) {
  const [ds, setDs] = useState<PhieuHoan[]>([]);

  useEffect(() => {
    let bo = false;
    void docKho<{ items: PhieuHoan[] }>("khach-tra-phieu-cua-khach", {
      clinic_patient_id: clinicPatientId,
    }).then((kq) => {
      if (!bo && kq.ok) setDs(kq.data.items);
    });
    return () => {
      bo = true;
    };
  }, [clinicPatientId]);

  if (ds.length === 0) return null;
  return (
    <ul aria-label="Phiếu hoàn thuốc" className="space-y-1.5 py-3">
      {ds.map((p) => (
        <li key={p.id}>
          <button
            type="button"
            onClick={() => inPhieuHoan(p.id)}
            className="block w-full rounded-control border border-line px-3 py-2 text-left text-xs hover:bg-surface-muted"
          >
            <span className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 font-medium text-ink">
                <Undo2 aria-hidden size={13} className="text-brand-600" />
                Phiếu hoàn thuốc {p.ma_phieu}
              </span>
              {p.da_hoan_tac ? <span className="text-ink-muted">Đã hoàn tác</span> : null}
            </span>
            <span className="mt-1 block text-ink-muted">
              {ngayGio(p.tao_luc)} · {p.dong.length} thuốc · {tienVnd(p.tong_tien)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
