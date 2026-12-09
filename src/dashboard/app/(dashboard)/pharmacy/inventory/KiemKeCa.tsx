"use client";

// Kiểm kê ở QUẦY (G6 14/10/2026; 08/12 gộp đầu / cuối ca thành LẦN kiểm kê). Tuyền 08/12:
// [Kiểm kê] bao nhiêu lần cũng được (từ lần 2 có lý do) · [★ Chốt lần này] — lần chốt
// sau cùng là ★, số báo cáo. Đếm tồn THẬT trên kệ quầy — kể cả thuốc đã thu tiền mà chưa
// giao; dòng lệch bắt lý do riêng. Mọi luật ở máy chủ — màn chỉ gửi lệnh và hiện câu trả lời;
// KHÔNG hiện sổ trước khi đếm xong (đếm mù), bấm Chốt mới hiện dòng lệch để ghi lý do.
// Giờ gõ từng ô gửi kèm số: giao thuốc sau lúc đếm không bị tính là lệch.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import ChipLoc from "@/components/ui/ChipLoc";
import XacNhanTaiCho from "@/components/ui/XacNhanTaiCho";
import { INPUT, TBL_HEAD, TBL_WRAP } from "../../form-ui";
import ChanPhieuChot from "./ChanPhieuChot";
import DanhSachLan, { gioVn, tenPhieu } from "./DanhSachLan";
import DauCuoiNgay, { mauChep, ngayVn, tenNguon } from "./DauCuoiNgay";
import DongLechChot from "./DongLechChot";
import HoiLyDoLan from "./HoiLyDoLan";
import type { InvBatch } from "./InventoryBoard";
import { dongCuaPhieu, hanNgan, khoaDong, locDong, soCuaDong, soDaNhap, trangDem } from "./dong-kiem-ca";
import { soKho } from "./gui-kho";
import { DAU_NHOM, O_TEN } from "./nhom-thuoc";
import { dongCanGui, type ManDem } from "./gui-dem";
import { ChuTuLuu, useTuLuuKiemCa } from "./tu-luu-kiem-ca";
import {
  goi,
  type DongLech,
  type KetQuaChep,
  type Nhac,
  type Phieu,
  type TomTat,
} from "./kiem-ca-kieu";

const boDauThuoc = (s: string) =>
  s.normalize("NFD").replace(/\p{Diacritic}/gu, "").replace(/đ/gi, "d").toLowerCase();

const homNayVn = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" });
const URL_GOC = "/api/pharmacy/kiem-ke-ca";
const urlDem = (pid: string) => `${URL_GOC}/${pid}/dem`;
const CAU_CHUA_DOI =
  "Chưa lưu được số đếm của phiếu đang mở nên chưa đổi phiếu — kiểm mạng / số nhập rồi thử lại.";

export default function KiemKeCa({
  batches,
  ghiDuoc = false,
  ngayDau,
}: {
  batches: InvBatch[];
  /** Có quyền ghi kho — chỉ ẩn / hiện nút, máy chủ vẫn kiểm. */
  ghiDuoc?: boolean;
  /** Mở sẵn ngày này (link từ báo cáo hàng hoá) thay vì hôm nay. */
  ngayDau?: string;
}) {
  const [ngay, setNgay] = useState(() => ngayDau ?? homNayVn());
  // Giá trị đang hiện ở ô Ngày — đi trước `ngay` trong lúc chờ xả tự lưu.
  const [ngayO, setNgayO] = useState(ngay);
  // Ngày đã tự mở sẵn một lần (nháp, không thì lần mới nhất) — đổi ngày thì mở lại.
  const daTuMo = useRef<string | null>(null);
  const [nhac, setNhac] = useState<Nhac | null>(null);
  const [thongBao, setThongBao] = useState<string | null>(null);
  const [ds, setDs] = useState<TomTat[] | null>(null);
  const [phieu, setPhieu] = useState<Phieu | null>(null);
  const [nhap, setNhap] = useState<Record<string, string>>({});
  // Lúc gõ từng ô: số đếm đúng tại lúc ấy, có thể bấm lưu sau một lúc.
  const [gioGo, setGioGo] = useState<Record<string, string>>({});
  const [lechCho, setLechCho] = useState<DongLech[] | null>(null);
  const [lyDoDong, setLyDoDong] = useState<Record<string, string>>({});
  const [timThuoc, setTimThuoc] = useState("");
  const [loc, setLoc] = useState<"tat" | "chua" | "khac">("tat");
  const [dang, setDang] = useState(false);
  const [loi, setLoi] = useState<string | null>(null);
  // Mã phiếu đang hỏi "Chốt kiểm kê?" (xác nhận TẠI CHỖ, không dùng hộp của trình
  // duyệt). Lưu mã phiếu để đổi / mở phiếu khác tự tắt câu hỏi, không cần effect.
  const [hoiChot, setHoiChot] = useState<string | null>(null);
  const [hoiLyDo, setHoiLyDo] = useState(false); // "Kiểm kê lại" đang hỏi lý do

  // Danh sách lần + ô đầu / cuối ngày — chốt hay dùng lại số đổi ★ nên tải lại cả hai.
  // Trả lời về muộn của ngày đã rời thì bỏ (đổi ngày nhanh).
  const ngayHien = useRef(ngay);
  const docDsNhac = (n: string) =>
    Promise.all([
      goi<{ items: TomTat[] }>("GET", `${URL_GOC}?ngay=${n}`),
      goi<Nhac>("GET", `${URL_GOC}?nhac=1&ngay=${n}`),
    ]);
  const taiDs = useCallback(async (n: string) => {
    const [r, h] = await docDsNhac(n);
    if (ngayHien.current !== n) return;
    if (r.ok) setDs(r.data.items);
    if (h.ok) setNhac(h.data);
  }, []);

  useEffect(() => {
    ngayHien.current = ngay;
    let bo = false;
    void (async () => {
      const [r, n] = await docDsNhac(ngay);
      if (bo) return;
      if (r.ok) setDs(r.data.items);
      if (n.ok) setNhac(n.data);
    })();
    return () => {
      bo = true;
    };
  }, [ngay]);

  const dong = useMemo(() => dongCuaPhieu(batches, phieu), [batches, phieu]);
  // Trạng thái hàng đợi tự lưu đọc LÚC GỬI (gui-dem.ts) — một đường ghi duy nhất.
  const man = useMemo<ManDem | null>(
    () =>
      phieu && ghiDuoc && phieu.trang_thai !== "CHOT"
        ? { pid: phieu.id, laBanSua: Boolean(phieu.phieu_truoc_id), hang: dong, nhap, gioGo }
        : null,
    [phieu, ghiDuoc, dong, nhap, gioGo],
  );
  const tuLuu = useTuLuuKiemCa<Phieu>({
    man,
    tat: man === null,
    url: urlDem,
    daLuu: useCallback((pid: string, p: Phieu) => {
      setPhieu((c) => (c?.id === pid ? p : c));
      // Tự thử lại đã lưu được → câu "chưa lưu được nên chưa đổi phiếu" hết đúng.
      setLoi((l) => (l === CAU_CHUA_DOI ? null : l));
    }, []),
    // 409 về muộn (đã đổi sang phiếu khác) thì chỉ báo câu, không nạp phiếu cũ đè lên.
    tuChoi: (pid, cau) => {
      setLoi(cau);
      if (phieuHien.current === pid) void docLai(pid);
    },
  });
  const phieuHien = useRef<string | null>(null);
  useEffect(() => {
    phieuHien.current = phieu?.id ?? null;
  }, [phieu]);
  /** Mọi lối đổi phiếu đi qua đây: xả tự lưu trước; xả hỏng thì ở lại phiếu cũ. */
  const doi = async (lam: () => void | Promise<void>): Promise<boolean> => {
    const ok = await tuLuu.doiPhieu(lam);
    if (!ok) setLoi(CAU_CHUA_DOI);
    return ok;
  };

  const nap = (p: Phieu) => {
    setPhieu(p);
    setGioGo({});
    setNhap(soDaNhap(p.dong));
  };

  const docLai = async (id: string) => {
    const r = await goi<Phieu>("GET", `${URL_GOC}/${id}`);
    if (!r.ok) {
      setLoi(r.loi);
      return;
    }
    nap(r.data);
  };

  const chay = async (viec: () => Promise<void>) => {
    setDang(true);
    setLoi(null);
    await viec();
    setDang(false);
  };

  const moCu = (id: string) =>
    chay(async () => {
      await doi(() => docLai(id));
    });

  // Mở sẵn lần đang nháp, không thì bản mới nhất của lần cuối — KHÔNG tự tạo lần mới
  // (lần mới chỉ khi bấm "Kiểm kê mới"; mở lần = một mốc trong ngày).
  useEffect(() => {
    if (ds === null || daTuMo.current === ngay) return;
    daTuMo.current = ngay;
    const chon =
      ds.find((p) => p.loai === "KIEM_KE" && p.trang_thai === "NHAP" && !p.phieu_truoc_id) ??
      [...ds].sort((a, b) => (b.lan_thu ?? 0) - (a.lan_thu ?? 0) || b.phien_ban - a.phien_ban)[0];
    if (!chon) return;
    void (async () => {
      const r = await goi<Phieu>("GET", `${URL_GOC}/${chon.id}`);
      // Strict Mode chạy effect hai lượt: lượt sau thoát ở dòng đầu; đã đổi ngày thì bỏ.
      if (daTuMo.current !== ngay || !r.ok) return;
      setPhieu(r.data);
      setGioGo({});
      setNhap(soDaNhap(r.data.dong));
    })();
  }, [ds, ngay]);

  /** "Kiểm kê" / "Kiểm kê lại" (có `lyDo`) / "Tiếp tục lần đang đếm": máy chủ mở lần mới
   *  hoặc trả nháp của cơ sở (mỗi cơ sở một nháp). Lần đếm dở của ngày trước máy chủ bỏ
   *  (`bo_do_ngay`, Tuyền 09/12) — không bao giờ đưa về ngày cũ. `nguon`: "★ Dùng lại số lần này" — chép nguyên lần ấy vào lần trống;
   *  `chep`: "Kiểm kê, chép sẵn số …" — chép lần chốt gần nhất ngay khi mở (09/12). */
  const moLan = (nguon?: string, lyDo?: string, chep = false) =>
    chay(async () => {
      setThongBao(null);
      setHoiLyDo(false);
      await doi(async () => {
        const r = await goi<Phieu & { bo_do_ngay?: string | null }>("POST", URL_GOC, { ghi_chu: lyDo || null });
        if (!r.ok) {
          setLoi(r.loi);
          return;
        }
        let p: Phieu = r.data;
        if (nguon || chep) {
          const c = await goi<Phieu>("POST", nguon ? `${URL_GOC}/${p.id}/chep-lan-gan-nhat?nguon_id=${nguon}`
            : `${URL_GOC}/${p.id}/chep-lan-gan-nhat`, {});
          if (!c.ok) setLoi(c.loi);
          else p = c.data;
          setThongBao(!c.ok ? null : nguon ? "Đã chép số của lần đó — bấm ★ Chốt lần này để lấy làm cuối ngày."
            : "Đã chép sẵn số — đếm lại từng lô; ô ghi \"chưa đếm lại\" là số chép chưa ai đếm.");
        }
        nap(p);
        if (r.data.ngay !== ngay) {
          daTuMo.current = r.data.ngay;
          setNgay(r.data.ngay);
          setNgayO(r.data.ngay);
          setDs(null);
        } else void taiDs(ngay);
        const boDo = r.data.bo_do_ngay;
        if (boDo) setThongBao((t) => `Lần đếm dở ngày ${ngayVn(boDo)} không chốt nên đã bỏ. ${t ?? "Hôm nay đếm lại."}`);
      });
    });

  /** "Lưu nháp" / trước "Chốt": cùng hàng đợi tự lưu (không POST riêng — bản chụp
   *  lúc bấm từng đè số vừa gõ). Lỗi hiện ở dòng trạng thái cạnh nút. */
  const luu = async (): Promise<boolean> => {
    if (!man || dongCanGui(man, false).length === 0) {
      setLoi("Chưa đếm thuốc nào — nhập số đếm rồi mới lưu.");
      return false;
    }
    return tuLuu.luuTay();
  };

  const buocPhieu = async <T = Phieu,>(b: string, body: unknown = {}): Promise<T | null> => {
    if (!phieu) return null;
    const r = await goi<T>("POST", `${URL_GOC}/${phieu.id}/${b}`, body);
    if (!r.ok) {
      setLoi(r.loi);
      return null;
    }
    return r.data;
  };

  /** Bấm Chốt: lưu rồi xem dòng lệch; không lệch thì hỏi xác nhận như thường. */
  const batDauChot = () =>
    chay(async () => {
      if (!phieu || !(await luu())) return;
      const r = await goi<{ dong: DongLech[] }>("GET", `${URL_GOC}/${phieu.id}/xem-lech`);
      if (!r.ok) {
        setLoi(r.loi);
        return;
      }
      setLechCho(r.data.dong);
      setHoiChot(phieu.id);
    });

  const chot = () =>
    chay(async () => {
      const p = await buocPhieu("chot", {
        ly_do_dong: (lechCho ?? []).map((d) => ({
          drug_catalog_id: d.drug_catalog_id,
          don_vi: d.don_vi,
          ly_do: (lyDoDong[khoaDong(d.drug_catalog_id, d.don_vi)] ?? "").trim() || null,
        })),
      });
      if (p) {
        nap(p);
        setThongBao(null);
        setLechCho(null);
        setLyDoDong({});
        void taiDs(ngay);
      }
    });

  /** 08/12 (nhân viên báo "không tự chép"): máy chủ trả số dòng đã chép / giữ số gõ
   *  tay — màn nói rõ, không còn bấm mà không thấy gì. */
  const chepLanTruoc = () =>
    chay(async () => {
      setThongBao(null);
      await doi(async () => {
        const p = await buocPhieu<Phieu & { chep: KetQuaChep }>("chep-lan-gan-nhat");
        if (!p) return;
        nap(p);
        const c = p.chep;
        const luc = `${gioVn(c.nguon_chot_luc)} ${new Date(c.nguon_chot_luc).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" })}`;
        const giu = c.giu_tay ? `; giữ nguyên ${c.giu_tay} dòng đã gõ tay.` : ".";
        setThongBao(
          `Đã chép ${c.da_chep} dòng từ lần chốt lúc ${luc}${giu} Ô ghi "chưa đếm lại" là số chép chưa ai đếm.`,
        );
      });
    });

  const daChot = phieu?.trang_thai === "CHOT";
  const tt = ds?.find((p) => p.id === phieu?.id) ?? null; // cờ máy chủ (sua_duoc: lần chốt chỉ người trực đúng ca / Thủ kho)
  const coNhap = ds?.some((p) => p.loai === "KIEM_KE" && p.trang_thai === "NHAP" && !p.phieu_truoc_id);
  const daKiem = nhac?.ngay === homNayVn() && !nhac.chua_kiem; // nút "Kiểm kê lại" + hỏi lý do
  const homNay = ngay === homNayVn(); // ngày đã qua: chỉ xem (máy chủ chỉ mở lần cho hôm nay)
  const nguonChep = tenNguon(nhac, ngay);
  const soVoi = tt?.lech_so_voi && tt.lech_so_voi !== "sổ" ? tt.lech_so_voi : null;
  const hang = dong; // cùng dòng `luu()` gửi — `dongCuaPhieu`
  const tuKhoa = boDauThuoc(timThuoc.trim());
  const trang = (d: (typeof hang)[number]) => trangDem(phieu?.dong ?? [], d, nhap[d.khoa]);
  // Chỉ lọc những gì đang nhìn thấy; `luu()` vẫn gửi mọi số đã nhập trong nháp.
  const hangHien = locDong(hang, (d) =>
    (!tuKhoa || boDauThuoc(d.ten).includes(tuKhoa)) && (loc === "tat" || daChot || trang(d) === loc));
  const soChua = hang.filter((d) => trang(d) === "chua").length;
  const soKhac = hang.filter((d) => trang(d) === "khac").length;
  /** Đổi ngày (ô lịch, "Về hôm nay"): ô hiện ngay ngày vừa chọn, phiếu chỉ đổi sau khi
   *  xả tự lưu; xả hỏng thì ô về lại ngày đang mở. */
  const doiNgay = (v: string) => {
    setNgayO(v);
    const cu = ngay;
    void doi(() => {
      daTuMo.current = null;
      [setPhieu, setDs, setLoi, setThongBao].forEach((f) => f(null));
      setNgay(v);
    }).then((ok) => !ok && setNgayO((o) => (o === v ? cu : o)));
  };

  return (
    <div className="flex flex-col gap-4">
      {loi ? <p role="alert" className="text-meta text-danger">{loi}</p> : null}

      <section aria-label="Kiểm kê trong ngày" className="space-y-2">
        <DauCuoiNgay nhac={nhac} ngayO={ngayO} homNay={homNay} onDoi={doiNgay} />
        {ds === null ? null : (
          <DanhSachLan ds={ds} dangMo={phieu?.id ?? null} onMo={(id) => void moCu(id)}
            nhan={homNay ? "Lần kiểm hôm nay" : `Lần kiểm ngày ${ngayVn(ngay)}`} />
        )}
        {/* Lần đang đếm đã mở bên dưới thì không hiện "Tiếp tục lần đang đếm" (staging 09/12). */}
        {ghiDuoc && homNay && !(coNhap && phieu?.trang_thai === "NHAP") ? (
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="primary" disabled={dang || hoiLyDo}
              onClick={() => (!coNhap && daKiem ? setHoiLyDo(true) : void moLan())}>
              {coNhap ? "Tiếp tục lần đang đếm" : daKiem ? "Kiểm kê lại" : "Kiểm kê"}
            </Button>
            {!coNhap && !daKiem && nguonChep ? (
              <Button type="button" variant="secondary" disabled={dang}
                onClick={() => void moLan(undefined, undefined, true)}>
                Kiểm kê, chép sẵn số {nguonChep}
              </Button>
            ) : null}
          </div>
        ) : null}
        {homNay ? null : (
          <p className="text-meta text-ink-muted">Ngày đã qua — chỉ xem số đếm và lệch, không kiểm thêm.</p>
        )}
      </section>
      {hoiLyDo ? (
        <HoiLyDoLan dang={dang} onMo={(l) => void moLan(undefined, l)} onThoi={() => setHoiLyDo(false)} />
      ) : null}
      {thongBao ? (
        <p role="status" className="text-meta text-ink">
          {thongBao}
        </p>
      ) : null}

      {phieu ? (
        <section
          aria-label="Phiếu kiểm kê"
          className="space-y-3 rounded-card border border-line bg-surface p-3"
        >
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-title text-ink">
              {tenPhieu(ds, phieu)} · {phieu.ngay.split("-").reverse().join("/")}
            </h3>
            <Chip tone={daChot ? "success" : "warning"}>{daChot ? "Đã chốt" : "Đang đếm"}</Chip>
            {daChot && phieu.mot_phan ? <Chip tone="neutral">Kiểm một phần</Chip> : null}
            {phieu.chi_ghi_so ? <Chip tone="neutral">Chỉ ghi số — tồn theo lần kiểm sau</Chip> : null}
            {phieu.dong.some((d) => d.chua_ap) ? <Chip tone="danger">Còn dòng chưa khớp</Chip> : null}
            {phieu.dieu_chinh_luc ? (
              <Chip tone={phieu.hoan_tac_luc ? "neutral" : "success"}>
                {phieu.hoan_tac_luc ? "Đã hoàn tác" : "Tồn đã cập nhật theo số đếm"}
              </Chip>
            ) : null}
          </div>
          {phieu.ghi_chu || phieu.dung_so_ca_truoc ? (
            <p className="text-meta text-ink-muted">
              {[phieu.ghi_chu ? `Lý do: ${phieu.ghi_chu}` : "",
                phieu.dung_so_ca_truoc ? "số khởi đầu chép từ lần chốt trước" : ""].filter(Boolean).join(" · ")}
            </p>
          ) : null}

          {!daChot && ghiDuoc ? (
            // 09/12: bỏ nút "Lưu số đếm" — màn tự lưu khi gõ; Chốt vẫn xả tự lưu trước (`luu`).
            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" size="sm" variant="primary" disabled={dang || hoiChot === phieu.id}
                onClick={() => void batDauChot()}>
                ★ Chốt lần này
              </Button>
              {phieu.loai === "KIEM_KE" && !phieu.phieu_truoc_id ? (
                <Button type="button" size="sm" variant="secondary" disabled={dang} onClick={() => void chepLanTruoc()}>
                  {nguonChep ? `Chép số lần chốt ${nguonChep}` : "Chép số bản chốt gần nhất"}
                </Button>
              ) : null}
              <ChuTuLuu tt={tuLuu.trangThai} />
            </div>
          ) : null}
          {!daChot && ghiDuoc && hoiChot === phieu.id ? (
            <XacNhanTaiCho
              cau={
                phieu.chi_ghi_so
                  ? "Chốt bản sửa? Chỉ ghi số đếm — tồn giữ theo lần kiểm sau, không đổi."
                  : lechCho && lechCho.length > 0
                  ? `Có ${lechCho.length} dòng lệch. Ghi lý do từng dòng rồi chốt: lần này thành ★ cuối ngày, tồn theo số đếm ngay.`
                  : "Chốt lần này làm ★ cuối ngày? Khớp sổ, tồn không đổi."
              }
              nhanDongY="★ Chốt"
              dangGui={dang}
              choDongY={(lechCho ?? []).every(
                (d) => (lyDoDong[khoaDong(d.drug_catalog_id, d.don_vi)] ?? "").trim() !== "",
              )}
              onDongY={() => {
                setHoiChot(null);
                void chot();
              }}
              onThoi={() => {
                setHoiChot(null);
                setLechCho(null);
              }}
            >
              <DongLechChot
                lech={lechCho ?? []}
                lyDo={lyDoDong}
                datLyDo={(k, v) => setLyDoDong((c) => ({ ...c, [k]: v }))}
              />
            </XacNhanTaiCho>
          ) : null}

          <div className={`${TBL_WRAP} overflow-x-auto`}>
            <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
              <label className="flex min-w-56 flex-1 items-center gap-2 text-meta text-ink-muted">
                <span className="shrink-0">Tìm thuốc</span>
                <input
                  type="search"
                  value={timThuoc}
                  onChange={(e) => setTimThuoc(e.target.value)}
                  placeholder="Gõ tên thuốc để lọc…"
                  aria-label="Tìm thuốc cần kiểm kê"
                  className={INPUT}
                />
              </label>
              {daChot ? null : (
                <>
                  <span className="text-meta text-ink-muted">
                    Đã đếm {hang.length - soChua} / {hang.length} {hang.some((d) => d.lo) ? "lô" : "mặt hàng"}
                  </span>
                  <ChipLoc nhan="Lọc dòng đếm" chon={loc} onChon={setLoc} muc={[
                    { ma: "tat", nhan: `Tất cả ${hang.length}` },
                    { ma: "chua", nhan: `Chưa đếm ${soChua}`, title: "Ô trống, hoặc số chép chưa ai đếm lại" },
                    ...(phieu.chep_tu_id ? [{ ma: "khac" as const, nhan: `Khác số chép ${soKhac}` }] : []),
                  ]} />
                </>
              )}
            </div>
            <table data-excel-ten={tt?.lan_thu ? `Kiểm kê lần ${tt.lan_thu}` : "Kiểm kê quầy"} className="w-full min-w-xl text-left text-body">
              <thead className={TBL_HEAD}>
                <tr>
                  <th className="px-3 py-2">Thuốc</th>
                  <th className="px-3 py-2">Lô · hạn</th>
                  <th className="px-3 py-2 text-right">Số lượng</th>
                  {daChot ? null : <th className="px-3 py-2">Ghi chú</th>}
                  {daChot ? (
                    <>
                      <th className="px-3 py-2 text-right">Sổ lúc đếm</th>
                      <th className="px-3 py-2 text-right">{soVoi ? `Lệch so với ${soVoi}` : "Lệch so với sổ"}</th>
                      <th className="px-3 py-2 text-right">Đã giao chưa gắn lô</th>
                      <th className="px-3 py-2">Lý do</th>
                    </>
                  ) : null}
                </tr>
              </thead>
              <tbody>
                {hangHien.length === 0 ? (
                  <tr>
                    <td colSpan={daChot ? 7 : 4} className="px-3 py-6 text-center text-ink-muted">
                      {loc === "tat" || daChot ? "Không tìm thấy thuốc phù hợp." : "Không còn dòng nào ở mục này."}
                    </td>
                  </tr>
                ) : hangHien.map((d) => {
                  // `k`: dòng thuốc (lý do, phần chờ gán — một lần mỗi thuốc); `s`: số của lô.
                  const { dong: k, lo } = soCuaDong(phieu.dong, d);
                  const s = d.lo ? lo : k;
                  const mau = mauChep(s);
                  return (
                    <tr key={d.khoa} className={d.span ? DAU_NHOM : ""}>
                      {d.span ? (
                        <td rowSpan={d.span} className={O_TEN}>
                          {d.ten} <span className="text-body font-normal text-ink-muted">{d.dv}</span>
                        </td>
                      ) : null}
                      <td className="px-3 py-2 text-meta text-ink-muted">
                        {d.lo ? `${d.maLo ?? "—"} · HSD ${hanNgan(d.han)}` : "—"}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {daChot ? (
                          <span className={`tabular-nums ${mau.lop}`}>{soKho(s?.dem)}</span>
                        ) : (
                          <input
                            value={nhap[d.khoa] ?? ""}
                            inputMode="decimal"
                            aria-label={`Số đếm — ${d.ten}${d.maLo ? ` lô ${d.maLo}` : ""}`}
                            // Đang hỏi "Chốt?" thì khoá: bảng lệch đã tính theo số đã lưu,
                            // số gõ lúc này sẽ bị bản chốt đè mất.
                            disabled={!ghiDuoc || hoiChot === phieu.id}
                            onChange={(e) => {
                              setGioGo((g) => ({ ...g, [d.khoa]: new Date().toISOString() }));
                              setNhap((n) => ({ ...n, [d.khoa]: e.target.value }));
                              tuLuu.danhDau();
                            }}
                            className={`${INPUT} w-24 text-right ${mau.lop}`}
                          />
                        )}
                      </td>
                      {daChot ? null : <td className={`whitespace-nowrap px-3 py-2 text-meta ${mau.lop || "text-ink-muted"}`}>{mau.ghi ?? ""}</td>}
                      {daChot ? (
                        <>
                          <td className="px-3 py-2 text-right tabular-nums text-ink-muted">
                            {soKho(s?.ton_may)}
                          </td>
                          <td
                            className={`px-3 py-2 text-right font-semibold tabular-nums ${
                              Number(s?.lech) ? "text-danger" : "text-ink-muted"
                            }`}
                          >
                            {Number(s?.lech) ? `${Number(s?.lech) > 0 ? "+" : ""}${soKho(s?.lech)}` : "0"}
                          </td>
                          {/* Phần chờ gán và lý do là của THUỐC — một ô cao bằng các lô. */}
                          {d.span ? <>
                            <td rowSpan={d.span} className="px-3 py-2 text-right tabular-nums text-ink-muted">
                              {k?.giao_chua_gan_lo ? soKho(k.giao_chua_gan_lo) : "—"}
                            </td>
                            <td rowSpan={d.span} className="px-3 py-2 text-ink-muted">
                              {k?.ly_do ?? "—"}
                              {k?.chua_ap ? <span className="block text-meta text-danger">
                                Chưa khớp {soKho(k.chua_ap)}: {k.chua_ap_ly_do}</span> : null}
                            </td>
                          </> : null}
                        </>
                      ) : null}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {daChot ? (
            <ChanPhieuChot phieu={phieu} soVoi={soVoi} dang={dang}
              onXemBanSau={(id) => void chay(() => docLai(id))}
              // Số đúng nằm ở lần trước: lấy lại lần đó làm ★ (Tuyền 08/12). Cổng ghi theo
              // `sua_duoc` (phân quyền KHO / QUẦY, #701).
              dungLai={tt?.sua_duoc && tt.dung_lai_duoc ? () => void moLan(phieu.id, `Dùng lại số Lần ${tt.lan_thu}`) : null}
            />
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
