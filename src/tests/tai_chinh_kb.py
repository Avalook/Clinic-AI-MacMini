"""Khung kiểm chín kịch bản tiền KB1–KB9 (``docs/KE-HOACH-TAI-CHINH.md`` mục 7).

Mỗi kịch bản chạy lệnh THẬT theo từng "ngày". Ngày là khoảng giờ máy DB
``[mốc trước, mốc sau)`` — không lùi đồng hồ, không sửa giờ phiếu. Hết mỗi ngày
khung đọc số của MỘT lớp (dòng tiền / doanh thu / nghĩa vụ) và chụp lại; cuối bài
đọc lại mọi ngày cũ: phải bằng lúc chụp ("mở lại ngày cũ không đổi") và bằng kỳ vọng.

Lớp chưa làm thì hàm đọc báo ``NotImplementedError`` → bài ``xfail(strict=True)``.
Nhưng phần DỰNG ca vẫn chạy hết: lệnh thật hỏng thì bài đỏ ngay, không chờ tới chặng
sau mới biết kịch bản dựng sai. Chặng nào làm xong lớp của mình mà quên gỡ dấu
``xfail`` thì bài XPASS → đỏ.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime

import asyncpg
import pytest

from clinicai.events.catalogue import CONG_NO, SO_DOANH_THU, SO_NGHIA_VU, SO_NO
from clinicai.services.tai_chinh.doc.doanh_thu import doanh_thu_thuan
from clinicai.services.tai_chinh.doc.dong_tien import thuc_thu_rong
from clinicai.services.tai_chinh.doc.nghia_vu import SoDu, so_du
from clinicai.services.tai_chinh.doc.tong_hop import lech_cac_khach
from tests.chay_nguoi_dua_tin import chay_ben_nhan

__all__ = ["SoDu", "chay_ben_nhan", "lech_cac_khach", "so_du"]  # tệp test dùng lại

# Bên nhận chạy trước mỗi lần đọc, như worker thật.
BEN_NHAN: tuple[str, ...] = (CONG_NO, SO_NO, SO_DOANH_THU, SO_NGHIA_VU)

THEO_LOP = pytest.mark.parametrize("lop", ["dong_tien", "doanh_thu", "nghia_vu"])


@dataclasses.dataclass(frozen=True)
class Ngay:
    """Kỳ vọng một ngày, nghìn đồng. ``tien``, ``dt``: phát sinh TRONG ngày.
    ``vi``, ``nt``, ``ch``, ``no``, ``xoa`` (nợ đã xoá còn hiệu lực): số dư CUỐI
    ngày."""

    tien: int = 0
    dt: int = 0
    vi: int = 0
    nt: int = 0
    ch: int = 0
    no: int = 0
    xoa: int = 0

    def so_du(self) -> SoDu:
        k = 1000
        return SoDu(self.vi * k, self.nt * k, self.ch * k, self.no * k, self.xoa * k)


def kiem_ky_vong_can(ngay: list[Ngay]) -> None:
    """Chính kỳ vọng phải cân — chặn viết sai số kỳ vọng (không xfail).
    Thực thu ròng = DT − Δnợ đã xoá + Δ(ví + nhận trước + chờ hoàn) − Δkhách nợ
    (kế hoạch 4.6)."""
    truoc = Ngay()
    for i, d in enumerate(ngay, 1):
        giu = (d.vi + d.nt + d.ch) - (truoc.vi + truoc.nt + truoc.ch)
        xoa = d.xoa - truoc.xoa
        assert d.tien == d.dt - xoa + giu - (d.no - truoc.no), (
            f"kỳ vọng ngày {i} không cân"
        )
        truoc = d


async def _gio(pool: asyncpg.Pool) -> datetime:
    v = await pool.fetchval("SELECT clock_timestamp()")
    assert isinstance(v, datetime)
    return v


class SoKB:
    """Đọc và chụp số của một lớp, cho một khách, qua các ngày."""

    def __init__(self, pool: asyncpg.Pool, lop: str, clinic_id: str, pid: str):
        self.pool, self.lop, self.clinic_id, self.pid = pool, lop, clinic_id, pid
        self.moc: list[datetime] = []
        self.ky_vong: list[Ngay] = []
        self.chup: list[object] = []
        self.chua_lam: NotImplementedError | None = None

    async def mo(self) -> None:
        self.moc.append(await _gio(self.pool))

    async def _doc(self, i: int) -> object:
        """Số của lớp cho ngày ``i`` (đếm từ 0)."""
        await chay_ben_nhan(self.pool, *BEN_NHAN)
        kw = {"clinic_id": self.clinic_id, "clinic_patient_id": self.pid}
        async with self.pool.acquire() as conn:
            if self.lop == "nghia_vu":
                return await so_du(conn, luc=self.moc[i + 1], **kw)
            ham = thuc_thu_rong if self.lop == "dong_tien" else doanh_thu_thuan
            return await ham(conn, tu=self.moc[i], den=self.moc[i + 1], **kw)

    def _mong(self, d: Ngay) -> object:
        if self.lop == "nghia_vu":
            return d.so_du()
        return (d.tien if self.lop == "dong_tien" else d.dt) * 1000

    async def het_ngay(self, d: Ngay) -> None:
        self.moc.append(await _gio(self.pool))
        self.ky_vong.append(d)
        i = len(self.ky_vong) - 1
        try:
            self.chup.append(await self._doc(i))
        except NotImplementedError as e:
            # Chưa làm: vẫn dựng tiếp các ngày sau, báo ở cuối bài.
            self.chua_lam = e
            self.chup.append(None)

    async def ket_thuc(self) -> None:
        kiem_ky_vong_can(self.ky_vong)
        if self.chua_lam is not None:
            raise self.chua_lam
        for i, d in enumerate(self.ky_vong):
            doc_lai = await self._doc(i)
            assert self.chup[i] == doc_lai, f"ngày {i + 1}: mở lại khác lúc chốt"
            assert doc_lai == self._mong(d), f"ngày {i + 1} ({self.lop})"
        # Chặng 4: SỔ THẬT cũng phải cân TỪNG NGÀY (cùng hàm máy canh đêm dùng) —
        # không chỉ kỳ vọng viết tay. Cả khoảng thì nhận trước / chờ hoàn thường về
        # 0 ở hai đầu, lỗi bị che. Lệch = có đường ghi thiếu sự kiện.
        async with self.pool.acquire() as conn:
            for i in range(len(self.ky_vong)):
                lech = await lech_cac_khach(
                    conn, self.clinic_id, tu=self.moc[i], den=self.moc[i + 1]
                )
                assert self.pid not in lech, (
                    f"ngày {i + 1}: sổ không cân, lệch {lech.get(self.pid)}đ"
                )
