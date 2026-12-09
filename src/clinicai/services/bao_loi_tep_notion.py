"""ẢNH/VIDEO PHIẾU BÁO LỖI LÊN Ô TỆP CỦA TRANG NOTION (Tuyền 09/12/2026 tối).

Chạy mỗi vòng (30s) trong worker **day-tep** — container duy nhất gắn cả ổ VPS
lẫn CFS; su-kien cố ý không gắn ổ mạng. Trang Notion của phiếu do
``bao_loi_day_ra`` (su-kien) tạo; vòng này chỉ làm khi trang đã có.

Mỗi phiếu có tệp chưa gắn:
  1. tải từng tệp chưa có ``upload_id`` (hoặc tải đã quá 50 phút mà chưa gắn —
     Notion cho 1 giờ để gắn) lên Notion: ≤ 10MB một lượt, lớn hơn chia khúc
     10MB (Notion: khúc 5–20MB, trên 20MB bắt buộc chia);
  2. ghi đè ô Tệp bằng TOÀN BỘ tệp đã tải của phiếu (Notion ghi đè cả mảng; id
     tải lên dùng lại được mãi sau lần gắn đầu) rồi đánh dấu ``gan_luc``.
Sổ: ``phieu_bao_loi_tep_notion``. Lỗi ghi vào sổ, vòng sau thử lại; lỗi cả kênh
thì dừng vòng. Trang đã bị xoá trên Notion ⇒ bỏ qua phiếu, không thử mãi.
"""

from __future__ import annotations

import math
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import asyncpg
import httpx
import structlog

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.bao_loi_day_ra import (
    NOTION_API,
    TRANG_DA_XOA,
    CauHinh,
    GuiRaError,
    _dau_notion,
    _goi_api_ngoai,
    cau_hinh_day_ra,
    trang_notion_da_xoa,
)
from clinicai.services.bao_loi_noi_dung import O_TEP

logger = structlog.get_logger()

#: Tệp tối đa mỗi vòng — một video 100MB đã là ~10 lượt gửi khúc.
LO_MOI_VONG = 8
#: Một khúc gửi Notion; tệp ≤ một khúc thì gửi một lượt (single_part).
KHUC = 10 * 1024 * 1024
#: Notion cho 1 giờ để gắn một lượt tải; quá 50 phút chưa gắn thì tải lại.
HET_HAN_PHUT = 50
#: Tệp lỗi riêng (mất khỏi ổ, Notion từ chối tệp) — chờ bấy nhiêu phút mới thử lại.
THU_LAI_PHUT = 30
_KHOA = 20261209310000

_DOC = """
SELECT t.id::text AS tep_id, t.clinic_id::text AS clinic_id,
       t.phieu_id::text AS phieu_id, t.khoa, t.vi_tri, t.mime, t.loai,
       t.ten_goc, t.so_byte, d.notion_page_id,
       (n.upload_id IS NULL
        OR n.tai_luc < now() - make_interval(mins => $3)) AS can_tai
  FROM public.phieu_bao_loi_tep t
  JOIN public.phieu_bao_loi_day_ra d
    ON d.phieu_id = t.phieu_id AND d.clinic_id = t.clinic_id
   AND d.notion_page_id IS NOT NULL AND d.notion_loi IS DISTINCT FROM $2
  LEFT JOIN public.phieu_bao_loi_tep_notion n ON n.tep_id = t.id
 WHERE n.gan_luc IS NULL AND n.loi IS DISTINCT FROM $2
   AND (n.loi_luc IS NULL OR n.loi_luc < now() - make_interval(mins => $4))
 ORDER BY (n.loi IS NOT NULL), t.tai_len_luc, t.id  -- tệp từng lỗi xếp cuối
 LIMIT $1
"""

#: Mọi tệp ĐÃ tải của một phiếu — mảng ghi vào ô (Notion ghi đè cả mảng). Bỏ
#: lượt tải quá hạn chưa gắn: Notion từ chối cả mảng nếu có một id hết hạn.
_DA_TAI = """
SELECT t.id::text AS tep_id, t.loai, t.mime, t.ten_goc, n.upload_id,
       n.gan_luc IS NULL AS moi_gan
  FROM public.phieu_bao_loi_tep t
  JOIN public.phieu_bao_loi_tep_notion n ON n.tep_id = t.id
 WHERE t.clinic_id = $1::uuid AND t.phieu_id = $2::uuid AND n.upload_id IS NOT NULL
   AND (n.gan_luc IS NOT NULL OR n.tai_luc >= now() - make_interval(mins => $3))
 ORDER BY t.tai_len_luc, t.id
"""


async def _ghi_so(pool: asyncpg.Pool, tep_id: str, clinic_id: str, **cot: Any) -> None:
    ten = list(cot)
    gan = ", ".join(f"{t} = ${i + 3}" for i, t in enumerate(ten))
    await pool.execute(
        f"""
        INSERT INTO public.phieu_bao_loi_tep_notion
            (tep_id, clinic_id, {", ".join(ten)})
        VALUES ($1::uuid, $2::uuid, {", ".join(f"${i + 3}" for i in range(len(ten)))})
        ON CONFLICT (tep_id) DO UPDATE SET {gan}
        """,
        tep_id,
        clinic_id,
        *[cot[t] for t in ten],
    )


def ten_tep(t: dict[str, Any], thu_tu: int) -> str:
    """Tên hiện trên Notion (≤ 100 ký tự). Không có tên gốc ⇒ "anh-1.png"."""
    goc = str(t.get("ten_goc") or "").strip()
    if goc:
        return goc[-100:]
    duoi = str(t.get("mime") or "").rsplit("/", 1)[-1] or "bin"
    return f"{'video' if t.get('loai') == 'VIDEO' else 'anh'}-{thu_tu}.{duoi}"[:100]


async def _khuc_tep(t: dict[str, Any]) -> AsyncIterator[bytes]:
    """Đọc tệp (ổ VPS trước, CFS sau — mỗi mảnh có hạn giờ) và nhả từng khúc
    ``KHUC`` byte. Chỉ một khúc nằm trong bộ nhớ (day-tep trần 192MB)."""
    from clinicai.services.tep_ket_qua_service import TepMoDoc, _tim_ban, doc_dan

    duong, kho, f = await _tim_ban(str(t["khoa"]), str(t["vi_tri"]), mo=True)
    if f is None:
        raise OSError("không mở được tệp")
    so = int(t["so_byte"])
    mo = TepMoDoc(f=f, kho=kho, duong=duong, mime=str(t["mime"]), so_byte=so, ten="")
    dem = bytearray()
    async for mieng in doc_dan(mo, 0, so - 1):
        dem += mieng
        while len(dem) >= KHUC:
            yield bytes(dem[:KHUC])
            del dem[:KHUC]
    if dem:
        yield bytes(dem)


async def tai_len_notion(
    c: httpx.AsyncClient, ch: CauHinh, t: dict[str, Any], ten: str
) -> str:
    """Tải một tệp lên Notion (chưa gắn vào đâu). Trả ``file_upload`` id."""
    so_khuc = max(1, math.ceil(int(t["so_byte"]) / KHUC))
    tao: dict[str, Any] = {"filename": ten, "content_type": str(t["mime"])}
    if so_khuc > 1:
        tao |= {"mode": "multi_part", "number_of_parts": so_khuc}
    dau = _dau_notion(ch)
    goc = f"{NOTION_API}/file_uploads"
    than = await _goi_api_ngoai(c, ch, "notion", "POST", goc, headers=dau, json=tao)
    uid = str(than.get("id") or "")
    if not uid:
        raise GuiRaError("notion", 502, "tạo lượt tải trả 200 mà không có id")
    so = 0
    async for khuc in _khuc_tep(t):
        so += 1
        await _goi_api_ngoai(
            c,
            ch,
            "notion",
            "POST",
            f"{goc}/{uid}/send",
            headers=dau,
            files={"file": (ten, khuc, str(t["mime"]))},
            data={"part_number": str(so)} if so_khuc > 1 else None,
        )
    if so != so_khuc:
        raise GuiRaError("notion", 400, f"đọc được {so}/{so_khuc} khúc — tệp đổi cỡ?")
    if so_khuc > 1:
        xong = f"{goc}/{uid}/complete"
        await _goi_api_ngoai(c, ch, "notion", "POST", xong, headers=dau)
    return uid


def o_tep_notion(da_tai: list[dict[str, Any]]) -> dict[str, Any]:
    """Giá trị ô Tệp: mọi tệp đã tải của phiếu, đúng thứ tự gửi."""
    return {
        O_TEP: {
            "files": [
                {
                    "type": "file_upload",
                    "file_upload": {"id": t["upload_id"]},
                    "name": ten_tep(t, i),
                }
                for i, t in enumerate(da_tai, 1)
            ]
        }
    }


async def _loi_rieng(pool: asyncpg.Pool, t: dict[str, Any], loi: str) -> None:
    """Lỗi của riêng tệp này — ghi kèm mốc để chờ ``THU_LAI_PHUT`` mới thử lại."""
    await _ghi_so(
        pool, t["tep_id"], t["clinic_id"], loi=loi[:500], loi_luc=_luc_nay_vn()
    )


async def _tai_tung_tep(
    pool: asyncpg.Pool, c: httpx.AsyncClient, ch: CauHinh, teps: list[dict[str, Any]]
) -> int:
    """Tải các tệp còn thiếu, TỪNG TỆP: tệp hỏng (mất khỏi ổ, Notion từ chối)
    ghi lỗi riêng rồi sang tệp kế — không chặn tệp tốt cùng phiếu. Lỗi cả kênh
    thì ném (dừng vòng). Trả số tệp lỗi."""
    loi = 0
    for i, t in enumerate(teps, 1):
        if not t["can_tai"]:
            continue
        try:
            uid = await tai_len_notion(c, ch, t, ten_tep(t, i))
        except GuiRaError as e:
            if e.ca_kenh:
                raise
            await _loi_rieng(pool, t, str(e))
            loi += 1
            continue
        except Exception as e:  # đọc ổ: tệp mất, ổ CFS treo, đường dẫn lạ
            await _loi_rieng(pool, t, f"đọc tệp: {type(e).__name__} {e}")
            logger.warning("bao_loi_tep_notion_doc_loi", loi=type(e).__name__)
            loi += 1
            continue
        moc = _luc_nay_vn()
        await _ghi_so(
            pool,
            t["tep_id"],
            t["clinic_id"],
            upload_id=uid,
            tai_luc=moc,
            loi=None,
            loi_luc=None,
        )
    return loi


async def _mot_phieu(
    pool: asyncpg.Pool, c: httpx.AsyncClient, ch: CauHinh, teps: list[dict[str, Any]]
) -> tuple[int, int]:
    """Tải tệp còn thiếu của một phiếu rồi gắn cả mảng vào trang.
    Trả (số tệp vừa gắn, số tệp lỗi)."""
    loi = await _tai_tung_tep(pool, c, ch, teps)
    dau = teps[0]
    rows = await pool.fetch(_DA_TAI, dau["clinic_id"], dau["phieu_id"], HET_HAN_PHUT)
    da_tai = [dict(r) for r in rows]
    moi = [t["tep_id"] for t in da_tai if t["moi_gan"]]
    if not moi:
        return 0, loi
    trang = str(dau["notion_page_id"])
    try:
        await _goi_api_ngoai(
            c,
            ch,
            "notion",
            "PATCH",
            f"{NOTION_API}/pages/{trang}",
            headers=_dau_notion(ch),
            json={"properties": o_tep_notion(da_tai)},
        )
    except GuiRaError as e:
        # Xét "trang đã xoá" TRƯỚC: 404 nằm trong nhóm lỗi cả kênh, nhưng trang
        # xoá hẳn cũng ra 404 — không được để một trang xoá dừng cả kênh.
        xoa = e.ma in (400, 404) and await trang_notion_da_xoa(c, ch, trang)
        if not xoa and e.ca_kenh:
            raise
        for t in teps:
            if xoa:
                await _ghi_so(pool, t["tep_id"], t["clinic_id"], loi=TRANG_DA_XOA)
            else:  # vd cột chưa đổi sang kiểu Tệp — chờ rồi thử lại
                await _loi_rieng(pool, t, str(e))
        return 0, loi + (0 if xoa else len(moi))
    # UPDATE, không upsert: dòng chèn thử của upsert (chưa có upload_id) vấp
    # CHECK gan_sau_tai trước cả khi Postgres xét xung đột.
    await pool.execute(
        "UPDATE public.phieu_bao_loi_tep_notion"
        " SET gan_luc = $2, loi = NULL, loi_luc = NULL"
        " WHERE tep_id = ANY($1::uuid[])",
        moi,
        _luc_nay_vn(),
    )
    return len(moi), loi


def _khach_tai_tep() -> httpx.AsyncClient:
    """Gửi khúc 10MB cần hạn ghi dài hơn hạn gọi thường (test thay hàm này)."""
    return httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=60.0, write=120.0))


def _luc_nay_vn() -> datetime:
    return datetime.now(CLINIC_TZ)


async def vong_tep_notion(
    pool: asyncpg.Pool, ch: CauHinh | None = None
) -> dict[str, int]:
    """Một vòng. KHÔNG ném — lỗi ghi sổ (đã che khoá), vòng sau thử lại."""
    ch = ch or cau_hinh_day_ra()
    dem = {"gan": 0, "loi": 0}
    if not ch.notion:
        return dem
    try:
        async with pool.acquire() as khoa:
            if not await khoa.fetchval("SELECT pg_try_advisory_lock($1)", _KHOA):
                return dem
            try:
                await _lo_tep_notion(pool, ch, dem)
            finally:
                await khoa.execute("SELECT pg_advisory_unlock($1)", _KHOA)
    except Exception:
        logger.exception("bao_loi_tep_notion_loi")
    if any(dem.values()):
        logger.info("bao_loi_tep_notion", **dem)
    return dem


async def _lo_tep_notion(pool: asyncpg.Pool, ch: CauHinh, dem: dict[str, int]) -> None:
    rows = await pool.fetch(_DOC, LO_MOI_VONG, TRANG_DA_XOA, HET_HAN_PHUT, THU_LAI_PHUT)
    theo_phieu: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        theo_phieu.setdefault(str(r["phieu_id"]), []).append(dict(r))
    async with _khach_tai_tep() as c:
        for teps in theo_phieu.values():
            try:
                gan, loi = await _mot_phieu(pool, c, ch, teps)
            except GuiRaError as e:  # chỉ lỗi CẢ KÊNH tới được đây
                dem["loi"] += 1
                for t in teps:
                    await _ghi_so(pool, t["tep_id"], t["clinic_id"], loi=str(e))
                logger.warning("bao_loi_tep_notion_kenh_loi", loi=str(e)[:200])
                return
            dem["gan"] += gan
            dem["loi"] += loi


__all__ = [
    "LO_MOI_VONG",
    "vong_tep_notion",
    "o_tep_notion",
    "tai_len_notion",
    "ten_tep",
]
