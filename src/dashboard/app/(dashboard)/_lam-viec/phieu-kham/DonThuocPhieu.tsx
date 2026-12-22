"use client";

// Mục E — CHỈ ĐỊNH ĐIỀU TRỊ (đơn thuốc).
//
// Nguồn: *"E là nơi duy nhất ghi thuốc thực tế của đơn"*. Đơn thuốc đã có chỗ
// giữ riêng (bảng `prescription`, có luồng bác sĩ duyệt bản nháp của thư ký và
// có kho cấp phát). Phiếu KHÔNG giữ bản sao thứ hai — nên component này ĐIỀU
// KHIỂN TỪ NGOÀI: nó nhận `dong` và báo `onDoi`, còn ghi xuống đâu là việc của
// Bàn khám (đường ghi đơn thuốc sẵn có). Không truyền `onDoi` = chỉ đọc.
//
// Chọn thuốc từ danh mục gợi ý thì cách dùng / lưu ý được điền sẵn, bác sĩ sửa
// được. Danh mục gợi ý là NHÃN của tài liệu nguồn: dòng nào chưa gắn thuốc kho
// (`drug_catalog_id` trống) thì nói ra — chưa thu tiền, chưa cấp được — chứ
// không tự dò tên để gắn.
//
// Mỗi thuốc có ĐƠN GIÁ + THÀNH TIỀN do máy chủ trả (`don_gia`, `thanh_tien` — cùng
// hàm với hoá đơn); ĐVT là CHỮ khi kho có ĐVT (đơn vị mẹ, chưa khai mẹ thì gốc).
//
// Không còn dòng gõ tự do (30/11): máy chủ từ chối tên lạ (422). BÀN KHÁM KÊ ĐƯỢC
// THUỐC HẾT HÀNG (Tuyền 03/12): ô chọn hiện mọi thuốc danh mục, thuốc hết ở cả kho
// lẫn quầy mang chip cảnh báo. Quầy (`chonDonViLuon`) vẫn chỉ hiện thuốc có hàng.
//
// LIỀU × SỐ NGÀY (Tuyền 03/12, chỉ bàn khám — có `visitId`): bác sĩ khai Liều dùng (số
// thuốc uống 1 ngày) + Số ngày; đủ cả hai thì Số lượng do MÁY CHỦ tính lúc tự lưu
// (`cach_dung_db.chuan_hoa_dong`) — ô Số lượng/ĐVT chỉ đọc, màn KHÔNG tự nhân. Để trống
// liều (thuốc bôi / gel / xịt) thì nhập số lượng tay như cũ.

import { useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import { INPUT } from "../../form-ui";
import ODonVi from "../../ODonVi";
import ChipHetKhoQuay from "./ChipHetKhoQuay";
import MauDonGoiY, { ChuNut, NUT_HANG } from "./MauDonGoiY";
import {
  dongTuMau,
  locMauThuoc,
  tienVn,
  type DongThuoc,
  type MauThuoc,
} from "@/lib/phieu-kham";
import { boTienCu } from "@/lib/tien-dong-thuoc";
import { bamNutKho } from "@/lib/mau-don";

// CÁCH DÙNG CẦN CHỖ (Tuyền 27/09/2026: "cho thêm không gian cho cách dùng
// thuốc"). Bảng sáu cột chia đều cắt "Uống 1 viên sau ăn sáng, 1 viên sau ăn
// tối, trong 7 ngày" còn vài chữ — và cột trái phiếu khám chỉ rộng ~600–780px
// nên bảng MỘT hàng không bao giờ đủ chỗ. Mỗi thuốc nay HAI hàng: trên là thuốc
// · đường dùng · số lượng · ĐVT · đơn giá; dưới là Cách dùng (⅔) + Lưu ý (⅓), ô
// nhiều dòng tự giãn theo chữ. Điện thoại: mọi ô xếp dọc.

/** Ô nhiều dòng tự giãn theo chữ (CSS field-sizing) — tối thiểu 2 dòng. */
const O_DAI = `${INPUT} min-h-16 resize-y [field-sizing:content] sm:min-h-16`;
/** Ô chữ (không gõ) cao bằng ô nhập ở cùng hàng. */
const O_CHU = "flex min-h-9 items-center text-body text-ink";
const NHAN = "block text-meta text-ink-muted";

const bo = (x: string) => x.trim().toLowerCase();

export default function DonThuocPhieu({
  dong,
  mauThuoc,
  onDoi,
  tuKhoaDau,
  visitId,
  chonDonViLuon = false,
}: {
  /** Quầy thu: luôn CHỌN đơn vị của kho (kể cả thuốc một đơn vị / chưa khai), không
   *  rơi xuống ô gõ ĐVT tự do. Bàn khám: chỉ hiện ô chọn khi thuốc có nhiều đơn vị. */
  chonDonViLuon?: boolean;
  /** Có = màn bác sĩ (bàn khám / tư vấn): kê theo Liều dùng × Số ngày (03/12). */
  visitId?: string;
  dong: DongThuoc[];
  mauThuoc: MauThuoc[];
  /** Không truyền = chỉ đọc (hồ sơ đã chốt, hoặc chưa nối đường ghi đơn). */
  onDoi?: (dong: DongThuoc[]) => void;
  /** Mở sẵn danh mục với từ khoá này (quầy bán lẻ: chọn thuốc kho thay cho dòng đơn
   *  cũ chưa gắn thuốc kho). Đổi từ khoá = dựng lại component bằng `key`. */
  tuKhoaDau?: string;
}) {
  const [tu, setTu] = useState(tuKhoaDau ?? "");
  const [moDanhMuc, setMoDanhMuc] = useState(!!tuKhoaDau);
  // Quầy: ô chọn chỉ có thuốc đang có hàng. Bàn khám: thuốc đã có lô ở kho / quầy
  // (lô về 0 vẫn hiện, kèm chip hết) — không phải cả danh mục (Tuyền 03/12). Cả hai
  // cờ do máy chủ tính, máy chủ chặn lại lúc lưu.
  const chon = useMemo(
    () => mauThuoc.filter((m) => (chonDonViLuon ? m.con_hang : m.co_o_kho_quay)),
    [mauThuoc, chonDonViLuon],
  );
  const loc = useMemo(() => locMauThuoc(chon, tu), [chon, tu]);
  const chiDoc = !onDoi;
  const banKham = !!visitId;
  // Bàn khám: hàng trên Thuốc · Đường dùng · Đơn giá, hàng dưới Liều · Số ngày · Số lượng
  // · ĐVT. Quầy giữ một hàng Thuốc · Đường dùng · Số lượng · ĐVT · Đơn giá như cũ.
  const o2 = banKham ? "sm:col-span-3" : "sm:col-span-2";

  const sua = (i: number, ma: keyof DongThuoc, v: string) =>
    onDoi?.(dong.map((d, j) => (j === i ? boTienCu({ ...d, [ma]: v }, ma) : d)));

  const oNhap = (
    i: number,
    d: DongThuoc,
    ma: keyof DongThuoc,
    ten: string,
    lop: string,
    dai = false,
    kieuSo?: "decimal" | "numeric",
  ) => (
    <label key={ma} className={`${NHAN} ${lop}`}>
      {ten}
      {dai ? (
        <textarea
          rows={2}
          value={String(d[ma] ?? "")}
          disabled={chiDoc}
          onChange={(e) => sua(i, ma, e.target.value)}
          className={O_DAI}
        />
      ) : (
        <input
          value={String(d[ma] ?? "")}
          disabled={chiDoc}
          inputMode={kieuSo}
          onChange={(e) => sua(i, ma, e.target.value)}
          className={INPUT}
        />
      )}
    </label>
  );

  // Bàn khám (có visitId): nút kho đứng đầu hàng nút mẫu đơn, cùng cỡ; `dangKhop` =
  // mẫu đơn đang khớp (MauDonGoiY tính) → bấm kho là đơn về trống. Quầy thu không có
  // mẫu → giữ nút nhỏ một dòng như cũ.
  const nutKho = (dangKhop: string | null) => (
    <Button
      type="button"
      size={visitId ? "md" : "sm"}
      className={visitId ? NUT_HANG : ""}
      variant={moDanhMuc && !dangKhop ? "soft" : "secondary"}
      aria-expanded={moDanhMuc}
      onClick={() => {
        const kq = bamNutKho(dangKhop, moDanhMuc);
        if (kq.xoaDon) onDoi?.([]);
        setMoDanhMuc(kq.mo);
      }}
    >
      {visitId ? (
        <ChuNut ten="Thuốc có ở kho / quầy" phu={`${chon.length} thuốc · thêm tuỳ ý`} xuongDong />
      ) : (
        `Thuốc có ở kho / quầy (${chon.length})`
      )}
    </Button>
  );

  return (
    <div className="space-y-3">
      {!chiDoc ? (
        <div className="space-y-2">
          {visitId && onDoi ? (
            <MauDonGoiY visitId={visitId} dong={dong} mauThuoc={mauThuoc} onDoi={onDoi} nutKho={nutKho} />
          ) : (
            <div className="flex flex-wrap gap-2">{nutKho(null)}</div>
          )}
          {moDanhMuc ? (
            <div className="space-y-2 rounded-card border border-hairline p-3">
              <input
                type="search"
                value={tu}
                onChange={(e) => setTu(e.target.value)}
                placeholder="Tìm tên thuốc / đường dùng…"
                className={INPUT}
              />
              <ul className="grid max-h-64 grid-cols-1 gap-1 overflow-y-auto sm:grid-cols-2">
                {loc.map((m) => (
                  <li key={m.ma}>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      className="w-full"
                      onClick={() => onDoi?.([...dong, dongTuMau(m)])}
                    >
                      <span className="min-w-0 flex-1 truncate text-left font-medium text-ink">
                        {m.ten_kho || m.nhan_nguon}
                        <span className="ml-2 font-normal text-ink-muted">{m.type}</span>
                      </span>
                      {/* Tồn cơ sở + giá kho cạnh tên ("còn 3 hộp · 12.000 đ/hộp", 26/11). */}
                      <span className="shrink-0 tabular-nums text-ink-muted">
                        {m.ton_chu ? <span className={m.con_hang ? "text-success" : "text-ink-faint"}>{m.ton_chu} · </span> : null}
                        {m.drug_catalog_id && m.gia != null
                          ? `${tienVn(m.gia)}${m.unit ? `/${m.unit}` : ""}`
                          : "chưa có giá"}
                      </span>
                    </Button>
                    {/* Dòng riêng dưới tên — chung hàng thì chip đè mất tên ở ô hẹp. */}
                    <ChipHetKhoQuay het={m.het_ca_kho_quay} />
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}

      {dong.length === 0 ? (
        <p className="text-body text-ink-faint">
          {visitId && !chiDoc ? "Chưa chọn thuốc — bấm một mẫu ở trên, hoặc mở kho để thêm từng thuốc." : "Chưa chọn thuốc."}
        </p>
      ) : null}
      {dong.length > 0 ? (
        <ol className="space-y-2">
          {dong.map((d, i) => {
            const coKho = !!d.drug_catalog_id;
            // ĐVT là CHỮ khi kho có ĐVT và dòng đang dùng đúng ĐVT ấy; đơn cũ
            // ghi ĐVT khác thì vẫn cho sửa (để bác sĩ chữa cho khớp kho).
            const dvtChu = !!d.dvt_kho && (!d.don_vi.trim() || bo(d.don_vi) === bo(d.dvt_kho));
            // Thuốc nhiều đơn vị bán: chọn đơn vị ngay ở dòng, giá theo đơn vị đó (máy
            // chủ trả sẵn trong danh mục). Thành tiền: máy chủ tính cho dòng đã lưu
            // (`thanh_tien`) — màn không nhân giá.
            const mauKho = coKho ? mauThuoc.find((m) => m.drug_catalog_id === d.drug_catalog_id) : undefined;
            const cacDv = mauKho?.cac_don_vi ?? [];
            // "hộp (60 viên)": quy cách từ khối đơn vị con của Danh mục (Tuyền 26/11).
            const qc = mauKho?.quy_cach ? ` (${mauKho.quy_cach})` : "";
            const chonDv = !chiDoc && coKho && (cacDv.length > 1 || chonDonViLuon);
            const dv = cacDv.find((x) => bo(x.don_vi) === bo(d.don_vi));
            const giaDv = d.thanh_tien != null ? d.don_gia : (dv?.gia ?? d.don_gia);
            const tien = d.thanh_tien ?? null;
            // Đủ liều + số ngày: số lượng / ĐVT là của MÁY CHỦ (chỉ đọc). Ô còn trống
            // hay gõ dở thì máy chủ không tính — ô số lượng mở như cũ.
            const mayTinh = banKham && coKho && !!d.lieu_ngay?.trim() && !!d.so_ngay?.trim();
            const dvLieu = mauKho?.don_vi_lieu || d.dvt_kho || "";
            const oSoLuong = mayTinh ? (
              <div key="so_luong" className={`${NHAN} ${o2}`}>
                Số lượng (= liều × ngày)
                <p className={`${O_CHU} tabular-nums`} title="Máy tính: liều × số ngày, làm tròn lên">
                  {d.so_luong || "…"}
                </p>
              </div>
            ) : (
              oNhap(i, d, "so_luong", "Số lượng", o2)
            );
            const oDvt = mayTinh ? (
              <div className={`${NHAN} ${o2}`}>
                ĐVT
                <p className={O_CHU}>{d.don_vi || d.dvt_kho}</p>
              </div>
            ) : chonDv ? (
              <div className={`${NHAN} ${o2}`}>
                ĐVT
                <ODonVi
                  value={d.don_vi}
                  onChange={(v) => sua(i, "don_vi", v)}
                  cuaThuoc={cacDv.map((x) => x.don_vi)}
                  ariaLabel={`Đơn vị ${d.ten_thuoc}`}
                />
                {qc && bo(d.don_vi || d.dvt_kho || "") === bo(d.dvt_kho || "") ? (
                  <span className="text-meta text-ink-muted">1 {d.dvt_kho}{qc.replace(/[()]/g, " = ")}</span>
                ) : null}
              </div>
            ) : dvtChu ? (
              <div className={`${NHAN} ${o2}`}>
                ĐVT
                <p className={O_CHU}>
                  {d.dvt_kho}
                  {qc}
                </p>
              </div>
            ) : (
              oNhap(i, d, "don_vi", d.dvt_kho ? `ĐVT (kho: ${d.dvt_kho})` : "ĐVT", o2)
            );
            const oGia = (
              <div className={`${NHAN} ${banKham ? "sm:col-span-3" : "sm:col-span-2"} sm:text-right`}>
                Đơn giá
                <p className="flex min-h-9 flex-col justify-center tabular-nums">
                  {giaDv != null ? (
                    <>
                      <span className="text-body text-ink">{tienVn(giaDv)}</span>
                      {tien != null ? (
                        <span className="text-meta text-ink-muted">= {tienVn(tien)}</span>
                      ) : null}
                    </>
                  ) : (
                    <span className="text-body text-ink-faint">chưa có giá</span>
                  )}
                </p>
              </div>
            );
            return (
              <li
                key={`${d.mau_ma ?? "tu-do"}-${i}`}
                className="rounded-card border border-hairline bg-surface p-3"
              >
                <div className="mb-2 flex items-center gap-2">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-50 text-meta font-semibold text-brand-700">
                    {i + 1}
                  </span>
                  {d.so_luong_do_thu_ngan ? (
                    <Chip
                      tone="brand"
                      title={
                        d.so_luong_ke_goc
                          ? `Bác sĩ kê ${d.so_luong_ke_goc} — quầy thu thuốc đã sửa lúc thu`
                          : "Bác sĩ để trống số lượng — quầy thu thuốc đã điền lúc thu"
                      }
                    >
                      {d.so_luong_ke_goc
                        ? `SL do thu ngân sửa (bác sĩ kê ${d.so_luong_ke_goc})`
                        : "SL do thu ngân điền"}
                    </Chip>
                  ) : null}
                  {!coKho ? (
                    d.mau_ma ? (
                      <Chip tone="warning">Chưa gắn thuốc kho</Chip>
                    ) : (
                      <Chip tone="neutral" title="Không có trong kho — quầy chưa thu / cấp được">
                        Ngoài danh mục
                      </Chip>
                    )
                  ) : null}
                  {!chiDoc ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      className="ml-auto"
                      onClick={() => onDoi?.(dong.filter((_, j) => j !== i))}
                    >
                      Bỏ thuốc này
                    </Button>
                  ) : null}
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-12">
                  {/* Tên là của kho, không gõ lại (đổi thuốc = bỏ dòng, chọn thuốc khác). Dòng
                      cũ gõ tay không mã vẫn sửa số / cách dùng được, không đổi tên (30/11). */}
                  <div className={`${NHAN} ${banKham ? "sm:col-span-6" : "sm:col-span-4"}`}>
                    Thuốc
                    <p className={`${O_CHU} font-medium`}>{d.ten_thuoc}</p>
                  </div>
                  {oNhap(i, d, "duong_dung", "Đường dùng", o2)}
                  {banKham ? (
                    <>
                      {oGia}
                      {oNhap(i, d, "lieu_ngay", `Liều dùng (${dvLieu || "số thuốc"}/ngày)`, o2, false, "decimal")}
                      {oNhap(i, d, "so_ngay", "Số ngày", o2, false, "numeric")}
                      {oSoLuong}
                      {oDvt}
                    </>
                  ) : (
                    <>
                      {oSoLuong}
                      {oDvt}
                      {oGia}
                    </>
                  )}
                  {oNhap(i, d, "cach_dung", "Cách dùng", "sm:col-span-8", true)}
                  {oNhap(i, d, "luu_y", "Lưu ý", "sm:col-span-4", true)}
                </div>
              </li>
            );
          })}
        </ol>
      ) : null}
    </div>
  );
}
