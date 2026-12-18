# -*- coding: utf-8 -*-
"""🧹 Xoá rác trong thư mục tập (17/12/2026, user: "thêm 1 nút xóa rác giữ lại video thành phẩm là
video dài, video short, video tiktok, còn lại các kịch bản và file linh tinh xóa đi").
Khác don_rac.py (chạy TỰ ĐỘNG lúc dựng xong, chỉ xoá audio trung gian, giữ output.wav).

Thành phẩm (giữ): video dài (YOUTUBE.mp4, bản dọc đầy đủ facebook.mp4 / "[Full] ….mp4"), short.mp4,
video TikTok (tiktok.mp4 / "Full ….mp4"). Sổ nhỏ cũng giữ: biên nhận đăng (mất là đăng TRÙNG) và
loc_the_loai.json (trang 🚦 Duyệt truyện). Mọi thứ khác → Thùng rác Windows (xoa_antoan).

Dọn xong ghi da_xoa_rac.json. Nhờ nó bảng tập, ⏩ và GUI coi các bước dựng là ĐÃ XONG; không có thì ⏩
thấy thiếu bản nhận diện, bản dịch… rồi làm lại cả tập. Có lại tiengTrung.docx (khôi phục từ Thùng
rác, hoặc chạy lại tập) thì file đánh dấu hết hiệu lực, trạng thái lại suy từ file thật.

Tập nào được dọn do web/core.py quyết (xet_don_rac)."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

import xoa_antoan

TEN_FILE = "da_xoa_rac.json"
SO_GIU = frozenset({TEN_FILE, "youtube_upload.json", "facebook_upload.json", "tiktok_upload.json",
                    "loc_the_loai.json"})
_VIDEO = frozenset({"youtube.mp4", "short.mp4", "facebook.mp4", "tiktok.mp4"})
# Tên sau khi đăng YouTube (dang_tap_youtube.rename_doc) và tên của các tập đời cũ.
_DAU = ("[full] ", "full ", "facebook ", "tiktok ")
_DUOI = ("_videodone.mp4", "_doc.mp4")


def _ten_trong_bien_nhan(folder: Path) -> set[str]:
    try:
        d = json.loads((folder / "youtube_upload.json").read_text(encoding="utf-8"))
        return {str(d.get(k) or "").lower() for k in ("video_file", "tiktok_file", "facebook_file")} - {""}
    except (OSError, ValueError, AttributeError):
        return set()


def la_thanh_pham(p: Path, ten_khac=frozenset()) -> bool:
    n = p.name.lower()
    return p.is_file() and n.endswith(".mp4") and (
        n in _VIDEO or n in ten_khac or n.startswith(_DAU) or n.endswith(_DUOI))


def _de_dang(p: Path) -> bool:
    """File còn cần để đăng tập: bài SEO + thumbnail."""
    n = p.name.lower()
    return p.is_file() and (n == "seoyoutube.docx" or (n.startswith("thumbnail") and n.endswith((".png", ".jpg"))))


def phan_loai(folder, con_dang: bool = False) -> tuple[list[Path], list[Path]]:
    """(video thành phẩm, rác) của một thư mục tập. con_dang: tập chưa đăng xong → SEO + thumbnail
    không tính là rác."""
    folder = Path(folder)
    ten = _ten_trong_bien_nhan(folder)
    giu, rac = [], []
    for p in sorted(folder.iterdir()):
        if la_thanh_pham(p, ten):
            giu.append(p)
        elif p.name not in SO_GIU and not (con_dang and _de_dang(p)):
            rac.append(p)
    return giu, rac


def dung_luong(paths) -> int:
    tong = 0
    for p in paths:
        for f in ([p] if p.is_file() else p.rglob("*")):
            try:
                tong += f.stat().st_size if f.is_file() else 0
            except OSError:
                pass
    return tong


def da_don(folder) -> bool:
    """Tập đã dọn rác và chưa có bản nhận diện mới (xem docstring module)."""
    folder = Path(folder)
    return ((folder / TEN_FILE).is_file() and not (folder / "tiengTrung.docx").is_file()
            and not any(folder.glob("*_zh.docx")))


def don(folder, con_dang: bool = False, log=None) -> tuple[int, int]:
    """Đưa rác của tập vào Thùng rác → (số mục xong, số mục lỗi). Không có video thành phẩm nào thì
    không đụng gì. Đánh dấu TRƯỚC khi xoá: bị ngắt giữa chừng thì ⏩ cũng không làm lại cả tập."""
    folder, log = Path(folder), log or logging.warning
    giu, rac = phan_loai(folder, con_dang)
    if not giu or not rac:
        return 0, 0
    (folder / TEN_FILE).write_text(json.dumps(
        {"luc": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "giu": [p.name for p in giu]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return xoa_antoan.send_to_recycle_bin(rac, on_log=log)
