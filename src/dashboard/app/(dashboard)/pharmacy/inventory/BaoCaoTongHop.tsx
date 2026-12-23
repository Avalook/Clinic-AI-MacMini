"use client";

// Kho thuốc → nút BÁO CÁO TỔNG HỢP (Tuyền 08/12/2026): lọc ngày ở trên, ba ô Kho /
// Quầy / Tổng, bấm ô nào xem bảng ấy (theo lô: Tên thuốc · HSD · Lô · Số lượng).
// `GET /api/pharmacy/bao-cao-tong-hop?tu=&den=` → máy chủ tính mọi con số, nhãn cột
// và cờ `co_khac`; ở đây chỉ vẽ. Xuất Excel = nút chung của `XuatBangTrongVung`.

import { useEffect, useState } from "react";

import StatCard, { StatRow } from "@/components/ui/StatCard";
import ThanhNgay from "@/components/ui/ThanhNgay";
import { KHOANG_TOI_DA_NGAY, congNgay, ngayNgan, type Khoang } from "@/lib/thanh-ngay";
import { homNayVn } from "@/lib/validation";
import { TBL_DIV, TBL_HEAD, TBL_WRAP } from "../../form-ui";
import { soKho } from "./gui-kho";

type MaBang = "kho" | "quay" | "tong";
type MaSo = "dau" | "nhap" | "xuat" | "khac" | "cuoi";

interface DongLo {
  drug_catalog_id: string;
  ten: string;
  so_lo: string | null;
  han_dung: string | null;
  don_vi: string | null;
  dau: number;
  nhap: number;
  xuat: number;
  khac: number;
  cuoi: number;
}

interface Bang {
  ma: MaBang;
  ten: string;
  /** Cột đã sắp sẵn ở máy chủ (cột "Khác" chỉ có khi bảng có dòng khác 0). */
  cot: { ma: MaSo; nhan: string; goi_y: string | null }[];
  co_khac: boolean;
  dong: DongLo[];
}

interface KetQua {
  tu: string;
  den: string;
  bang: Bang[];
}

const ngayHan = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("vi-VN") : "—");

/** Dòng liền nhau cùng thuốc + đơn vị → gộp ô Tên thuốc (chỉ để vẽ). */
function soDongGop(dong: DongLo[], i: number): number {
  const khoa = (d: DongLo) => `${d.drug_catalog_id}|${d.don_vi ?? ""}`;
  if (i > 0 && khoa(dong[i - 1]) === khoa(dong[i])) return 0;
  let n = 1;
  while (i + n < dong.length && khoa(dong[i + n]) === khoa(dong[i])) n += 1;
  return n;
}

export default function BaoCaoTongHop({ onXemThe }: { onXemThe: (id: string) => void }) {
  const [homNay] = useState(homNayVn);
  const [khoang, setKhoang] = useState<Khoang>(() => ({ tu: homNay, den: homNay }));
  const [chon, setChon] = useState<MaBang>("kho");
  const hoi = `${khoang.tu}|${khoang.den}`;
  // Kết quả gắn với khoảng đã hỏi — đang tải = kết quả chưa phải của `hoi`.
  const [tra, setTra] = useState<{ hoi: string; kq: KetQua | null; loi: string | null } | null>(null);
  const dangTai = tra?.hoi !== hoi;
  const kq = tra?.kq ?? null;
  const loi = tra?.hoi === hoi ? tra.loi : null;

  useEffect(() => {
    const [tu, den] = hoi.split("|");
    let bo = false;
    fetch(`/api/pharmacy/bao-cao-tong-hop?${new URLSearchParams({ tu, den })}`, { cache: "no-store" })
      .then(async (r) => {
        const d = (await r.json().catch(() => null)) as (KetQua & { error?: string }) | null;
        if (bo) return;
        if (!r.ok || !d) setTra((cu) => ({ hoi, kq: cu?.kq ?? null, loi: d?.error ?? "Không đọc được báo cáo tổng hợp." }));
        else setTra({ hoi, kq: d, loi: null });
      })
      .catch(() => {
        if (!bo) setTra((cu) => ({ hoi, kq: cu?.kq ?? null, loi: "Mất kết nối — chưa đọc được báo cáo tổng hợp." }));
      });
    return () => {
      bo = true;
    };
  }, [hoi]);

  const bang = kq?.bang.find((b) => b.ma === chon) ?? null;
  const cot = bang?.cot ?? [];
  const dong = bang?.dong ?? [];

  return (
    <div className="flex flex-col gap-3">
      <ThanhNgay
        nhan="Khoảng ngày báo cáo"
        khoang={khoang}
        homNay={homNay}
        soNgaySau={0}
        dangTai={dangTai}
        // "Tất cả" = khoảng dài nhất máy chủ nhận (dài hơn máy chủ cũng tự cắt).
        onChon={(k) => setKhoang(k ?? { tu: congNgay(homNay, 1 - KHOANG_TOI_DA_NGAY), den: homNay })}
      />
      <StatRow>
        {(kq?.bang ?? []).map((b) => (
          <StatCard
            key={b.ma}
            label={`Bảng ${b.ten.toLowerCase()}`}
            value={`${b.dong.length} lô`}
            tone={b.ma === chon ? "brand" : "neutral"}
            active={b.ma === chon}
            onSelect={() => setChon(b.ma)}
          />
        ))}
      </StatRow>
      <p className="text-body text-ink-muted">
        {kq && bang ? `${bang.ten} · từ ${ngayNgan(kq.tu)} đến ${ngayNgan(kq.den)} · ${dong.length} lô` : ""}
      </p>
      {loi ? (
        <p role="alert" className="text-body text-danger">
          {loi}
        </p>
      ) : null}
      <div className={`${TBL_WRAP} overflow-x-auto`}>
        {/* Excel = đúng bảng đang xem (Tuyền 08/12): hai tầng tiêu đề + ô gộp, tên thuốc
            giữ (`data-excel-keep`), số ghi số thô (`data-excel-value`). */}
        <table
          aria-label={bang ? `Bảng ${bang.ten.toLowerCase()}` : "Báo cáo tổng hợp"}
          data-excel-ten={bang ? `Bảng ${bang.ten.toLowerCase()}` : undefined}
          className="w-full min-w-3xl text-left text-body"
        >
          <thead className={TBL_HEAD}>
            <tr>
              <th rowSpan={2} className="px-3 py-2 align-middle">Tên thuốc</th>
              <th rowSpan={2} className="px-3 py-2 align-middle">HSD</th>
              <th rowSpan={2} className="px-3 py-2 align-middle">Lô</th>
              <th colSpan={Math.max(cot.length, 1)} className="px-3 py-2 text-center">Số lượng</th>
            </tr>
            <tr>
              {cot.map((c) => (
                <th key={c.ma} title={c.goi_y ?? undefined} className="px-3 py-2 text-right">
                  {c.nhan}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className={TBL_DIV}>
            {dong.length === 0 ? (
              <tr>
                <td colSpan={cot.length + 3} className="px-3 py-6 text-center text-ink-muted">
                  {dangTai ? "Đang tính…" : "Chưa có lô thuốc nào trong khoảng này."}
                </td>
              </tr>
            ) : (
              dong.map((d, i) => {
                const gop = soDongGop(dong, i);
                return (
                  <tr key={`${d.drug_catalog_id}|${d.so_lo ?? ""}|${d.han_dung ?? ""}|${d.don_vi ?? ""}`}>
                    {gop > 0 ? (
                      <td rowSpan={gop} className="px-3 py-2 align-middle">
                        <button
                          type="button"
                          data-excel-keep
                          onClick={() => onXemThe(d.drug_catalog_id)}
                          className="text-left font-medium text-brand-700 hover:underline"
                        >
                          {d.ten}
                        </button>
                        {d.don_vi ? <span className="block text-meta text-ink-muted">{d.don_vi}</span> : null}
                      </td>
                    ) : null}
                    <td className="px-3 py-2 whitespace-nowrap text-ink-muted">{ngayHan(d.han_dung)}</td>
                    <td className="px-3 py-2 text-ink-muted">{d.so_lo ?? "—"}</td>
                    {cot.map((c) => (
                      <td
                        key={c.ma}
                        data-excel-value={d[c.ma]}
                        className={`px-3 py-2 text-right tabular-nums ${c.ma === "cuoi" ? "font-semibold text-ink" : "text-ink-muted"}`}
                      >
                        {soKho(d[c.ma])}
                      </td>
                    ))}
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
