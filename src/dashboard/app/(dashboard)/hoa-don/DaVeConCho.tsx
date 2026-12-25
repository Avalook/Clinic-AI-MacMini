"use client";

// "DỊCH VỤ ĐÃ VỀ CÒN CHỜ" ở tab Việc còn tồn (tài chính chặng 5, Q4 — Tuyền chốt
// 22/12/2026). Dịch vụ khách ĐÃ TRẢ TIỀN, đã về mà chưa làm xong. Ba nút mỗi dòng:
//   [Đã làm (quên bấm)] → sang màn phòng; phòng tự bấm Bắt đầu → Xong. Phòng không
//                         còn thấy khách thì hiện câu vì sao, không hiện nút.
//   [Làm đợt sau]       → ghi hẹn (không đổi tiền); dòng sang nhóm "Đã hẹn", có [Bỏ hẹn].
//   [Khách không làm]   → bỏ chỉ định (lệnh có sẵn), tiền tự vào ví khách; [Hoàn tác].
// Danh sách, số tiền, ai bấm được: máy chủ tính (`/api/tai-chinh/da-ve-con-cho`).

import { useEffect, useState } from "react";
import Link from "next/link";

import Button, { buttonClass } from "@/components/ui/Button";
import ONhap from "@/components/ui/ONhap";
import XacNhanTaiCho from "@/components/ui/XacNhanTaiCho";
import { loiDocDuoc } from "@/lib/loi-doc-duoc";

import { guiThaoTac } from "../_lam-viec/api";
import { useNgheBang } from "../dung-nghe-bang";
import { daTon, ngayGio, tien } from "./types";

/** Bảng quyết định danh sách — đều có trigger `trg_notify_*`. */
const BANG_NGHE = ["hen_lam_dot_sau", "service_order", "visit", "payment_cycle"] as const;

type Dong = {
  order_id: string;
  ten: string | null;
  ma_bn: string | null;
  ten_dv: string | null;
  so_tien: number;
  luc: string | null;
  phong: string | null;
  dang_lam: boolean;
  /** null: phòng không còn thấy khách → hiện `ly_do_khong_bam` thay cho nút. */
  phong_href: string | null;
  ly_do_khong_bam: string | null;
  dau_ket_qua: string | null;
  hen_id: string | null;
  hen_luc: string | null;
  hen_ghi_chu: string | null;
  co_the_hen: boolean;
  co_the_bo_hen: boolean;
  co_the_bo: boolean;
};
type DanhSach = { duoc_xem: boolean; co_quyen: boolean; tong: number; dong: Dong[]; da_hen: Dong[] };
type DangMo = { id: string; viec: "hen" | "bo" };
type VuaBo = { ten: string; vaoVi: number; buNo: number; soSuaId: string | null };

async function guiJson(url: string, body: unknown): Promise<string | null> {
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (r.ok) return null;
    return loiDocDuoc(await r.json().catch(() => null), `Chưa ghi được (HTTP ${r.status}).`);
  } catch {
    return "Mất kết nối — chưa ghi được.";
  }
}

export default function DaVeConCho({ coSo }: { coSo: string }) {
  const [ds, setDs] = useState<DanhSach | null>(null);
  const [loi, setLoi] = useState<string | null>(null);
  const [mo, setMo] = useState<DangMo | null>(null);
  const [chu, setChu] = useState("");
  const [dang, setDang] = useState(false);
  const [vuaBo, setVuaBo] = useState<VuaBo | null>(null);
  const [xemHen, setXemHen] = useState(false);
  const [lan, setLan] = useState(0);

  useEffect(() => {
    let bo = false;
    fetch(`/api/tai-chinh/da-ve-con-cho${coSo ? `?co_so=${encodeURIComponent(coSo)}` : ""}`)
      .then(async (r) => {
        const d = (await r.json().catch(() => null)) as DanhSach | null;
        if (bo) return;
        if (!r.ok || !d) {
          setLoi(loiDocDuoc(d, `Chưa tải được (HTTP ${r.status}).`));
        } else {
          setDs(d);
          setLoi(null);
        }
      })
      .catch(() => {
        if (!bo) setLoi("Mất kết nối — chưa tải được.");
      });
    return () => {
      bo = true;
    };
  }, [coSo, lan]);

  // Máy khác hẹn / bỏ hẹn / bỏ chỉ định / thu tiền → danh sách tự mới.
  useNgheBang(BANG_NGHE, () => setLan((x) => x + 1));

  async function chay(viec: () => Promise<string | null>) {
    setDang(true);
    const l = await viec();
    setDang(false);
    if (l) return setLoi(l);
    setMo(null);
    setChu("");
    setLan((x) => x + 1);
  }

  const hen = (d: Dong) =>
    chay(() => guiJson("/api/tai-chinh/hen-lam-dot-sau", { order_id: d.order_id, ghi_chu: chu.trim() || null }));
  const boHen = (d: Dong) =>
    chay(() => guiJson(`/api/tai-chinh/hen-lam-dot-sau/${encodeURIComponent(d.hen_id ?? "")}/bo`, { ly_do: "Bỏ hẹn ở Việc tồn" }));
  const khongLam = (d: Dong) =>
    chay(async () => {
      const r = await guiThaoTac("huy-chi-dinh", d.order_id, { ly_do: chu.trim(), xac_nhan: true });
      if (!r.ok) return r.loi;
      const id = r.data.so_sua_id;
      setVuaBo({ ten: d.ten_dv ?? "dịch vụ", vaoVi: Number(r.data.tien_thua ?? 0), buNo: Number(r.data.bu_no ?? 0), soSuaId: typeof id === "string" ? id : null });
      return null;
    });
  const hoanTac = (id: string) =>
    chay(async () => {
      const r = await guiThaoTac("hoan-tac-bo-chi-dinh", id, { ly_do: "Bấm nhầm ở Việc tồn" });
      if (!r.ok) return r.loi;
      setVuaBo(null);
      return null;
    });

  // Hàm vẽ, KHÔNG phải component: component khai trong component bị dựng lại mỗi
  // lần gõ → ô nhập mất con trỏ.
  function hang(d: Dong) {
    const dangMo = mo?.id === d.order_id ? mo.viec : null;
    return (
      <li key={d.order_id} className="space-y-2 py-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <b>{d.ten_dv ?? "—"}</b> <span className="tabular-nums text-ink-muted">· {tien(d.so_tien)}</span>
            {d.dau_ket_qua ? <span className="font-semibold text-ink"> · {d.dau_ket_qua}</span> : null}
            <span className="block text-meta text-ink-muted">
              {d.ten ?? "—"} ({d.ma_bn ?? "—"}) · về {ngayGio(d.luc)} · {daTon(d.luc)}
              {d.phong ? ` · ${d.phong}` : ""}
              {d.dang_lam ? " · đang làm dở ở phòng" : ""}
            </span>
            {d.hen_id ? (
              <span className="block text-meta text-ink-muted">
                Đã hẹn {ngayGio(d.hen_luc)}{d.hen_ghi_chu ? ` — ${d.hen_ghi_chu}` : ""}
              </span>
            ) : d.ly_do_khong_bam ? (
              <span className="block text-meta text-ink-muted">{d.ly_do_khong_bam}</span>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-2">
            {d.phong_href && !d.hen_id ? (
              <Link href={d.phong_href} className={buttonClass("secondary", "sm")}>Đã làm (quên bấm)</Link>
            ) : null}
            {d.co_the_hen ? (
              <Button type="button" size="sm" variant="secondary" disabled={dang} onClick={() => (setMo({ id: d.order_id, viec: "hen" }), setChu(""))}>
                Làm đợt sau
              </Button>
            ) : null}
            {d.co_the_bo_hen ? (
              <Button type="button" size="sm" variant="secondary" disabled={dang} onClick={() => void boHen(d)}>
                Bỏ hẹn
              </Button>
            ) : null}
            {d.co_the_bo ? (
              <Button type="button" size="sm" variant="ghost" disabled={dang} onClick={() => (setMo({ id: d.order_id, viec: "bo" }), setChu(""))}>
                Khách không làm
              </Button>
            ) : null}
          </div>
        </div>
        {dangMo ? (
          <XacNhanTaiCho
            cau={
              dangMo === "hen"
                ? "Ghi đã hẹn khách làm đợt sau. Tiền vẫn giữ cho khách; khách quay lại thì bàn khám bấm Làm hôm nay."
                : `${d.dau_ket_qua ? `Dịch vụ này ${d.dau_ket_qua}. ` : ""}${tien(d.so_tien)} trừ phần khách còn thiếu của lượt này (nếu có), còn lại vào ví khách (buổi liệu trình thì giữ trong gói). Hoàn tác được ngay sau bước này.`
            }
            nhanDongY={dangMo === "hen" ? "Ghi làm đợt sau" : "Ghi khách không làm"}
            onDongY={() => void (dangMo === "hen" ? hen(d) : khongLam(d))}
            onThoi={() => setMo(null)}
            dangGui={dang}
            choDongY={dangMo === "hen" || chu.trim().length > 0}
          >
            <ONhap
              id={`da-ve-con-cho-${d.order_id}`}
              className="w-full"
              placeholder={dangMo === "hen" ? "Ghi chú (không bắt buộc) — vd hẹn tuần sau" : "Lý do (bắt buộc) — vd khách đổi ý"}
              value={chu}
              maxLength={500}
              onChange={(e) => setChu(e.target.value)}
            />
          </XacNhanTaiCho>
        ) : null}
      </li>
    );
  }

  if (ds ? !ds.duoc_xem : !loi) return null;
  return (
    <section id="da-ve-con-cho" className="space-y-2 rounded-card bg-surface p-4 ring-1 ring-hairline">
      <h3 className="text-body font-semibold text-ink">
        Dịch vụ đã về còn chờ
        {ds ? <span className="ml-2 font-normal tabular-nums text-ink-muted">{ds.dong.length} dịch vụ · {tien(ds.tong)}</span> : null}
      </h3>
      <p className="text-meta text-ink-muted">Khách đã trả tiền, đã về, mà dịch vụ chưa làm xong.</p>
      {loi ? <p className="text-meta text-danger">{loi}</p> : null}
      {ds && !ds.co_quyen && ds.dong.length > 0 ? (
        <p className="text-meta text-ink-muted">Bạn chưa có quyền thu tiền dịch vụ nên chỉ xem được.</p>
      ) : null}
      {vuaBo ? (
        <div className="flex flex-wrap items-center gap-2 rounded-control bg-success-bg p-3 text-body">
          <span>Đã ghi khách không làm “{vuaBo.ten}”. {vuaBo.buNo > 0 ? `${tien(vuaBo.buNo)} đã trừ vào khoản khách còn thiếu của lượt này. ` : ""}{vuaBo.vaoVi > 0 ? `${tien(vuaBo.vaoVi)} đã vào ví khách.` : ""}</span>
          {vuaBo.soSuaId ? (
            <Button type="button" size="sm" variant="secondary" disabled={dang} onClick={() => void hoanTac(vuaBo.soSuaId ?? "")}>Hoàn tác</Button>
          ) : null}
          <Button type="button" size="sm" variant="ghost" onClick={() => setVuaBo(null)}>Đóng</Button>
        </div>
      ) : null}
      {ds && ds.dong.length === 0 ? <p className="text-meta text-ink-muted">Không còn dịch vụ nào đang chờ.</p> : null}
      <ul className="divide-y divide-hairline">{ds?.dong.map(hang)}</ul>
      {ds?.da_hen.length ? (
        <div>
          <Button type="button" size="sm" variant="ghost" onClick={() => setXemHen((x) => !x)}>
            {xemHen ? "Ẩn" : "Xem"} {ds.da_hen.length} dịch vụ đã hẹn làm đợt sau
          </Button>
          {xemHen ? <ul className="divide-y divide-hairline">{ds.da_hen.map(hang)}</ul> : null}
        </div>
      ) : null}
    </section>
  );
}
