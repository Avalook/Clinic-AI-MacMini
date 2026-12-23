"use client";

// Kết quả của [Khách không làm dịch vụ này]: tiền đã đi đâu, kèm [Hoàn cho khách] và
// [Hoàn tác]. Nằm ở đầu màn quầy, KHÔNG nằm trong thẻ khách: bỏ xong thì khách có thể
// rời danh sách ngay, để trong thẻ thì nút Hoàn tác biến mất theo.

import { useState } from "react";

import Button from "@/components/ui/Button";
import { tien } from "@/lib/hinh-thuc-thu";

import NutHoanTienThua from "../_lam-viec/NutHoanTienThua";
import { guiThaoTac } from "../_lam-viec/api";

export type KetQuaBo = {
  visitId: string;
  khach: string | null;
  ten: string;
  vaoVi: number;
  /** Máy chủ: nút Hoàn sẽ hoàn bao nhiêu, theo hình thức — gồm cả tiền thừa cũ của lượt. */
  hoanDuoc: Record<string, number>;
  dangThua: number;
  buNo: number;
  giu: number;
  soSuaId: string | null;
  lyDoKhong: string | null;
};

export default function KetQuaKhongLam({ kq, onXong }: { kq: KetQuaBo; onXong: () => void }) {
  const [dang, setDang] = useState(false);
  const [loi, setLoi] = useState<string | null>(null);
  const hoanDuoc = Object.values(kq.hoanDuoc).reduce((a, b) => a + b, 0);

  async function hoanTac() {
    if (!kq.soSuaId) return;
    setDang(true);
    setLoi(null);
    const r = await guiThaoTac("hoan-tac-bo-chi-dinh", kq.soSuaId, { ly_do: "Bấm nhầm ở quầy" });
    setDang(false);
    if (!r.ok) return setLoi(r.loi);
    onXong();
  }

  return (
    <div role="status" className="space-y-2 rounded-card bg-success-bg p-3">
      <p className="text-body text-ink">
        {kq.khach ? <b>{kq.khach}: </b> : null}đã ghi khách không làm “{kq.ten}”.{" "}
        {kq.buNo > 0 ? `${tien(kq.buNo)} đã trừ vào khoản khách còn thiếu của lượt này. ` : ""}
        {kq.vaoVi > 0 ? `${tien(kq.vaoVi)} đã vào ví khách. ` : ""}
        {kq.giu > 0 ? `${tien(kq.giu)} giữ lại trong liệu trình. ` : ""}
      </p>
      {loi ? (
        <p role="alert" className="text-meta text-danger">
          {loi}
        </p>
      ) : null}
      <div className="flex flex-wrap items-start gap-2">
        {hoanDuoc > 0 ? (
          <NutHoanTienThua
            visitId={kq.visitId}
            tong={hoanDuoc}
            dangThua={kq.dangThua}
            theoHinhThuc={kq.hoanDuoc}
            nhan="Hoàn cho khách"
            lyDoKhong={kq.lyDoKhong}
            onDoi={onXong}
          />
        ) : null}
        {kq.soSuaId ? (
          <Button type="button" size="sm" variant="secondary" disabled={dang} onClick={() => void hoanTac()}>
            Hoàn tác
          </Button>
        ) : null}
        <Button type="button" size="sm" variant="ghost" onClick={onXong}>
          {kq.vaoVi > 0 ? "Để trong ví" : "Đóng"}
        </Button>
      </div>
    </div>
  );
}
