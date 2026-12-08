"use client";

// Kiểm kê ở QUẦY (G6 14/10/2026; 08/12 gộp đầu / cuối ca thành LẦN kiểm kê, kiểm bất
// cứ lúc nào, nhiều lần một ngày). Đếm tồn THẬT trên kệ quầy — kể cả thuốc đã thu tiền
// mà chưa giao. Lần NHÁP → CHỐT: tồn cập nhật theo số đếm ngay, dòng lệch bắt lý do
// riêng, hoàn tác được. Mọi luật ở máy chủ — màn chỉ gửi lệnh và hiện câu trả lời;
// KHÔNG hiện sổ trước khi đếm xong (đếm mù), bấm Chốt mới hiện dòng lệch để ghi lý do.
// Giờ gõ từng ô gửi kèm số: giao thuốc sau lúc đếm không bị tính là lệch.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import XacNhanTaiCho from "@/components/ui/XacNhanTaiCho";
import { INPUT, TBL_HEAD, TBL_WRAP } from "../../form-ui";
import DanhSachLan, { gioVn, tenPhieu } from "./DanhSachLan";
import DongLechChot from "./DongLechChot";
import type { InvBatch } from "./InventoryBoard";
import { dongCuaPhieu, hanNgan, khoaDong, soCuaDong, soDaNhap } from "./dong-kiem-ca";
import { soKho } from "./gui-kho";
import { DAU_NHOM, O_TEN } from "./nhom-thuoc";
import { dongCanGui, type ManDem } from "./gui-dem";
import { ChuTuLuu, useTuLuuKiemCa } from "./tu-luu-kiem-ca";
import {
  goi,
  type DongLech,
  type KetQuaChep,
  type KetQuaDieuChinh,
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
  const [lyDo, setLyDo] = useState("");
  const [lyDoSua, setLyDoSua] = useState("");
  const [ketQuaDC, setKetQuaDC] = useState<string | null>(null);
  const [dang, setDang] = useState(false);
  const [loi, setLoi] = useState<string | null>(null);
  // Mã phiếu đang hỏi "Chốt kiểm kê?" (xác nhận TẠI CHỖ, không dùng hộp của trình
  // duyệt). Lưu mã phiếu để đổi / mở phiếu khác tự tắt câu hỏi, không cần effect.
  const [hoiChot, setHoiChot] = useState<string | null>(null);

  const taiDs = useCallback(async (n: string) => {
    const r = await goi<{ items: TomTat[] }>("GET", `${URL_GOC}?ngay=${n}`);
    if (r.ok) setDs(r.data.items);
  }, []);

  useEffect(() => {
    let bo = false;
    void (async () => {
      const [n, d] = await Promise.all([
        goi<Nhac>("GET", `${URL_GOC}?nhac=1&ngay=${ngay}`),
        goi<{ items: TomTat[] }>("GET", `${URL_GOC}?ngay=${ngay}`),
      ]);
      if (bo) return;
      if (n.ok) setNhac(n.data);
      if (d.ok) setDs(d.data.items);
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
      setKetQuaDC(null);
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

  /** "Kiểm kê mới" / "Tiếp tục lần đang nháp": máy chủ mở lần mới hoặc trả nháp của
   *  cơ sở (mỗi cơ sở một nháp). Nháp bỏ quên ngày cũ còn số thì nhảy sang ngày đó. */
  const moLan = () =>
    chay(async () => {
      setKetQuaDC(null);
      setThongBao(null);
      await doi(async () => {
        const r = await goi<Phieu & { nhap_ngay_cu?: boolean }>("POST", URL_GOC, {});
        if (!r.ok) {
          setLoi(r.loi);
          return;
        }
        nap(r.data);
        if (r.data.ngay !== ngay) {
          daTuMo.current = r.data.ngay;
          setNgay(r.data.ngay);
          setNgayO(r.data.ngay);
          setDs(null);
        } else void taiDs(ngay);
        if (r.data.nhap_ngay_cu) {
          setThongBao(
            `Lần kiểm ngày ${r.data.ngay.split("-").reverse().join("/")} chưa chốt — chốt lần này` +
              " (hoặc xoá hết số đã nhập) rồi mới mở được lần mới.",
          );
        }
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
        setThongBao(`Đã chép ${c.da_chep} dòng từ lần kiểm chốt lúc ${luc}${giu}`);
      });
    });

  const dieuChinh = () =>
    chay(async () => {
      if (!phieu) return;
      const r = await goi<KetQuaDieuChinh>("POST", `${URL_GOC}/${phieu.id}/dieu-chinh`, {
        ly_do: lyDo.trim(),
      });
      if (!r.ok) {
        setLoi(r.loi);
        return;
      }
      const bo = r.data.bo_qua;
      setKetQuaDC(
        bo.length
          ? `Đã điều chỉnh, riêng ${bo.length} dòng chưa áp hết: ${bo.map((b) => b.ly_do).join("; ")}.`
          : "Đã điều chỉnh tồn quầy theo số đếm.",
      );
      setLyDo("");
      await docLai(phieu.id);
      void taiDs(ngay);
    });

  const hoanTac = () =>
    chay(async () => {
      if (!phieu) return;
      const r = await goi<unknown>("POST", `${URL_GOC}/${phieu.id}/hoan-tac-dieu-chinh`, {});
      if (!r.ok) {
        setLoi(r.loi);
        return;
      }
      setKetQuaDC("Đã hoàn tác điều chỉnh.");
      await docLai(phieu.id);
      void taiDs(ngay);
    });

  const suaSoDem = () =>
    chay(async () => {
      const p = await buocPhieu("sua-so-dem", { ly_do: lyDoSua.trim() });
      if (p) {
        nap(p);
        setLyDoSua("");
        void taiDs(ngay);
      }
    });

  const daChot = phieu?.trang_thai === "CHOT";
  const tt = ds?.find((p) => p.id === phieu?.id) ?? null; // cờ máy chủ tính cho phiếu đang mở
  const coNhap = ds?.some((p) => p.loai === "KIEM_KE" && p.trang_thai === "NHAP" && !p.phieu_truoc_id);
  const coLech = (phieu?.dong ?? []).some(
    (d) => d.lech !== null && d.lech !== 0 && d.giao_da_tach === null,
  );
  const hang = dong; // cùng dòng `luu()` gửi — `dongCuaPhieu`
  const tuKhoa = boDauThuoc(timThuoc.trim());
  // Chỉ lọc những gì đang nhìn thấy; `luu()` vẫn gửi mọi số đã nhập trong nháp.
  const hangHien = hang.filter((d) => !tuKhoa || boDauThuoc(d.ten).includes(tuKhoa));
  const soDaDem = hang.filter((d) => (nhap[d.khoa] ?? "").trim() !== "").length;

  return (
    <div className="flex flex-col gap-4">
      {loi ? (
        <p role="alert" className="text-meta text-danger">
          {loi}
        </p>
      ) : null}

      <section aria-label="Kiểm kê trong ngày" className="flex flex-wrap items-end gap-2">
        <label className="block">
          <span className="mb-1 block text-meta text-ink-soft">Ngày</span>
          <input
            type="date"
            value={ngayO}
            onChange={(e) => {
              const v = e.target.value || homNayVn();
              // Ô hiện ngay ngày vừa chọn (gõ từng phần không bị nhảy về), phiếu
              // chỉ đổi sau khi xả tự lưu; xả hỏng thì ô về lại ngày đang mở.
              setNgayO(v);
              const cu = ngay;
              void doi(() => {
                daTuMo.current = null;
                setNgay(v);
                setPhieu(null);
                setDs(null);
                setLoi(null);
                setKetQuaDC(null);
                setThongBao(null);
              }).then((ok) => {
                if (!ok) setNgayO((o) => (o === v ? cu : o));
              });
            }}
            className={INPUT}
          />
        </label>
        {ghiDuoc ? (
          <Button type="button" variant="primary" disabled={dang} onClick={() => void moLan()}>
            {coNhap ? "Tiếp tục lần đang nháp" : "Kiểm kê mới"}
          </Button>
        ) : null}
        {nhac?.chua_kiem && nhac.ngay === homNayVn() ? (
          <Chip tone="warning">Hôm nay chưa kiểm kê lần nào</Chip>
        ) : null}
      </section>

      {ds === null ? null : (
        <DanhSachLan ds={ds} dangMo={phieu?.id ?? null} onMo={(id) => void moCu(id)} />
      )}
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
            <Chip tone={daChot ? "success" : "warning"}>{daChot ? "Đã chốt" : "Nháp"}</Chip>
            {daChot && phieu.mot_phan ? <Chip tone="neutral">Kiểm một phần</Chip> : null}
            {phieu.dung_so_ca_truoc ? <Chip tone="neutral">Đã chép số lần kiểm trước</Chip> : null}
            {phieu.chi_ghi_so ? <Chip tone="neutral">Chỉ ghi số — tồn theo lần kiểm sau</Chip> : null}
            {phieu.dong.some((d) => d.chua_ap) ? <Chip tone="danger">Còn dòng chưa khớp</Chip> : null}
            {phieu.dieu_chinh_luc ? (
              <Chip tone={phieu.hoan_tac_luc ? "neutral" : "success"}>
                {phieu.hoan_tac_luc ? "Đã hoàn tác" : "Tồn đã cập nhật theo số đếm"}
              </Chip>
            ) : null}
          </div>

          {!daChot && ghiDuoc ? (
            <div className="flex flex-wrap gap-2">
              {phieu.loai === "KIEM_KE" && !phieu.phieu_truoc_id ? (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={dang}
                  onClick={() => void chepLanTruoc()}
                >
                  Chép số lần kiểm gần nhất
                </Button>
              ) : null}
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={dang}
                onClick={() => void chay(async () => void (await luu()))}
              >
                Lưu nháp
              </Button>
              <Button
                type="button"
                size="sm"
                variant="primary"
                disabled={dang || hoiChot === phieu.id}
                onClick={() => void batDauChot()}
              >
                Chốt kiểm kê
              </Button>
              <ChuTuLuu tt={tuLuu.trangThai} />
            </div>
          ) : null}
          {!daChot && ghiDuoc && hoiChot === phieu.id ? (
            <XacNhanTaiCho
              cau={
                phieu.chi_ghi_so
                  ? "Chốt bản sửa? Chỉ ghi số đếm — tồn giữ theo lần kiểm sau, không đổi."
                  : lechCho && lechCho.length > 0
                  ? `Có ${lechCho.length} dòng lệch. Ghi lý do từng dòng rồi chốt: tồn cập nhật theo số đếm ngay, hoàn tác được.`
                  : "Chốt kiểm kê? Khớp sổ, tồn không đổi."
              }
              nhanDongY="Chốt"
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
              <span className="text-meta text-ink-muted">
                Đã đếm {soDaDem} / {hang.length} {hang.some((d) => d.lo) ? "lô" : "mặt hàng"}
              </span>
            </div>
            <table data-excel-ten={tt?.lan_thu ? `Kiểm kê lần ${tt.lan_thu}` : "Kiểm kê quầy"}className="w-full min-w-xl text-left text-body">
              <thead className={TBL_HEAD}>
                <tr>
                  <th className="px-3 py-2">Thuốc</th>
                  <th className="py-2 pl-6 pr-3">Lô</th>
                  <th className="px-3 py-2">Hạn</th>
                  <th className="px-3 py-2 text-right">Số lượng</th>
                  {daChot ? (
                    <>
                      <th className="px-3 py-2 text-right">Sổ lúc đếm</th>
                      <th className="px-3 py-2 text-right">Lệch</th>
                      <th className="px-3 py-2 text-right">Đã giao chưa gắn lô</th>
                      <th className="px-3 py-2">Lý do</th>
                    </>
                  ) : null}
                </tr>
              </thead>
              <tbody>
                {hangHien.length === 0 ? (
                  <tr>
                    <td colSpan={daChot ? 8 : 4} className="px-3 py-6 text-center text-ink-muted">
                      Không tìm thấy thuốc phù hợp.
                    </td>
                  </tr>
                ) : hangHien.map((d) => {
                  // `k`: dòng thuốc (lý do, phần chờ gán — một lần mỗi thuốc); `s`: số của lô.
                  const { dong: k, lo } = soCuaDong(phieu.dong, d);
                  const s = d.lo ? lo : k;
                  return (
                    <tr key={d.khoa} className={d.span ? DAU_NHOM : ""}>
                      {d.span ? (
                        <td rowSpan={d.span} className={O_TEN}>
                          {d.ten} <span className="text-body font-normal text-ink-muted">{d.dv}</span>
                        </td>
                      ) : null}
                      <td className="py-2 pl-6 pr-3 text-ink-muted">{d.maLo ?? "—"}</td>
                      <td className="px-3 py-2 text-meta text-ink-muted">{d.lo ? hanNgan(d.han) : "—"}</td>
                      <td className="px-3 py-2 text-right">
                        {daChot ? (
                          <span className="tabular-nums">{soKho(s?.dem)}</span>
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
                            className={`${INPUT} w-24 text-right`}
                          />
                        )}
                      </td>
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
            <div className="space-y-2">
              <p className="text-meta text-ink-muted">
                Sổ lúc đếm là số trong sổ kho tại lúc đếm từng dòng; thuốc giao sau đó không tính là lệch.
                Chốt lúc{" "}
                {phieu.moc_ton_luc
                  ? new Date(phieu.moc_ton_luc).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" })
                  : "—"}
                {phieu.nguoi_chot ? `, ${phieu.nguoi_chot}` : ""}. Thuốc đã giao mà chưa gắn lô sổ chưa trừ
                nên đã tính riêng: lệch = đếm + đã giao chưa gắn lô − sổ.
              </p>
              {ketQuaDC ? (
                <p role="status" className="text-meta text-ink">
                  {ketQuaDC}
                </p>
              ) : null}
              {phieu.dieu_chinh_luc ? (
                <p className="text-meta text-ink-muted">
                  Điều chỉnh: “{phieu.dieu_chinh_ly_do}”
                  {phieu.nguoi_dieu_chinh ? ` — ${phieu.nguoi_dieu_chinh}` : ""}.
                </p>
              ) : null}
              {phieu.ly_do_sua ? (
                <p className="text-meta text-ink-muted">
                  Bản sửa {phieu.phien_ban}: {phieu.ly_do_sua}. So với sổ của lần chốt gốc.
                </p>
              ) : null}
              {phieu.phieu_sau_id ? (
                <Button type="button" variant="secondary" disabled={dang}
                  onClick={() => void chay(() => docLai(phieu.phieu_sau_id!))}>
                  Xem bản sửa tiếp theo
                </Button>
              ) : ghiDuoc && (tt?.cach_sua === "THUONG" || tt?.cach_sua === "CHI_GHI_SO") ? (
                <div className="flex flex-wrap items-end gap-2">
                  {tt.cach_sua === "CHI_GHI_SO" ? (
                    <p className="w-full text-meta text-ink-muted">
                      Đã có lần kiểm sau: bản sửa chỉ ghi số đếm, tồn giữ theo lần kiểm sau.
                    </p>
                  ) : null}
                  <label className="block min-w-0 flex-1">
                    <span className="mb-1 block text-meta text-ink-soft">Lý do sửa số đếm đã chốt</span>
                    <input value={lyDoSua} maxLength={1000} onChange={(e) => setLyDoSua(e.target.value)}
                      placeholder="Nhập nhầm số đếm…" className={INPUT} />
                  </label>
                  <Button type="button" variant="secondary" disabled={dang || !lyDoSua.trim()}
                    onClick={() => void suaSoDem()}>Sửa số đếm</Button>
                </div>
              ) : ghiDuoc && tt?.cach_sua === "PHAI_HOAN_TAC" ? (
                <p className="text-meta text-ink-muted">Muốn sửa số đếm, hoàn tác phiếu trước.</p>
              ) : null}
              {ghiDuoc && coLech && !phieu.dieu_chinh_luc && !phieu.phieu_sau_id ? (
                <div className="flex flex-wrap items-end gap-2">
                  <label className="block min-w-0 flex-1">
                    <span className="mb-1 block text-meta text-ink-soft">
                      Lý do điều chỉnh theo kiểm kê
                    </span>
                    <input
                      value={lyDo}
                      onChange={(e) => setLyDo(e.target.value)}
                      placeholder="Đếm lại cuối ca…"
                      className={INPUT}
                    />
                  </label>
                  <Button
                    type="button"
                    variant="primary"
                    disabled={dang || !lyDo.trim()}
                    onClick={() => void dieuChinh()}
                  >
                    Điều chỉnh theo kiểm kê
                  </Button>
                </div>
              ) : null}
              {/* CHI_GHI_SO ở phiếu còn điều chỉnh = đã có lần kiểm sau: máy chủ chặn hoàn tác. */}
              {ghiDuoc && phieu.dieu_chinh_luc && !phieu.hoan_tac_luc && tt?.cach_sua !== "CHI_GHI_SO" ? (
                <Button type="button" variant="secondary" disabled={dang} onClick={() => void hoanTac()}>
                  Hoàn tác phiếu kiểm
                </Button>
              ) : null}
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
