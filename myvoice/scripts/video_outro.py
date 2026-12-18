# -*- coding: utf-8 -*-
"""Outro kênh ghép vào CUỐI video ngang (12/12/2026) — bản sao của intro (scripts/video_intro.py)
nhưng nối SAU video chính.

Kho: myvoice/outro/*.mp4 — user bỏ file outro vào đây (bản đầu: outro.mp4 chép từ intro/intro.mp4
để chạy được ngay; đổi outro chỉ cần bỏ file mới vào). Nhiều file thì lấy file MỚI NHẤT (mtime).

Ghép ở ĐÂU: cùng lượt ffmpeg dựng video ngang (video_khung.build_video(outro=…)), cùng bộ lọc
concat với intro (video_intro.loc_ghep_dau_cuoi): outro scale/pad về khung 1920×1080, tiếng đổi
mẫu về cùng sample rate / số kênh (lấy mức cao nhất của giọng + intro + outro). Video gốc cho bản
dọc (YOUTUBE_goc.mp4) tách ra TRƯỚC chỗ ghép nên KHÔNG có outro.
Ô bật/tắt: "🎬 Ghép outro" (ngang_outro, mặc định BẬT) ở Cài đặt video ngang web + GUI; intro và
outro bật/tắt độc lập — tắt ô nào thì không ghép clip đó.
"""
from __future__ import annotations

import json
from pathlib import Path

import video_intro

BASE_DIR = video_intro.BASE_DIR                        # myvoice/
OUTRO_DIR = BASE_DIR / "outro"


def tim_outro(thu_muc: Path | None = None) -> Path | None:
    """File outro mới nhất trong kho (None = không có / thư mục chưa tạo)."""
    return video_intro.tim_intro(Path(thu_muc) if thu_muc else OUTRO_DIR)


# Dùng chung với intro: đo file + chọn mẫu tiếng chung.
thong_so = video_intro.thong_so
chon_am_thanh = video_intro.chon_am_thanh


if __name__ == "__main__":
    p = tim_outro()
    print("Outro:", p if p else "(không có file nào trong outro/)")
    if p:
        print(json.dumps(thong_so(p), ensure_ascii=False))
