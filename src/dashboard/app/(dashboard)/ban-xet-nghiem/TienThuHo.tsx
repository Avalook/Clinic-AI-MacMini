// (Client — chỉ `BanXetNghiem.tsx` dùng.) Tab "Tiền thu hộ": gộp theo tên xét nghiệm +
// đơn vị nhận mẫu, bấm một dòng để xem từng khách. Lọc theo ngày ghi nhận / ngày hoàn;
// mọi tổng do máy chủ tính.

import { useEffect, useState } from "react";

import ChipLoc from "@/components/ui/ChipLoc";
import ONhap from "@/components/ui/ONhap";
import StatCard from "@/components/ui/StatCard";

import Bang, { TD, TH } from "./BangXN";
import { CHUA_TAI, gioNgay, homNayVN, ngayVN, tien, type SoThuHo, type TheoXetNghiem } from "./kieu";

const SO = `${TD} text-right tabular-nums`;

const luiNgay = (soNgay: number) => {
  const d = new Date(`${homNayVN()}T00:00:00+07:00`);
  d.setDate(d.getDate() - soNgay);
  return d.toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" });
};

const cungNhom = (a: { ten: string | null; ten_doi_tac: string | null }, b: typeof a | null) =>
  !b || (a.ten === b.ten && a.ten_doi_tac === b.ten_doi_tac);

/** `doiTac` = ô lọc đối tác của bàn ("" = mọi đối tác) — máy chủ lọc + tính tổng. */
export default function TienThuHo({ doiTac }: { doiTac: string }) {
  const [tu, setTu] = useState(homNayVN);
  const [den, setDen] = useState(homNayVN);
  const [chon, setChon] = useState<TheoXetNghiem | null>(null);
  const [kq, setKq] = useState<{ q: string; so: SoThuHo | null } | null>(null);
  const q = new URLSearchParams({ tu, den, ...(doiTac ? { doi_tac: doiTac } : {}) }).toString();
  useEffect(() => {
    let huy = false;
    void fetch(`/api/xet-nghiem/ban/tien?${q}`, { cache: "no-store" })
      .then(async (r) => {
        const d = (await r.json().catch(() => null)) as SoThuHo | null;
        if (!huy) setKq({ q, so: r.ok ? d : null });
      })
      .catch(() => {
        if (!huy) setKq({ q, so: null });
      });
    return () => {
      huy = true;
    };
  }, [q]);
  // Số chỉ hiện dưới đúng bộ lọc đã hỏi.
  const ds = kq?.q === q ? kq.so : null;
  const loi = kq?.q === q && !kq.so;
  const dong = (ds?.dong ?? []).filter((d) => cungNhom(d, chon));
  const doiKy = (a: string, b: string) => {
    setTu(a);
    setDen(b);
    setChon(null);
  };
  const nhanh = [
    { ma: homNayVN(), nhan: "Hôm nay" },
    { ma: luiNgay(1), nhan: "Hôm qua" },
    { ma: luiNgay(6), nhan: "7 ngày qua" },
  ];
  const dangNhanh = nhanh.find((n, i) => n.ma === tu && den === (i === 1 ? tu : homNayVN()))?.ma ?? "";

  return (
    <section aria-label="Tiền thu hộ" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-label font-semibold uppercase tracking-wide text-ink-muted">Ngày ghi nhận</span>
        <ChipLoc nhan="Ngày ghi nhận" chon={dangNhanh} muc={nhanh}
          onChon={(d) => d && doiKy(d, d === nhanh[1].ma ? d : homNayVN())} />
        <ONhap type="date" aria-label="Từ ngày" value={tu} max={den} onChange={(e) => e.target.value && doiKy(e.target.value, den)} />
        <span className="text-meta text-ink-muted">đến</span>
        <ONhap type="date" aria-label="Đến ngày" value={den} min={tu} onChange={(e) => e.target.value && doiKy(tu, e.target.value)} />
      </div>
      <p className="text-meta text-ink-muted">Tiền khách trả cho đối tác — sổ riêng, không vào két hay doanh thu phòng khám.</p>
      {loi ? <p className="text-meta text-ink-muted">{CHUA_TAI}</p> : null}
      <div className="grid grid-cols-1 gap-3 overflow-hidden sm:grid-cols-3">
        {([["Tổng thu hộ", "so_tien"], ["Tiền mặt", "tien_mat"], ["Chuyển khoản", "chuyen_khoan"]] as const).map(([ten, k]) => (
          <div key={k} className="rounded-card border border-line">
            <StatCard label={ten} value={ds ? tien(ds.tong[k]) : "…"} />
          </div>
        ))}
      </div>

      <h3 className="text-emph font-semibold text-ink">Theo xét nghiệm</h3>
      <Bang
        rong={ds && ds.theo_xet_nghiem.length === 0 ? "Không có khoản nào trong khoảng này." : null}
        dau={
          <tr>
            <th className={TH}>Tên xét nghiệm</th>
            <th className={`${TH} text-right`}>Số lượng</th>
            <th className={TH}>Đơn vị nhận mẫu</th>
            <th className={`${TH} text-right`}>Chuyển khoản</th>
            <th className={`${TH} text-right`}>Tiền mặt</th>
            <th className={`${TH} text-right`}>Tổng</th>
          </tr>
        }
      >
        {(ds?.theo_xet_nghiem ?? []).map((n) => {
          const dangChon = chon !== null && cungNhom(n, chon);
          return (
            <tr key={`${n.ten}|${n.ten_doi_tac}`} className={dangChon ? "bg-surface-sunken" : ""}>
              <td className={TD}>
                <button type="button" aria-pressed={dangChon} onClick={() => setChon(dangChon ? null : n)}
                  className="min-h-10 text-left text-brand-700 underline-offset-2 hover:underline md:min-h-8">
                  {n.ten ?? "Không rõ tên"}
                </button>
              </td>
              <td className={SO}>{n.so_luong}</td>
              <td className={TD}>{n.ten_doi_tac ?? "—"}</td>
              <td className={SO}>{tien(n.chuyen_khoan)}</td>
              <td className={SO}>{tien(n.tien_mat)}</td>
              <td className={`${SO} font-semibold`}>{tien(n.so_tien)}</td>
            </tr>
          );
        })}
      </Bang>

      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-emph font-semibold text-ink">
          Từng khách{chon ? `: ${chon.ten ?? "không rõ tên"}${chon.ten_doi_tac ? `, ${chon.ten_doi_tac}` : ""}` : ""}
        </h3>
        {chon ? (
          <button type="button" onClick={() => setChon(null)} className="min-h-10 text-meta text-brand-700 underline-offset-2 hover:underline md:min-h-8">
            Xem tất cả
          </button>
        ) : null}
      </div>
      <Bang
        rong={ds && dong.length === 0 ? "Không có khoản nào trong khoảng này." : null}
        dau={
          <tr>
            <th className={TH}>STT</th>
            <th className={TH}>Ngày gửi mẫu</th>
            <th className={TH}>Họ tên</th>
            <th className={TH}>Năm sinh</th>
            <th className={TH}>Tên xét nghiệm</th>
            <th className={`${TH} text-right`}>Tổng tiền</th>
            <th className={`${TH} text-right`}>Chuyển khoản</th>
            <th className={`${TH} text-right`}>Tiền mặt</th>
            <th className={TH}>BS chỉ định</th>
            <th className={TH}>Đơn vị nhận mẫu</th>
            <th className={TH}>Ghi nhận</th>
          </tr>
        }
      >
        {dong.map((d, i) => (
          <tr key={`${d.loai}-${d.id}`}>
            <td className={`${TD} tabular-nums`}>{i + 1}</td>
            <td className={`${TD} tabular-nums`}>{d.gui_mau_luc ? ngayVN(d.gui_mau_luc) : "Chưa lấy mẫu"}</td>
            <td className={`${TD} font-semibold`}>
              {d.ten_khach} <span className="font-normal text-ink-muted">{d.ma_bn}</span>
              {d.sdt ? <span className="block font-normal tabular-nums text-ink-muted">{d.sdt}</span> : null}
            </td>
            <td className={`${TD} tabular-nums`}>{d.nam_sinh ?? "—"}</td>
            <td className={TD}>
              {d.ten}
              {d.loai === "HOAN" ? <span className="text-ink-muted"> · hoàn tiền</span> : null}
              {d.ma_giao_dich ? <span className="text-ink-muted"> · mã GD {d.ma_giao_dich}</span> : null}
            </td>
            <td className={SO}>{tien(d.so_tien)}</td>
            <td className={SO}>{d.chuyen_khoan ? tien(d.chuyen_khoan) : "—"}</td>
            <td className={SO}>{d.tien_mat ? tien(d.tien_mat) : "—"}</td>
            <td className={TD}>{d.bac_si ?? "—"}</td>
            <td className={TD}>{d.ten_doi_tac ?? "—"}</td>
            <td className={TD}>
              <span className="tabular-nums">{gioNgay(d.ghi_luc)}</span>
              <span className="block text-ink-muted">{d.nguoi}</span>
            </td>
          </tr>
        ))}
        {ds && dong.length > 0 ? (
          <tr className="bg-surface-muted font-semibold">
            <td className={TD} colSpan={5}>Tổng</td>
            <td className={SO}>{tien((chon ?? ds.tong).so_tien)}</td>
            <td className={SO}>{tien((chon ?? ds.tong).chuyen_khoan)}</td>
            <td className={SO}>{tien((chon ?? ds.tong).tien_mat)}</td>
            <td className={TD} colSpan={3} />
          </tr>
        ) : null}
      </Bang>
    </section>
  );
}
