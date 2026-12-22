"use client";

// Vận hành một ngày (mẫu "Thống kê cuối ngày"): trước ca, trong ca, từng bác sĩ, trả kết
// quả hôm trước. Máy chủ xếp hàng và đếm; bấm một con số mở đúng những khách của số ấy.

import { useEffect, useState, type ReactNode } from "react";

import ChipLoc from "@/components/ui/ChipLoc";
import HopChiTiet from "@/components/ui/HopChiTiet";
import NganGap from "@/components/ui/NganGap";
import ONhap from "@/components/ui/ONhap";

import { SoBam } from "../bao-cao-tai-chinh/BangSo";

type Hang = { ma: string; nhan: string; cap: number; giai_thich: string | null; so: Record<string, number> };
type BaoCao = {
  ngay: string; cot: { ma: string; ten: string }[];
  truoc_ca: Hang[]; trong_ca: Hang[]; theo_ca: Hang[]; tra_ket_qua: Hang[];
  ngay_kham_truoc: string | null;
  bac_si_ca: { ten: string; tong: number; ca: Record<string, number> }[];
  bac_si_dich_vu: { bac_si: string; dich_vu: string; chi_dinh: number; thuc_hien: number }[];
};
type Khach = { id: string; luc: string; loai: string | null; ten_khach: string | null; ma_bn: string | null; bac_si: string | null; ghi_chu: string | null };
type Mo = { hang: string; cot: string; tieuDe: string };

const VN = "Asia/Ho_Chi_Minh";
const homNay = () => new Date().toLocaleDateString("sv-SE", { timeZone: VN });
const congNgay = (ngay: string, n: number) => {
  const d = new Date(`${ngay}T12:00:00+07:00`);
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE", { timeZone: VN });
};
const ngayVN = (ngay: string) => new Date(`${ngay}T12:00:00+07:00`).toLocaleDateString("vi-VN", { timeZone: VN });
const gio = (luc: string) => new Date(luc).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", timeZone: VN });

const TH = "px-3 py-2 text-right text-meta font-medium text-ink-muted first:text-left";
const TD = "px-3 py-1 text-right tabular-nums first:text-left";
const LUI = ["", "pl-4", "pl-8", "pl-12"];

/** Đọc một đường; kết quả gắn với đúng đường đã hỏi nên số cũ không nằm dưới ngày mới. */
function useDoc<T>(url: string | null): { data: T | null; loi: boolean } {
  const [kq, setKq] = useState<{ url: string; data: T | null } | null>(null);
  useEffect(() => {
    if (!url) return;
    let huy = false;
    void fetch(url, { cache: "no-store" })
      .then(async r => (r.ok ? ((await r.json()) as T) : null))
      .catch(() => null)
      .then(data => { if (!huy) setKq({ url, data }); });
    return () => { huy = true; };
  }, [url]);
  const dung = kq?.url === url;
  return { data: dung ? kq.data : null, loi: dung && kq.data === null };
}

function Bang({ dau, children, nhan }: { dau: readonly string[]; children: ReactNode; nhan: string }) {
  return (
    <div className="overflow-x-auto">
      <table aria-label={nhan} className="w-full text-body text-ink">
        <thead className="border-b border-line"><tr>{dau.map(d => <th key={d} scope="col" className={TH}>{d}</th>)}</tr></thead>
        <tbody className="divide-y divide-hairline">{children}</tbody>
      </table>
    </div>
  );
}

function BangDem({ hang, cot, nhan, onMo }: {
  hang: Hang[]; cot: { ma: string; ten: string }[]; nhan: string; onMo: (m: Mo) => void;
}) {
  return (
    <Bang nhan={nhan} dau={[nhan, "Tổng", ...cot.map(c => c.ten)]}>
      {hang.map(h => (
        <tr key={h.ma} className={h.cap === 0 ? "font-semibold" : ""}>
          <td className={TD}>
            <span className={`block ${LUI[h.cap] ?? ""}`}>{h.nhan}
              {h.giai_thich ? <span className="block text-meta font-normal text-ink-muted">{h.giai_thich}</span> : null}
            </span>
          </td>
          {[{ ma: "tong", ten: "Tổng" }, ...cot].map(c => {
            const so = h.so[c.ma] ?? 0;
            const tieuDe = c.ma === "tong" ? h.nhan : `${h.nhan}, ${c.ten}`;
            return (
              <td key={c.ma} className={TD}>
                <SoBam nhan={tieuDe} o={{ so, chu: String(so), onBam: so > 0 ? () => onMo({ hang: h.ma, cot: c.ma === "tong" ? "" : c.ma, tieuDe }) : undefined }} />
              </td>
            );
          })}
        </tr>
      ))}
    </Bang>
  );
}

function HopKhach({ mo, q, onDong }: { mo: Mo; q: string; onDong: () => void }) {
  const { data, loi } = useDoc<Khach[]>(`/api/reports/van-hanh/khach?${q}&${new URLSearchParams({ hang: mo.hang, cot: mo.cot })}`);
  return (
    <HopChiTiet tieuDe={mo.tieuDe} onDong={onDong}>
      {loi ? <p className="text-body text-ink-muted">Chưa tải được danh sách. Đóng rồi mở lại sau ít phút.</p>
        : !data ? <p role="status" className="text-body text-ink-muted">Đang tải…</p> : (
        <ul className="divide-y divide-hairline">
          {data.map(k => (
            <li key={k.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2">
              <span><span className="font-semibold">{k.ten_khach ?? "Chưa có tên"}</span> <span className="text-ink-muted">{k.ma_bn}</span></span>
              <span className="text-meta text-ink-muted">
                {[gio(k.luc), k.loai, k.bac_si].filter(Boolean).join(" · ")}
              </span>
              {k.ghi_chu ? <span className="w-full text-meta text-ink-muted">{k.ghi_chu}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </HopChiTiet>
  );
}

function BangBacSi({ bc }: { bc: BaoCao }) {
  const ca = bc.theo_ca.map(h => ({ ma: h.ma.replace(/^ca_/, ""), ten: h.nhan }));
  return (
    <div className="space-y-4">
      <Bang nhan="Số khách theo bác sĩ" dau={["Bác sĩ", ...ca.map(c => c.ten), "Tổng"]}>
        {bc.bac_si_ca.map((b, i) => (
          <tr key={`${i}-${b.ten}`}>
            <td className={TD}>{b.ten}</td>
            {ca.map(c => <td key={c.ma} className={TD}>{b.ca[c.ma] ?? 0}</td>)}
            <td className={`${TD} font-semibold`}>{b.tong}</td>
          </tr>
        ))}
      </Bang>
      <Bang nhan="Dịch vụ theo bác sĩ" dau={["Bác sĩ, dịch vụ", "Chỉ định", "Thực hiện"]}>
        {bc.bac_si_dich_vu.map((d, i) => (
          <tr key={`${i}-${d.bac_si}-${d.dich_vu}`}>
            <td className={TD}>
              {bc.bac_si_dich_vu[i - 1]?.bac_si === d.bac_si ? null : <span className="block font-semibold">{d.bac_si}</span>}
              <span className="block pl-4">{d.dich_vu}</span>
            </td>
            <td className={`${TD} align-bottom`}>{d.chi_dinh}</td>
            <td className={`${TD} align-bottom`}>{d.thuc_hien}</td>
          </tr>
        ))}
      </Bang>
    </div>
  );
}

export default function VanHanhNgay({ coSo }: { coSo: string | null }) {
  const [ngay, setNgay] = useState(homNay);
  const [kieu, setKieu] = useState("tong");
  const [mo, setMo] = useState<Mo | null>(null);
  const q = new URLSearchParams({ ngay, ...(coSo ? { co_so: coSo } : {}) }).toString();
  const { data: bc, loi } = useDoc<BaoCao>(`/api/reports/van-hanh?${q}`);
  const cot = kieu === "chi-tiet" ? (bc?.cot ?? []) : [];
  const nhanh = [
    { ma: congNgay(homNay(), -1), nhan: "Hôm qua" }, { ma: homNay(), nhan: "Hôm nay" }, { ma: congNgay(homNay(), 1), nhan: "Ngày mai" },
  ];
  return (
    <section aria-label="Vận hành trong ngày" className="space-y-3 rounded-card border border-line bg-surface p-4 shadow-card">
      <h2 className="font-semibold text-ink">Vận hành ngày {ngayVN(ngay)}</h2>
      <div className="flex flex-wrap items-center gap-2 print:hidden">
        <ChipLoc nhan="Ngày xem" chon={ngay} onChon={d => d && setNgay(d)} muc={nhanh} />
        <ONhap type="date" aria-label="Chọn ngày xem" value={ngay} onChange={e => e.target.value && setNgay(e.target.value)} />
        <ChipLoc nhan="Cách xem" chon={kieu} onChon={setKieu} muc={[{ ma: "tong", nhan: "Tổng quan" }, { ma: "chi-tiet", nhan: "Theo mặt bệnh" }]} />
      </div>
      {loi ? <p className="text-body text-ink-muted">Chưa tải được số liệu vận hành. Chọn lại ngày để thử lại.</p>
        : !bc ? <p role="status" className="text-body text-ink-muted">Đang tải số liệu…</p> : (
        <div className="space-y-3">
          <NganGap co="the" moSan tieuDe="Trước ca: lịch hẹn">
            <BangDem hang={bc.truoc_ca} cot={cot} nhan="Lịch hẹn" onMo={setMo} />
          </NganGap>
          <NganGap co="the" moSan tieuDe="Trong ca: khách đến khám">
            <BangDem hang={bc.trong_ca} cot={cot} nhan="Khách" onMo={setMo} />
            <BangDem hang={bc.theo_ca} cot={cot} nhan="Khách đã đến theo ca" onMo={setMo} />
          </NganGap>
          <NganGap co="the" moSan tieuDe="Từng bác sĩ">
            {bc.bac_si_ca.length || bc.bac_si_dich_vu.length ? <BangBacSi bc={bc} />
              : <p className="text-body text-ink-muted">Ngày này chưa có khách đến khám.</p>}
          </NganGap>
          <NganGap co="the" moSan tieuDe={bc.ngay_kham_truoc ? `Trả kết quả xét nghiệm của khách khám ngày ${ngayVN(bc.ngay_kham_truoc)}` : "Trả kết quả xét nghiệm"}>
            {bc.ngay_kham_truoc ? <BangDem hang={bc.tra_ket_qua} cot={cot} nhan="Khách xét nghiệm" onMo={setMo} />
              : <p className="text-body text-ink-muted">Chưa có ngày khám nào trước ngày này.</p>}
          </NganGap>
        </div>
      )}
      {mo ? <HopKhach mo={mo} q={q} onDong={() => setMo(null)} /> : null}
    </section>
  );
}
