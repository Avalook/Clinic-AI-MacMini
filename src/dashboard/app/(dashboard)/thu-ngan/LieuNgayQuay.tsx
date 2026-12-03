"use client";

// Liều dùng (1 ngày) × Số ngày của dòng BÁC SĨ KÊ ở khung chỉnh đơn quầy (Tuyền 03/12:
// "bê nguyên màn đó cho thu ngân"). Cùng hai ô như bàn khám; số lượng do MÁY CHỦ tính
// bằng cùng phép với bàn khám (`thuoc/lieu_quay`) — màn chỉ gửi chữ đã gõ. Gửi khi rời
// ô / Enter, chỉ khi chữ khác số đang lưu. Gõ thẳng Số lượng thì máy chủ bỏ liều.
// Bấm thật 03/12: gõ Liều rồi sang Số ngày ngay — lần lưu Liều nạp lại đơn; ô không
// được khoá trong lúc lưu và chữ đang gõ phải SỐNG QUA lần nạp lại (bỏ khi máy chủ
// đã có đúng chữ đó), không thì Số ngày vừa gõ mất.

import { useState } from "react";

import { INPUT } from "../form-ui";

export interface DongLieu {
  id: string;
  ten: string;
  lieu_ngay?: string | null;
  so_ngay?: number | null;
  /** Đơn vị liều máy chủ tính theo ("viên"; danh mục chưa khai viên/hộp thì "hộp"). */
  don_vi_lieu?: string | null;
  /** "2 viên × 30 ngày = 60 viên → 1 hộp (1 hộp = 60 viên)" — máy chủ ghép sẵn. */
  so_luong_cach_tinh?: string | null;
}

type O = "lieu" | "ngay";

export default function LieuNgayQuay({
  d,
  khoa,
  onLuu,
}: {
  d: DongLieu;
  khoa: boolean;
  onLuu: (lieu: string, ngay: string) => Promise<void>;
}) {
  const goc: Record<O, string> = {
    lieu: d.lieu_ngay ?? "",
    ngay: d.so_ngay != null ? String(d.so_ngay) : "",
  };
  const [nhap, setNhap] = useState<Partial<Record<O, string>>>({});
  const o = (k: O) => nhap[k] ?? goc[k];
  const gui = async () => {
    const lieu = o("lieu").trim();
    const ngay = o("ngay").trim();
    if (lieu === goc.lieu && ngay === goc.ngay) return;
    await onLuu(lieu, ngay);
    // Máy chủ đã nạp lại: bỏ nháp đã gửi; ô gõ tiếp trong lúc lưu thì giữ.
    setNhap((n) => {
      const con = { ...n };
      if (con.lieu?.trim() === lieu) delete con.lieu;
      if (con.ngay?.trim() === ngay) delete con.ngay;
      return con;
    });
  };
  const oSo = (k: O, nhan: string, w: string, kieu: "decimal" | "numeric") => (
    <label className="flex items-center gap-2 text-meta text-ink-muted">
      {nhan}
      <input
        inputMode={kieu}
        value={o(k)}
        disabled={khoa}
        onChange={(e) => setNhap((n) => ({ ...n, [k]: e.target.value }))}
        onKeyDown={(e) => {
          if (e.key === "Enter") void gui();
        }}
        onBlur={() => void gui()}
        className={`${INPUT} ${w}`}
        aria-label={`${nhan} ${d.ten}`}
      />
    </label>
  );
  return (
    <>
      {oSo("lieu", `Liều dùng (${d.don_vi_lieu || "số thuốc"}/ngày)`, "w-20", "decimal")}
      {oSo("ngay", "Số ngày", "w-16", "numeric")}
      {/* Câu của số ĐÃ LƯU; đang gõ dở thì ẩn (câu cũ không còn đúng). */}
      {d.so_luong_cach_tinh && Object.keys(nhap).length === 0 ? (
        <span className="basis-full text-meta text-ink-muted">{d.so_luong_cach_tinh}</span>
      ) : null}
    </>
  );
}
