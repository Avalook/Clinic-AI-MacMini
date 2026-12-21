"""Gom dòng tiền thành ô tổng — mọi màn cộng tiền đều qua đây (chặng 1b-A).

``su_viec_tien`` (cùng thư mục) trả TỪNG việc tiền có dấu; module này chỉ cộng.
Không SQL, không luật thời gian — luật nằm một chỗ ở ``dong_tien``. Màn nào cần
"theo hình thức / tài khoản / loại / người / ngày" thì ``gom_theo`` với khoá tương ứng.

Nghĩa các ô (đều tính trên những việc đưa vào):
- ``thu``  — tiền về lúc thu (+);
- ``huy``  — phiếu huỷ, chỉ phần chưa hoàn (−);
- ``hoan`` — khoản hoàn đã chi xong (−);
- ``doi``  — đổi hình thức: − cũ + mới, cộng mọi hình thức của một phiếu = 0;
- ``thuc_thu`` = tổng bốn ô.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import TypeVar

import asyncpg

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien, su_viec_tien

K = TypeVar("K", bound=Hashable)
Khung = tuple[datetime, datetime]


@dataclass(frozen=True)
class OTien:
    thu: int = 0
    huy: int = 0
    hoan: int = 0
    doi: int = 0

    @property
    def thuc_thu(self) -> int:
        return self.thu + self.huy + self.hoan + self.doi

    @property
    def ra(self) -> int:
        """Tiền ra (huỷ + hoàn), số dương — ô "Hoàn / huỷ" của các màn."""
        return -(self.huy + self.hoan)

    def __add__(self, o: OTien) -> OTien:
        return OTien(
            self.thu + o.thu, self.huy + o.huy, self.hoan + o.hoan, self.doi + o.doi
        )


def o_cua(s: SuViecTien) -> OTien:
    if s.loai == "THU":
        return OTien(thu=s.so_tien)
    if s.loai == "HUY":
        return OTien(huy=s.so_tien)
    if s.loai == "HOAN":
        return OTien(hoan=s.so_tien)
    return OTien(doi=s.so_tien)


def gom(ds: Iterable[SuViecTien]) -> OTien:
    tong = OTien()
    for s in ds:
        tong += o_cua(s)
    return tong


def gom_theo(
    ds: Iterable[SuViecTien], khoa: Callable[[SuViecTien], K]
) -> dict[K, OTien]:
    out: dict[K, OTien] = {}
    for s in ds:
        k = khoa(s)
        out[k] = out.get(k, OTien()) + o_cua(s)
    return out


def ngay_cua_viec_tien(s: SuViecTien) -> date:
    """Ngày (giờ Việt Nam) của việc tiền — khoá ``gom_theo`` cho bảng theo ngày."""
    return s.luc.astimezone(CLINIC_TZ).date()


def khung_ngay(
    tu: date,
    den: date,
    starts: Sequence[datetime] | None = None,
    ends: Sequence[datetime] | None = None,
) -> list[Khung]:
    """Các khung [bắt đầu, kết thúc) để đọc dòng tiền: cả các ngày VN ``tu``..``den``,
    hoặc — khi có khung ca (``starts``/``ends`` do máy chủ tính, cùng độ dài) —
    phần giao của từng khung ca với các ngày ấy. Khung rỗng bị bỏ."""
    a = datetime.combine(tu, time.min, CLINIC_TZ)
    b = datetime.combine(den + timedelta(days=1), time.min, CLINIC_TZ)
    if starts is None or ends is None:
        return [(a, b)] if a < b else []
    out: list[Khung] = []
    for s, e in zip(starts, ends, strict=True):
        k = (max(a, s), min(b, e))
        if k[0] < k[1]:
            out.append(k)
    return out


async def su_viec_trong_khung(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    khung: Iterable[Khung],
    co_so: str | None = None,
) -> list[SuViecTien]:
    """``su_viec_tien`` qua nhiều khung (ca trực có thể chồng nhau): việc nằm
    trong hai khung chỉ tính một lần."""
    gop: dict[SuViecTien, None] = {}
    for tu, den in khung:
        for s in await su_viec_tien(
            conn, clinic_id=clinic_id, tu=tu, den=den, co_so=co_so
        ):
            gop[s] = None
    return sorted(gop, key=lambda s: s.luc)
