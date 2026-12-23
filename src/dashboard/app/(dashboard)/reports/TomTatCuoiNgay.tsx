"use client";

import { useState, type ReactNode } from "react";

import BangThuNgan from "../bao-cao-tai-chinh/BangThuNgan";
import { SoBam } from "../bao-cao-tai-chinh/BangSo";
import HopTruyNguon from "../bao-cao-tai-chinh/HopTruyNguon";
import type { BangNguoiThu, Mo } from "../bao-cao-tai-chinh/kieu";

interface KhoanCho {
  so_tien?: number; tong?: number; so_phieu?: number; so_luot?: number;
  so_khach?: number; pham_vi_loai?: string; bi_cat?: boolean;
  ds?: { id?: string; visit_id?: string; khach?: string; ma_bn?: string; so_tien?: number; luc?: string }[];
}

type Tien = { thu: number; huy: number; hoan: number; thuc_thu: number; so_phieu?: number };

type TmCk = { tong: number; tien_mat: number; chuyen_khoan: number };

/** Khối Dòng tiền (14/10/2026) — mọi số do máy chủ tính (`tom_tat_tai_chinh_service`). */
export interface DongTien {
  dong_tien_vao: number;
  tien_thu: TmCk;
  tra_lai: TmCk;
  /** Phiếu huỷ trong kỳ — thao tác, không phải tiền trả khách; đã trừ ở Tiền thu. */
  phieu_huy?: TmCk & { so_phieu: number };
  hoan_cho: number;
  /** Lần chờ CK đã huỷ trong kỳ (G4d, R1) — ghi chú, không cộng vào số nào. */
  ck_cho_da_huy?: { so_lan: number; tong: number };
  no: number;
  giam_gia: number;
  /** Phần của Giảm giá là phiếu miễn phí hoàn toàn. */
  mien_phi?: { so_phieu: number; so_tien: number };
  /** Số phiếu / lượt đứng cạnh từng số tiền; báo cáo chốt trước 22/12 không có. */
  so_phieu?: { thu: number; tra_lai: number; giam_gia: number; no: number; no_thu_duoc: number };
  no_thu_duoc: TmCk & { giam_gia: number };
  thuc_thu: TmCk;
  doanh_thu_thuan: number;
  khop: boolean;
}

export interface TaiChinh {
 so_phieu_thu: number; doanh_thu: number; doanh_thu_thuan: number;
 thuc_thu: number; hoan_tien_mat: number; hoan_chuyen_khoan: number;
 giam_gia: number | null;
 dong_tien?: DongTien;
 /** H6 — khách còn nợ đầu / cuối kỳ (sổ nghĩa vụ); null khi xem quầy thuốc. */
 khach_no_ky?: { dau: number; cuoi: number } | null;
}

/** Bộ lọc đang xem — để link sang danh sách hoá đơn giữ đúng ngày / ca / cơ sở. */
export interface LocBaoCao { tu: string; den: string; ca?: string; co_so?: string; loai?: string }
interface DuLieuTomTat {
 tai_chinh?: TaiChinh;
  tong: Tien & { so_phieu_thu: number; so_phieu_huy: number; so_phieu_hoan: number };
  theo_hinh_thuc: (Tien & { ma: string; ten: string })[];
  /** Chuyển khoản tách theo tài khoản nhận (31/10/2026); cộng lại = dòng Chuyển khoản. */
  theo_tai_khoan?: (Tien & { id: string | null; ten: string })[];
  theo_loai: (Tien & { ma: string; ten: string })[];
  /** Từng thu ngân × tiền mặt / tài khoản; chỉ người xem được tiền đầy đủ mới có. */
  theo_thu_ngan?: BangNguoiThu[];
  khach: { so_luot_kham: number; so_luot_da_thu: number; so_khach_da_thu: number };
  can_xu_ly?: {
    tinh_den: string; pham_vi: string;
    cho_xac_minh: KhoanCho; hoan_cho: KhoanCho;
    tien_thua: KhoanCho; khach_con_no: KhoanCho;
  };
}

/** Nhãn + chữ nhỏ giải thích ngay dưới (Tuyền 03/11: chữ đã chốt giữ nguyên, khó
 *  hiểu thì giải thích bằng chữ nhỏ thay vì đổi tên). */
function Nhan({ nhan, giaiThich, noiBat = false }: { nhan: string; giaiThich?: string; noiBat?: boolean }) {
  return (
    <dt className={`min-w-0 text-ink ${noiBat ? "text-title font-semibold" : "text-emph"}`}>
      {nhan}
      {giaiThich ? <span className="block text-meta font-normal text-ink-muted">{giaiThich}</span> : null}
    </dt>
  );
}

/** Con số của một mục: bấm mở danh sách ngay (`onBam`) hoặc sang màn khác (`href`),
 *  dưới số là bao nhiêu phiếu. */
function OSoTien({ nhan, chu, dem, noiBat, href, onBam }: {
  nhan: string; chu: string; dem?: string; noiBat: boolean; href?: string; onBam?: () => void;
}) {
  return (
    <dd className={`shrink-0 text-right tabular-nums ${noiBat ? "text-title font-semibold text-brand-700" : "text-emph text-ink"}`}>
      {onBam ? <SoBam nhan={nhan} o={{ so: 0, chu, onBam }} />
        : href ? <a href={href} aria-label={`${nhan}: ${chu} — xem chi tiết`} className="text-brand-700 underline-offset-2 hover:underline">{chu}</a>
        : chu}
      {dem ? <span className="block text-meta font-normal text-ink-muted">{dem}</span> : null}
    </dd>
  );
}

function Dong({ nhan, giaTri, noiBat = false, giaiThich, dem, onBam }: {
  nhan: string; giaTri: string; noiBat?: boolean; giaiThich?: string; dem?: string; onBam?: () => void;
}) {
  return (
    <div className="flex min-h-11 items-center justify-between gap-4 border-b border-hairline px-3 py-3 last:border-b-0">
      <Nhan nhan={nhan} giaiThich={giaiThich} noiBat={noiBat} />
      <OSoTien nhan={nhan} chu={giaTri} dem={dem} noiBat={noiBat} onBam={onBam} />
    </div>
  );
}

/** Một mục Dòng tiền: số tổng, dòng phụ TM / CK (nếu có), link danh sách hoá đơn. */
function MucDongTien({ nhan, tong, tmCk, href, nhanLink = "Xem hoá đơn", tien, noiBat = false, giaiThich, tienTo, giaTri, dem, onBam, phu }: {
  nhan: string; tong?: number; tmCk?: TmCk; href?: string; nhanLink?: string;
  tien: (n?: number) => string; noiBat?: boolean; giaiThich?: string;
  /** Chữ trước dòng TM / CK khi dòng đó không cộng ra đúng số tổng (vd "Tiền thu:"). */
  tienTo?: string;
  giaTri?: string; dem?: string; onBam?: () => void; phu?: ReactNode;
}) {
  return (
    <div className="border-b border-hairline px-3 py-3 last:border-b-0">
      <div className="flex min-h-5 items-start justify-between gap-4">
        <Nhan nhan={nhan} giaiThich={giaiThich} noiBat={noiBat} />
        <OSoTien nhan={nhan} chu={giaTri ?? tien(tong)} dem={dem} noiBat={noiBat} href={href} onBam={onBam} />
      </div>
      {tmCk || href || phu ? (
        <div className="mt-1 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-meta text-ink-muted">
          {tmCk ? <span className="tabular-nums">{tienTo ? `${tienTo} ` : ""}Tiền mặt {tien(tmCk.tien_mat)} · Chuyển khoản {tien(tmCk.chuyen_khoan)}</span> : <span>{phu}</span>}
          {href ? <a href={href} className="text-brand-700 underline-offset-2 hover:underline print:hidden">{nhanLink}</a> : null}
        </div>
      ) : null}
    </div>
  );
}

function linkHoaDon(loc: LocBaoCao | undefined, nhom?: string): string | undefined {
  if (!loc) return undefined;
  const q = new URLSearchParams({ tu: loc.tu, den: loc.den });
  if (loc.ca) q.set("ca", loc.ca);
  if (loc.co_so) q.set("co_so", loc.co_so);
  if (loc.loai) q.set("loai", loc.loai);
  if (nhom) q.set("nhom", nhom);
  return `/hoa-don?${q}`;
}

/** Khoản NỢ không có phiếu thu (khách ghi nợ chưa trả đồng nào) → danh sách phiếu
 *  rỗng; mở thẳng tab Việc tồn đã lọc đúng nhóm (G4a nối màn, 14/10/2026). */
function linkViecTon(loc: LocBaoCao | undefined, nhom: "no_khach" | "no_phong_kham" | "HOAN_CHUA_XONG"): string | undefined {
  if (!loc) return undefined;
  const q = new URLSearchParams({ tab: "viec-ton", viec: nhom });
  if (loc.co_so) q.set("co_so", loc.co_so);
  return `/hoa-don?${q}`;
}

function Nhom({ ten, children }: { ten: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="bg-surface-muted px-3 py-3 text-body font-medium text-ink-muted">{ten}</h3>
      <dl>{children}</dl>
    </section>
  );
}

const dem = (n: number | undefined, donVi: string) => n == null ? undefined : `${n.toLocaleString("vi-VN")} ${donVi}`;

export default function TomTatCuoiNgay({ data, dangTai, dayDu = false, loc }: {
  data: DuLieuTomTat | null; dangTai: boolean; dayDu?: boolean; loc?: LocBaoCao;
}) {
  const [mo, setMo] = useState<Mo | null>(null);
  const dt = data?.tai_chinh?.dong_tien;
  const tien = (n?: number) => n == null ? (dangTai ? "…" : "—") : `${n.toLocaleString("vi-VN")}đ`;
  const canHoan = data?.can_xu_ly?.hoan_cho;
  const url = (cua: string, them: Record<string, string> = {}) =>
    `/api/reports/cuoi-ngay/${cua}?${new URLSearchParams({ ...loc, ...them })}`;
  // Bấm được khi đã có số và biết đang lọc gì; danh sách mở ra đọc đúng bộ lọc ấy.
  const bam = (m: Mo) => data && loc ? () => setMo(m) : undefined;
  // Chỉ trình bày các nhóm máy chủ trả về; thiếu dữ liệu thì không giả thành 0.
  const hinhThuc = data?.theo_hinh_thuc.length
    ? data.theo_hinh_thuc
    : [{ ma: "CASH", ten: "Tiền mặt" }, { ma: "TRANSFER", ten: "Chuyển khoản" }];
  return (
    <>
    <section aria-label="Tóm tắt báo cáo cuối ngày" aria-busy={dangTai} className="bg-surface">
      {dangTai ? <p role="status" className="px-3 py-2 text-meta text-ink-muted">Đang tải báo cáo…</p> : null}
      <Nhom ten="Tổng kết thu">
        <Dong nhan="Tổng thu" giaTri={tien(data?.tong.thuc_thu)} noiBat dem={dem(data?.tong.so_phieu_thu, "phiếu")}
          onBam={bam({ loai: "tien", tieuDe: "Tổng thu", o: "thuc_thu" })} />
        {(["dich_vu", "thuoc"] as const).map(ma => {
          const nhom = data?.theo_loai.find(o => o.ma === ma);
          const ten = ma === "dich_vu" ? "Dịch vụ" : "Thuốc / vật tư";
          return <Dong key={ma} nhan={ten} giaTri={tien(nhom?.thuc_thu)} dem={dem(nhom?.so_phieu, "phiếu")}
            onBam={bam({ loai: "tien", tieuDe: ten, o: "thuc_thu", kind: ma })} />;
        })}
      </Nhom>
      <Nhom ten="Phương thức thanh toán">
        {hinhThuc.map(o => (
          <div key={o.ma}>
            <Dong nhan={o.ten} giaTri={tien("thuc_thu" in o ? o.thuc_thu : undefined)} dem={"so_phieu" in o ? dem(o.so_phieu, "phiếu") : undefined}
              onBam={bam({ loai: "tien", tieuDe: o.ten, o: "thuc_thu", hinhThuc: o.ma })} />
            {o.ma === "TRANSFER" && (data?.theo_tai_khoan?.length ?? 0) > 0 ? (
              <ul aria-label="Chuyển khoản theo tài khoản" className="border-b border-hairline pb-2">
                {data?.theo_tai_khoan?.map(t => (
                  <li key={t.id ?? "chua"} className="flex items-center justify-between gap-4 px-3 py-1 pl-6 text-meta text-ink-muted">
                    <span className="min-w-0">{t.ten}</span>
                    <span className="shrink-0 text-right tabular-nums">
                      <SoBam nhan={t.ten} o={{ so: t.thuc_thu, onBam: bam({ loai: "tien", tieuDe: `Chuyển khoản, ${t.ten}`, o: "thuc_thu", hinhThuc: "TRANSFER", taiKhoan: t.id ?? "" }) }} />
                      {t.so_phieu == null ? null : ` · ${dem(t.so_phieu, "phiếu")}`}
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ))}
      </Nhom>
      {dayDu ? <Nhom ten="Dòng tiền">
        {/* Thực thu = Tổng thu về − Trả lại − Nợ − Giảm giá + Nợ thu được (máy chủ tính). */}
        <MucDongTien nhan="Tổng thu về" tong={dt?.dong_tien_vao} tmCk={dt?.tien_thu} tienTo="Tiền thu:" href={linkHoaDon(loc)} tien={tien}
          dem={dem(dt?.so_phieu?.thu, "phiếu")}
          giaiThich="Giá trị dịch vụ, thuốc dùng trong ngày, giá trước giảm, kể cả phần khách còn nợ" />
        <MucDongTien nhan="Trả lại tiền khách hàng" tong={dt?.tra_lai.tong} tmCk={dt?.tra_lai} href={linkHoaDon(loc, "hoan_tien")} tien={tien}
          dem={dem(dt?.so_phieu?.tra_lai, "khoản")} onBam={bam({ loai: "tien", tieuDe: "Trả lại tiền khách hàng", o: "hoan" })}
          giaiThich="Tiền hoàn thật cho khách" />
        <MucDongTien nhan="Nợ" tong={dt?.no} href={linkViecTon(loc, "no_khach")} nhanLink="Xem khách nợ" tien={tien}
          dem={dem(dt?.so_phieu?.no, "lượt")} giaiThich="Phần khách chưa trả khi ra về" />
        <MucDongTien nhan="Giảm giá" tong={dt?.giam_gia} href={linkHoaDon(loc, "giam_gia")} tien={tien}
          dem={dem(dt?.so_phieu?.giam_gia, "phiếu")} giaiThich="Số tiền bớt cho khách"
          phu={dt?.mien_phi && dt.mien_phi.so_phieu > 0 ? `Trong đó miễn phí cả phiếu: ${tien(dt.mien_phi.so_tien)} · ${dem(dt.mien_phi.so_phieu, "phiếu")}` : undefined} />
        <MucDongTien nhan="Nợ thu được" tong={dt?.no_thu_duoc.tong} tmCk={dt?.no_thu_duoc} tien={tien}
          dem={dem(dt?.so_phieu?.no_thu_duoc, "lần trả")}
          onBam={dt && !loc?.loai ? bam({ loai: "tra_no", tieuDe: "Nợ thu được", url: url("no-thu-duoc") }) : undefined}
          giaiThich="Nợ của ngày trước, khách trả trong ngày đang xem" />
        <MucDongTien nhan="Thực thu" tong={dt?.thuc_thu.tong} tmCk={dt?.thuc_thu} href={linkHoaDon(loc)} tien={tien} noiBat
          onBam={bam({ loai: "tien", tieuDe: "Thực thu", o: "thuc_thu" })} />
        <MucDongTien nhan="Doanh thu thuần" tong={dt?.doanh_thu_thuan} tien={tien}
          href={loc && loc.tu === loc.den ? `/reports?${new URLSearchParams({ tab: "hang-hoa", ngay: loc.tu })}` : undefined} nhanLink="Xem từng dịch vụ, thuốc"
          giaiThich="Dịch vụ tính lúc làm xong, thuốc tính lúc thu; đã trừ giảm giá và trả lại, kể cả phần khách còn nợ" />
        {data?.tai_chinh?.khach_no_ky ? (
          <MucDongTien nhan="Khách còn nợ cuối ngày" tong={data.tai_chinh.khach_no_ky.cuoi} href={linkViecTon(loc, "no_khach")} nhanLink="Xem khách nợ" tien={tien}
            giaiThich={`Khách đã về còn nợ, tính tới cuối ngày đang xem (đầu ngày ${tien(data.tai_chinh.khach_no_ky.dau)})`} />
        ) : null}
        {canHoan ? (
          <MucDongTien nhan="Tiền cần hoàn khách" tong={canHoan.so_tien} dem={dem(canHoan.so_phieu, "phiếu")}
            href={linkViecTon(loc, "HOAN_CHUA_XONG")} nhanLink="Xem khoản chờ hoàn" tien={tien}
            giaiThich="Phiếu hoàn đã lập, chưa trả tiền cho khách. Tính tới hiện tại, không theo ngày đang xem" />
        ) : null}
        {dt?.phieu_huy ? (
          <MucDongTien nhan="Phiếu huỷ" tong={dt.phieu_huy.tong}
            giaTri={`${dt.phieu_huy.so_phieu.toLocaleString("vi-VN")} phiếu · ${tien(dt.phieu_huy.tong)}`}
            href={dt.phieu_huy.so_phieu > 0 ? linkHoaDon(loc, "phieu_huy") : undefined} tien={tien}
            giaiThich="Lần thu bấm nhầm đã gạch đi. Không phải tiền trả khách, đã trừ ở Tiền thu" />
        ) : null}
        {dt && dt.hoan_cho > 0 ? (
          <p className="px-3 py-2 text-meta text-ink-muted">Còn {tien(dt.hoan_cho)} hoàn tiền đang chờ — chưa trừ vào Trả lại.</p>
        ) : null}
        {dt?.ck_cho_da_huy && dt.ck_cho_da_huy.so_lan > 0 ? (
          <p className="px-3 py-2 text-meta text-ink-muted">
            {dt.ck_cho_da_huy.so_lan} lần chờ chuyển khoản đã huỷ ({tien(dt.ck_cho_da_huy.tong)}), không tính là đã thu.{" "}
            <a href={linkHoaDon(loc, "ck_da_huy")} className="text-brand-700 underline-offset-2 hover:underline print:hidden">Xem</a>
          </p>
        ) : null}
        {dt ? (
          <p className="px-3 py-2 text-meta text-ink-muted">
            <a href={linkHoaDon(loc, "khong_dung")} className="text-brand-700 underline-offset-2 hover:underline print:hidden">Xem hoá đơn không đúng (huỷ, hoàn, đổi hình thức)</a>
            {" · "}
            <a href={linkHoaDon(loc, "dang_do")} className="text-brand-700 underline-offset-2 hover:underline print:hidden">Còn dang dở (nợ, chưa làm, cần kiểm tra)</a>
          </p>
        ) : null}
      </Nhom> : null}
      <Nhom ten="Phiếu thu">
        <Dong nhan="Phiếu thu" giaTri={data?.tong.so_phieu_thu == null ? dangTai ? "…" : "—" : data.tong.so_phieu_thu.toLocaleString("vi-VN")} />
      </Nhom>
      {data?.theo_thu_ngan?.length ? (
        <div className="px-3 py-3"><BangThuNgan ds={data.theo_thu_ngan} onMo={m => bam(m)?.()} /></div>
      ) : null}

      {data && data.tong.so_phieu_thu === 0 && data.tong.thu === 0 && data.tong.huy === 0 && data.tong.hoan === 0 ? (
        <p className="px-3 pb-3 text-body text-ink-muted">Chưa có khoản thu trong khoảng đã chọn.</p>
      ) : null}
    </section>
    {mo && loc ? (
      <HopTruyNguon mo={mo} tu={loc.tu} den={loc.den} onDong={() => setMo(null)} cuaTien={them => url("dong", them)} />
    ) : null}
    </>
  );
}
