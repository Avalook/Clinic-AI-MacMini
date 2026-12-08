"""Kiểm kê gộp ở QUẦY (Tuyền 08/12/2026, docs/KE-HOACH-KIEM-KE-GOP.md).

Bỏ "kiểm đầu ca / kiểm cuối ca": chỉ còn LẦN KIỂM KÊ (`kiem_ke_ca.loai = 'KIEM_KE'`),
kiểm lúc nào cũng được, nhiều lần một ngày. Lần chốt sớm nhất trong ngày = kiểm đầu
ngày, lần chốt muộn nhất = kiểm cuối ngày (một lần thì vừa đầu vừa cuối) — tính theo
TỪNG THUỐC, vì một lần có thể chỉ đếm một phần. Phiếu đầu / cuối ca cũ giữ nguyên và
ngày cũ tính như cũ.

Bảng, sổ kho, chốt / điều chỉnh / hoàn tác vẫn là của `kiem_ke_ca_service`; ở đây chỉ
có phần mới: mở lần (`lan`), chép số lần gần nhất, bản sửa chỉ ghi số, nhắc, và cách
chọn số đầu / cuối cho báo cáo hàng hoá (`bao_cao`).
"""
