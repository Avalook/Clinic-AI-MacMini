"use client";

// Danh sách phiếu khách trả (HT-) ở QUẦY → tab Khách trả thuốc. Phiếu HT- hoàn tác
// được: bắt lý do; máy chủ chặn nếu thuốc khách trả đã bán bớt (câu tiếng Việt hiện
// tại chỗ).

import { Plus, Printer } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import BangChiXuat, { soThoExcel } from "@/components/ui/BangChiXuat";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import XacNhanTaiCho from "@/components/ui/XacNhanTaiCho";
import { INPUT, TBL_DIV, TBL_HEAD, TBL_WRAP } from "../../form-ui";
import { docKho, guiKho, soKho, tienVnd } from "./gui-kho";
import { HopKhachTra, inPhieuHoan } from "./KhachTraThuoc";

interface PhieuHoan {
  id: string;
  ma_phieu: string;
  tao_luc: string;
  noi_ve: "QUAY" | "KHO" | null;
  hoan_tac_cua: string | null;
  nguoi_tao: string | null;
  khach: string | null;
  sdt: string | null;
  da_hoan_tac: boolean;
  tong_tien: number;
  dong: { drug_return_id: string; ten: string | null; lo: string; don_vi: string | null; so_luong: string | number }[];
}

const gio = (iso: string) =>
  new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

/** Tab QUẦY → Khách trả thuốc: nút mở hộp ghi phiếu + danh sách phiếu đã lưu. */
export default function PhieuKhachTra({ ghiDuoc }: { ghiDuoc: boolean }) {
  const router = useRouter();
  const [mo, setMo] = useState(false);
  const [ds, setDs] = useState<PhieuHoan[] | null>(null);
  const [loi, setLoi] = useState<string | null>(null);
  const [hoi, setHoi] = useState<string | null>(null);
  const [lyDo, setLyDo] = useState("");
  const [dang, setDang] = useState(false);
  const [lanDoc, setLanDoc] = useState(0);
  const dongHop = useCallback(() => setMo(false), []);
  const daGhi = useCallback(() => setLanDoc((n) => n + 1), []);

  useEffect(() => {
    let bo = false;
    void docKho<{ items: PhieuHoan[] }>("khach-tra-phieu", {}).then((kq) => {
      if (bo) return;
      if (kq.ok) {
        setDs(kq.data.items);
        setLoi(null);
      } else setLoi(kq.loi);
    });
    return () => {
      bo = true;
    };
  }, [lanDoc]);

  const hoanTac = async (id: string) => {
    setDang(true);
    setLoi(null);
    const kq = await guiKho("khach-tra-hoan-tac", { phieu_id: id, ly_do: lyDo }, crypto.randomUUID());
    setDang(false);
    if (!kq.ok) {
      setLoi(kq.loi);
      return;
    }
    setHoi(null);
    setLyDo("");
    setLanDoc((n) => n + 1);
    router.refresh();
  };

  return (
    <section aria-label="Phiếu khách trả thuốc đã lưu" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-title text-ink">Phiếu khách trả đã lưu</h3>
        {ghiDuoc ? (
          <Button type="button" variant="primary" onClick={() => setMo(true)}>
            <Plus aria-hidden className="size-4" />
            Khách trả thuốc
          </Button>
        ) : null}
      </div>
      {mo ? <HopKhachTra onDong={dongHop} onDaGhi={daGhi} /> : null}
      {loi ? (
        <p role="alert" className="text-body text-danger">
          {loi}
        </p>
      ) : null}
      <BangChiXuat
        ten="Phiếu khách trả thuốc"
        cot={["Mã phiếu", "Về", "Lúc", "Khách", "SĐT", "Tiền trả lại", "Người lập", "Trạng thái",
          "Thuốc", "Mã lô", "Số lượng", "Đơn vị"]}
        nhom={(ds ?? []).map((p) => ({
          chung: [p.ma_phieu, p.noi_ve === "KHO" ? "Kho" : p.noi_ve === "QUAY" ? "Quầy" : "", gio(p.tao_luc),
            p.khach, p.sdt, soThoExcel(p.tong_tien), p.nguoi_tao,
            p.hoan_tac_cua ? "Phiếu hoàn tác" : p.da_hoan_tac ? "Đã hoàn tác" : ""],
          con: p.dong.map((d) => [d.ten, d.lo, soThoExcel(d.so_luong), d.don_vi]),
        }))}
      />
      <div className={`${TBL_WRAP} overflow-x-auto`}>
        <table data-excel-ignore className="w-full min-w-2xl text-left text-body">
          <thead className={TBL_HEAD}>
            <tr>
              <th className="px-3 py-2">Mã phiếu</th>
              <th className="px-3 py-2">Lúc</th>
              <th className="px-3 py-2">Khách</th>
              <th className="px-3 py-2">Thuốc trả</th>
              <th className="px-3 py-2 text-right">Tiền trả lại</th>
              <th className="px-3 py-2">Người lập</th>
              <th className="px-3 py-2" />
            </tr>
          </thead>
          <tbody className={TBL_DIV}>
            {ds === null || ds.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-3 py-6 text-center text-ink-muted">
                  {ds === null ? (loi ? "—" : "Đang đọc…") : "Chưa có phiếu khách trả nào."}
                </td>
              </tr>
            ) : (
              ds.map((p) => (
                <tr key={p.id} className="align-top">
                  <td className="px-3 py-2 font-medium text-ink">
                    {p.ma_phieu}
                    {p.noi_ve ? (
                      <span className="block text-meta text-ink-muted">về {p.noi_ve === "KHO" ? "kho" : "quầy"}</span>
                    ) : null}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 text-ink-muted">{gio(p.tao_luc)}</td>
                  <td className="px-3 py-2">
                    {p.khach ?? "—"}
                    {p.sdt ? <span className="block text-meta text-ink-muted">{p.sdt}</span> : null}
                  </td>
                  <td className="px-3 py-2">
                    <ul className="space-y-0.5 text-meta">
                      {p.dong.map((d) => (
                        <li key={d.drug_return_id}>
                          <span className="font-medium">{d.ten}</span> · lô {d.lo} · {soKho(d.so_luong)}{" "}
                          {d.don_vi ?? ""}
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">{tienVnd(p.tong_tien)}</td>
                  <td className="px-3 py-2 text-ink-muted">{p.nguoi_tao ?? "—"}</td>
                  <td className="space-y-1 px-3 py-2 text-right">
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      aria-label={`In phiếu ${p.ma_phieu}`}
                      title="In phiếu hoàn thuốc"
                      onClick={() => inPhieuHoan(p.id)}
                    >
                      <Printer aria-hidden className="size-4" />
                    </Button>
                    {ghiDuoc && !p.hoan_tac_cua && !p.da_hoan_tac ? (
                      hoi === p.id ? (
                        <XacNhanTaiCho
                          cau="Hoàn tác phiếu này? Thuốc rút khỏi lô, tiền trả lại ghi âm."
                          nhanDongY="Hoàn tác"
                          dangGui={dang}
                          choDongY={lyDo.trim().length >= 3}
                          onDongY={() => void hoanTac(p.id)}
                          onThoi={() => {
                            setHoi(null);
                            setLyDo("");
                          }}
                        >
                          <input
                            aria-label="Lý do hoàn tác"
                            placeholder="Lý do (bắt buộc)"
                            value={lyDo}
                            onChange={(e) => setLyDo(e.target.value)}
                            className={INPUT}
                          />
                        </XacNhanTaiCho>
                      ) : (
                        <Button type="button" size="sm" variant="ghost" onClick={() => setHoi(p.id)}>
                          Hoàn tác
                        </Button>
                      )
                    ) : null}
                    {p.hoan_tac_cua ? <Chip tone="warning">Phiếu hoàn tác</Chip> : null}
                    {p.da_hoan_tac ? <Chip tone="neutral">Đã hoàn tác</Chip> : null}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
