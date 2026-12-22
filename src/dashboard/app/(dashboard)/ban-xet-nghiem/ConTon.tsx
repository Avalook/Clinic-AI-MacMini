// (Client — chỉ `BanXetNghiem.tsx` dùng.) Tab "Còn tồn" của bàn XN — hình theo bản mẫu
// 05/11. Chỉ vẽ + lọc tại chỗ theo mã/cờ máy chủ trả (`con_ton`, `loc[].ton`, `so_ngay_cho`).

import { useState } from "react";

import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import ChipLoc from "@/components/ui/ChipLoc";

import Bang, { TD, TH } from "./BangXN";
import { homNayVN, ngayNgan, ngayVN, type Loc, type Viec } from "./kieu";

const nhanNgay = (d: string) => (d === homNayVN() ? "Hôm nay" : ngayNgan(d));

export default function ConTon({ viec, loc, onMo }: { viec: Viec[]; loc: Loc[]; onMo: (v: Viec) => void }) {
  const [ngay, setNgay] = useState("");
  const [tt, setTt] = useState("");
  const ton = viec.filter((v) => v.trang_thai.con_ton);
  const ngays = [...new Set(ton.map((v) => v.ngay_chi_dinh))].sort().reverse().slice(0, 7);
  const ds = ton
    .filter((v) => (!ngay || v.ngay_chi_dinh === ngay) && (!tt || v.trang_thai.ma === tt))
    .sort((a, b) => a.ngay_chi_dinh.localeCompare(b.ngay_chi_dinh));
  return (
    <section aria-label="Còn tồn" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-label font-semibold uppercase tracking-wide text-ink-muted">Ngày chỉ định</span>
        <ChipLoc nhan="Ngày chỉ định" chon={ngay} onChon={setNgay} muc={[{ ma: "", nhan: "Mọi ngày" }, ...ngays.map((d) => ({ ma: d, nhan: nhanNgay(d) }))]} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-label font-semibold uppercase tracking-wide text-ink-muted">Tình trạng</span>
        <ChipLoc nhan="Tình trạng" chon={tt} onChon={setTt} muc={[{ ma: "", nhan: "Tất cả" }, ...loc.filter((l) => l.ton).map((l) => ({ ma: l.ma, nhan: l.nhan }))]} />
      </div>
      <Bang
        rong={ds.length ? null : "Không còn xét nghiệm tồn theo bộ lọc này."}
        dau={
          <tr>
            <th className={TH}>Ngày</th>
            <th className={TH}>Khách</th>
            <th className={TH}>Xét nghiệm</th>
            <th className={TH}>Tình trạng</th>
            <th className={`${TH} text-right`}>Đã chờ</th>
            <th className={TH}>Hẹn trả</th>
            <th className={TH}>
              <span className="sr-only">Mở</span>
            </th>
          </tr>
        }
      >
        {ds.map((v) => (
          <tr key={v.order_id}>
            <td className={TD}>{ngayNgan(v.ngay_chi_dinh)}</td>
            <td className={`${TD} font-semibold`}>{v.ten_khach}</td>
            <td className={TD}>
              {v.ten_dich_vu} <span className="text-ink-muted">· {v.ten_doi_tac}</span>
            </td>
            <td className={TD}>
              <Chip tone={v.trang_thai.chip_mau}>{v.trang_thai.chip_nhan}</Chip>
            </td>
            <td className={`${TD} text-right tabular-nums`}>{v.so_ngay_cho ? `${v.so_ngay_cho} ngày` : "Hôm nay"}</td>
            <td className={TD}>{v.hen_tra_ngay ? ngayVN(v.hen_tra_ngay) : "—"}</td>
            <td className={TD}>
              <Button type="button" size="sm" variant="ghost" onClick={() => onMo(v)}>
                Mở
              </Button>
            </td>
          </tr>
        ))}
      </Bang>
    </section>
  );
}
