"""Dòng tiền — tiền thật vào trừ tiền thật ra, theo GIỜ XẢY RA của từng việc.

Một luật cho mọi màn (kế hoạch tài chính mục 6, chặng 1):
- tiền mặt tính lúc thu; chuyển khoản tính lúc xác minh tiền về (``paid_at``) —
  lần chờ chưa về, lần chờ bị huỷ (CANCELLED) không là tiền;
- trả trộn tiền mặt + chuyển khoản: phần tiền mặt vào két lúc LẬP phiếu, của người
  lập, không đợi chuyển khoản; huỷ lần chờ thì phần ấy ra lúc huỷ;
- huỷ phiếu tính lúc huỷ (``closed_at``), chỉ phần CHƯA hoàn (hoàn rồi huỷ thì két
  không giảm hai lần — ``huy_rong_theo_phan``);
- hoàn tính lúc chi xong (``completed_at``); phiếu hoàn còn chờ không là tiền ra;
- đổi hình thức thu tính NGÀY ĐỔI: ngày thu giữ hình thức lúc thu, ngày đổi ghi
  "− hình thức cũ, + hình thức mới". Tổng không đổi, số ngày cũ không đổi;
- trả bằng ví (``VI``, 3c) không phải tiền thật — tiền đã vào két ở lần thu gốc:
  lần thu ấy và việc huỷ nó không sinh khoản nào. Hoàn từ ví là tiền thật ra.

Mỗi hàm đọc khác (báo cáo cuối ngày, lịch sử quầy, danh sách hoá đơn, chốt ca)
gom từ ``su_viec_tien`` — không tự lọc bảng tiền theo luật riêng.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import asyncpg

from clinicai.core.clock import doc_moc_gio
from clinicai.services.phan_thu import (
    TRA_VI,
    chuan_hinh_thuc,
    doc_phan_db,
    huy_rong_theo_phan,
)
from clinicai.services.tai_chinh.doc.giu_tien_mat import GiuTienMat

#: DOI_TAI_KHOAN (1c): cùng chuyển khoản, tiền dời từ tài khoản cũ sang mới — cặp
#: −/+ cùng giờ, tổng 0; vào ô ``doi`` như đổi hình thức.
LoaiTien = Literal["THU", "DOI_HINH_THUC", "DOI_TAI_KHOAN", "HUY", "HOAN"]


@dataclass(frozen=True)
class SuViecTien:
    """Một khoản tiền vào (+) hoặc ra (−) của một hình thức, tại một giờ."""

    loai: LoaiTien
    luc: datetime
    so_tien: int
    hinh_thuc: str | None
    tai_khoan_id: str | None
    payment_cycle_id: str
    refund_id: str | None
    visit_id: str | None
    kind: str
    boi: str | None
    #: Cơ sở của lượt (``coalesce(v.location_id, lịch hẹn)``) — báo cáo tách cơ sở.
    co_so: str | None = None
    #: Ai cầm khoản này lúc thu (dòng hoàn: ``None``). Lần trả trộn: tiền mặt
    #: đưa lúc lập phiếu của người LẬP, phần về sau của người xác minh (giu_tien_mat).
    nguoi_giu: str | None = None


Phan = list[tuple[str | None, int]]
#: (từ lúc — ``None`` = lúc thu, phần thu, ai đổi)
BanPhan = tuple[datetime | None, Phan, str | None]


def _cac_lan_doi_db(raw: object) -> list[Mapping[str, Any]]:
    """jsonb các lần đổi hình thức (``_LAN_THU_SQL.doi``), theo thứ tự ghi."""
    ds = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    return [d for d in ds if isinstance(d, Mapping)] if isinstance(ds, list) else []


def _phien_ban(lan: Mapping[str, Any]) -> list[BanPhan]:
    """Các bản "phần thu" của một lần thu theo thời gian: (từ lúc, phần, ai đổi).
    Bản đầu là lúc thu (``None`` = từ đầu); mỗi lần đổi hình thức thêm một bản."""
    so = int(lan["amount"])
    goc: Phan = [(p["hinh_thuc"], p["so_tien"]) for p in doc_phan_db(lan["phan"])] or [
        (chuan_hinh_thuc(lan["method"]), so)
    ]
    ds: list[BanPhan] = [(None, goc, None)]
    for d in _cac_lan_doi_db(lan["doi"]):
        luc = doc_moc_gio(d.get("luc"))
        if luc is None:
            continue  # cột NOT NULL; dòng jsonb hỏng thì bỏ, không ném
        if d.get("tien_mat") is not None:
            moi: Phan = [
                ("CASH", int(d["tien_mat"])),
                ("TRANSFER", int(d.get("chuyen_khoan") or 0)),
            ]
        else:
            moi = [(chuan_hinh_thuc(d.get("method_moi")), so)]
        ds.append((luc, moi, d.get("boi")))
    return ds


def _ban_luc(ds: Sequence[BanPhan], t: datetime, *, ca_t: bool = True) -> Phan:
    return [p for luc, p, _ in ds if luc is None or luc < t or (ca_t and luc == t)][-1]


#: (lúc đổi, tài khoản cũ, tài khoản mới) — sổ ``payment_cycle_doi_tai_khoan``.
DoiTk = tuple[datetime, str | None, str | None]


def _doi_tai_khoan(raw: object) -> list[DoiTk]:
    out: list[DoiTk] = []
    for d in _cac_lan_doi_db(raw):
        luc = doc_moc_gio(d.get("luc"))
        if luc is not None:  # cột NOT NULL; jsonb hỏng thì bỏ, không ném
            out.append((luc, d.get("cu"), d.get("moi")))
    return out


def _tai_khoan_luc(lan: Mapping[str, Any], ds: Sequence[DoiTk], t: datetime) -> Any:
    """Tài khoản nhận LÚC ``t``: lần đổi đầu tiên SAU ``t`` giữ tài khoản cũ; không
    có thì là tài khoản hiện tại. Đổi đúng giờ ``t`` (cùng giao dịch) đã có hiệu lực."""
    return next((cu for luc, cu, _ in ds if luc > t), lan.get("tai_khoan_id"))


def _tien_theo_hinh_thuc(p: Phan) -> dict[str | None, int]:
    o: dict[str | None, int] = {}
    for ht, so in p:
        o[ht] = o.get(ht, 0) + so
    return o


def tien_mat_truoc(lan: Mapping[str, Any], goc: Phan) -> int:
    """Phần tiền mặt đã vào két từ lúc lập phiếu, trước khi chuyển khoản về. 0 = lần
    thu một hình thức, hoặc tiền về ngay lúc lập. Thuần."""
    lap, thu = lan.get("created_at"), lan["paid_at"]
    o = _tien_theo_hinh_thuc(goc)
    if lap is None or not o.get("TRANSFER") or (thu is not None and lap >= thu):
        return 0
    return o.get("CASH", 0)


def _bot_tien_mat(phan: Phan, truoc: int) -> Phan:
    """Các phần còn phải ghi lúc tiền về: bớt tiền mặt đã ghi từ lúc lập phiếu."""
    return [(ht, so - truoc if ht == "CASH" else so) for ht, so in phan]


def _huy_rong(lan: Mapping[str, Any], phan: Phan) -> Phan:
    """Tiền rời két khi huỷ phiếu, theo từng phần: chỉ phần chưa hoàn."""
    _, ra = huy_rong_theo_phan(
        int(lan["amount"]),
        [{"hinh_thuc": ht, "so_tien": so} for ht, so in phan],
        int(lan["da_hoan"]),
        int(lan["da_hoan_tm"]),
    )
    return [(ht, con) for (ht, _), con in zip(phan, ra, strict=True)]


def su_viec_cua_lan_thu(
    lan: Mapping[str, Any], tu: datetime, den: datetime
) -> list[SuViecTien]:
    """Tiền của MỘT lần thu rơi vào ``[tu, den)``. Thuần — chỉ đọc ``lan``."""
    if lan.get("method") == TRA_VI:
        return []
    ds = _phien_ban(lan)
    doi_tk = _doi_tai_khoan(lan.get("doi_tk"))
    truoc = tien_mat_truoc(lan, ds[0][1])  # 0 thì ``ghi`` bỏ qua
    giu, nguoi_lap = GiuTienMat(truoc), lan.get("nguoi_lap")
    tra: list[SuViecTien] = []

    def ghi(
        loai: LoaiTien,
        luc: datetime | None,
        ht: str | None,
        so: int,
        boi: Any,
        tk: Any = None,
        cam: Any = lan.get("nguoi_thu"),
    ) -> None:
        if so and luc is not None and tu <= luc < den:
            if ht == "TRANSFER" and loai != "DOI_TAI_KHOAN":
                tk = _tai_khoan_luc(lan, doi_tk, luc)
            tra.append(
                SuViecTien(
                    loai,
                    luc,
                    so,
                    ht,
                    tk,
                    str(lan["id"]),
                    None,
                    lan["visit_id"],
                    str(lan["kind"]),
                    boi,
                    lan.get("co_so"),
                    cam,
                )
            )

    def ghi_tach(
        loai: LoaiTien, luc: datetime, ht: str | None, so: int, boi: Any, sau: int
    ) -> None:
        """Tiền mặt tách theo người cầm; ``sau`` = phần còn lại của hình thức ấy."""
        cua_lap = giu.tach(ht, so, sau)
        ghi(loai, luc, ht, cua_lap, boi, cam=nguoi_lap)
        ghi(loai, luc, ht, so - cua_lap, boi)

    ghi("THU", lan.get("created_at"), "CASH", truoc, nguoi_lap, cam=nguoi_lap)
    if lan["paid_at"] is None:
        huy_cho = lan["closed_at"] if lan["status"] == "CANCELLED" else None
        ghi("HUY", huy_cho, "CASH", -truoc, lan["nguoi_huy"], cam=nguoi_lap)
        return tra
    thu: datetime = lan["paid_at"]
    for ht, so in _bot_tien_mat(_ban_luc(ds, thu), truoc):
        ghi_tach("THU", thu, ht, so, lan["nguoi_thu"], truoc + so)
    huy: datetime | None = lan["closed_at"] if lan["status"] == "VOIDED" else None
    for i in range(1, len(ds)):
        luc = ds[i][0]
        # Đổi lúc tiền chưa về / sau khi huỷ: không có tiền nào dời. Cận dùng cùng
        # phía với ``_ban_luc`` (luc <= t) để bản đổi đúng giờ thu đã nằm trong
        # dòng THU, bản đổi đúng giờ huỷ nằm trong dòng HUY — tổng luôn về 0.
        if luc is None or luc <= thu or (huy is not None and luc > huy):
            continue
        cu = _tien_theo_hinh_thuc(ds[i - 1][1])
        moi = _tien_theo_hinh_thuc(ds[i][1])
        for ht in {*cu, *moi}:
            sau = moi.get(ht, 0)
            ghi_tach("DOI_HINH_THUC", luc, ht, sau - cu.get(ht, 0), ds[i][2], sau)
    for luc, tk_cu, tk_moi in doi_tk:
        if luc <= thu or (huy is not None and luc > huy):
            continue
        # Phần CK NGAY TRƯỚC lúc đổi: đổi hình thức sang CK kèm chọn tài khoản (cùng
        # giao dịch, cùng giờ) chưa có CK trước đó → không dời gì, tránh trừ tài
        # khoản cũ một khoản nó chưa từng nhận.
        ck = _tien_theo_hinh_thuc(_ban_luc(ds, luc, ca_t=False)).get("TRANSFER", 0)
        ghi("DOI_TAI_KHOAN", luc, "TRANSFER", -ck, None, tk_cu)
        ghi("DOI_TAI_KHOAN", luc, "TRANSFER", ck, None, tk_moi)
    if huy is not None:
        for ht, con in _huy_rong(lan, _ban_luc(ds, huy)):
            ghi_tach("HUY", huy, ht, -con, lan["nguoi_huy"], 0)
    return tra


#: Lọc khách / cơ sở: $4 khách (null = mọi khách), $5 cơ sở (null = mọi cơ sở).
_LOC = """LEFT JOIN visit v ON v.visit_id = {b}.visit_id AND v.clinic_id = {b}.clinic_id
  LEFT JOIN appointment ah ON ah.id = v.appointment_id AND ah.clinic_id = v.clinic_id
 WHERE {b}.clinic_id = $1::uuid
   AND ($4::uuid IS NULL OR v.clinic_patient_id = $4::uuid)
   AND ($5::uuid IS NULL OR coalesce(v.location_id, ah.location_id) = $5::uuid)"""

#: Phần tiền mặt của lần thu ``pc``. Màn nào liệt kê phiếu cũng dùng hai mẩu này:
#: lần trả trộn còn chờ chuyển khoản đã có tiền mặt trong két nên phải hiện.
SO_TIEN_MAT = """coalesce((
            SELECT sum(m.so_tien) FROM payment_cycle_phan m
             WHERE m.clinic_id = pc.clinic_id AND m.cycle_id = pc.payment_cycle_id
               AND m.hinh_thuc = 'CASH'), 0)"""
CO_TIEN_MAT = f"({SO_TIEN_MAT} > 0)"

_LAN_THU_SQL = f"""
SELECT pc.payment_cycle_id::text AS id, pc.visit_id::text AS visit_id, pc.kind,
       pc.status, pc.amount, pc.method, pc.created_at, pc.paid_at, pc.closed_at,
       pc.created_by::text AS nguoi_lap,
       pc.tai_khoan_nhan_id::text AS tai_khoan_id,
       coalesce(pc.confirmed_by, pc.created_by)::text AS nguoi_thu,
       pc.closed_by::text AS nguoi_huy,
       coalesce(v.location_id, ah.location_id)::text AS co_so,
       (SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'hinh_thuc', x.hinh_thuc, 'so_tien', x.so_tien) ORDER BY x.id), '[]')
          FROM payment_cycle_phan x
         WHERE x.clinic_id = pc.clinic_id AND x.cycle_id = pc.payment_cycle_id) AS phan,
       (SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'luc', d.luc, 'method_moi', d.method_moi, 'tien_mat', d.tien_mat,
                   'chuyen_khoan', d.chuyen_khoan, 'boi', d.boi) ORDER BY d.id), '[]')
          FROM payment_cycle_doi_hinh_thuc d
         WHERE d.clinic_id = pc.clinic_id AND d.cycle_id = pc.payment_cycle_id) AS doi,
       (SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'luc', t.luc, 'cu', t.tai_khoan_cu, 'moi', t.tai_khoan_moi)
                   ORDER BY t.id), '[]')
          FROM payment_cycle_doi_tai_khoan t
         WHERE t.clinic_id = pc.clinic_id
           AND t.cycle_id = pc.payment_cycle_id) AS doi_tk,
       -- Hoàn xong TRƯỚC giờ huỷ: phần đó đã rời két, huỷ không trừ lần hai.
       -- Hoàn SAU giờ huỷ không còn tạo được (trigger payment_refund_guard từ
       -- 31/10/2026; lệnh huỷ từ chối khi còn hoàn chờ); dữ liệu cũ có ca ấy là
       -- tiền thật ra hai lần → hai dòng, không che (đếm: do-tai-chinh-chang-0 e).
       (SELECT coalesce(sum(r.amount), 0) FROM payment_refund r
         WHERE r.clinic_id = pc.clinic_id AND r.payment_cycle_id = pc.payment_cycle_id
           AND r.status = 'COMPLETED' AND r.completed_at <= pc.closed_at) AS da_hoan,
       (SELECT coalesce(sum(r.amount), 0) FROM payment_refund r
         WHERE r.clinic_id = pc.clinic_id AND r.payment_cycle_id = pc.payment_cycle_id
           AND r.status = 'COMPLETED' AND r.completed_at <= pc.closed_at
           AND r.method = 'CASH') AS da_hoan_tm
  FROM payment_cycle pc
  {_LOC.format(b="pc")}
   AND ((pc.status IN ('PAID', 'VOIDED') AND pc.paid_at IS NOT NULL)
        OR (pc.status IN ('PENDING_VERIFICATION', 'CANCELLED') AND {CO_TIEN_MAT}))
   AND ((pc.paid_at >= $2 AND pc.paid_at < $3)
        OR (pc.status IN ('VOIDED', 'CANCELLED')
            AND pc.closed_at >= $2 AND pc.closed_at < $3)
        OR (pc.created_at >= $2 AND pc.created_at < $3 AND {CO_TIEN_MAT})
        OR EXISTS (SELECT 1 FROM payment_cycle_doi_hinh_thuc d
                    WHERE d.clinic_id = pc.clinic_id
                      AND d.cycle_id = pc.payment_cycle_id
                      AND d.luc >= $2 AND d.luc < $3)
        OR EXISTS (SELECT 1 FROM payment_cycle_doi_tai_khoan t
                    WHERE t.clinic_id = pc.clinic_id
                      AND t.cycle_id = pc.payment_cycle_id
                      AND t.luc >= $2 AND t.luc < $3))
"""

_HOAN_SQL = f"""
SELECT r.refund_id::text AS refund_id, r.payment_cycle_id::text AS cycle_id,
       r.visit_id::text AS visit_id, r.kind, r.amount, r.method, r.completed_at,
       r.tai_khoan_nhan_id::text AS tai_khoan_id, r.completed_by::text AS boi,
       coalesce(v.location_id, ah.location_id)::text AS co_so
  FROM payment_refund r
  {_LOC.format(b="r")}
   AND r.status = 'COMPLETED' AND r.completed_at >= $2 AND r.completed_at < $3
"""


async def su_viec_tien(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    tu: datetime,
    den: datetime,
    clinic_patient_id: str | None = None,
    co_so: str | None = None,
) -> list[SuViecTien]:
    """Mọi khoản tiền vào / ra trong ``[tu, den)``, xếp theo giờ. Khoảng rỗng → []."""
    if not tu < den:
        return []
    args = (clinic_id, tu, den, clinic_patient_id, co_so)
    ds = [
        s
        for lan in await conn.fetch(_LAN_THU_SQL, *args)
        for s in su_viec_cua_lan_thu(lan, tu, den)
    ]
    for r in await conn.fetch(_HOAN_SQL, *args):
        ht = chuan_hinh_thuc(r["method"])
        ds.append(
            SuViecTien(
                "HOAN",
                r["completed_at"],
                -int(r["amount"]),
                ht,
                r["tai_khoan_id"] if ht == "TRANSFER" else None,
                r["cycle_id"],
                r["refund_id"],
                r["visit_id"],
                str(r["kind"]),
                r["boi"],
                r["co_so"],
            )
        )
    return sorted(ds, key=lambda s: s.luc)


async def thuc_thu_rong(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    clinic_patient_id: str,
    tu: datetime,
    den: datetime,
) -> int:
    """Tiền vào ròng (VND) của khách trong ``[tu, den)``: thu − huỷ − hoàn đã chi."""
    ds = await su_viec_tien(
        conn, clinic_id=clinic_id, tu=tu, den=den, clinic_patient_id=clinic_patient_id
    )
    return sum(s.so_tien for s in ds)
