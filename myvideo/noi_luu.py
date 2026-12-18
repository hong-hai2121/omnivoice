# -*- coding: utf-8 -*-
"""
noi_luu.py — NƠI LƯU các tập của myvideo (mỗi video một thư mục con), khai báo MỘT chỗ.

Từ 16/12/2026 là E:\\Myvideo: ổ D gần đầy, một tập dài chiếm tới 35 GB. Trước đó là
myvideo/output. Muốn dời nơi khác chỉ sửa THU_MUC_TAP rồi mở lại web. Cấu trúc bên
trong mỗi tập giữ nguyên (goc/, DONE/, thu3p/, video_x0.8_*).

Thư mục này dành RIÊNG cho tập: nút “🗑 Xoá cả output” đưa MỌI thứ trong đó vào Thùng rác.
"""

from pathlib import Path

THU_MUC_TAP = Path("E:/Myvideo")
DU_PHONG = Path(__file__).resolve().parent / "output"     # máy không có ổ E (ổ rút ra / máy khác)


def thu_muc_tap() -> Path:
    """E:\\Myvideo (chưa có thì tạo); không có ổ đó thì về myvideo/output như cũ."""
    try:
        THU_MUC_TAP.mkdir(parents=True, exist_ok=True)
        return THU_MUC_TAP
    except OSError:
        return DU_PHONG


OUTPUT_DIR = thu_muc_tap()
