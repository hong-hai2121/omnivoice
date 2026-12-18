# -*- coding: utf-8 -*-
"""Mục "Sử dụng AI" khi đăng YouTube qua API (18/12/2026, user yêu cầu).

Ô 🤖 bật → khai "Có" (status.containsSyntheticMedia = True). Ô tắt → KHÔNG gửi trường
đó, để trống cả "Có" lẫn "Không" như lúc đăng tay (trước gửi False = YouTube ghi "Không").

Không gọi mạng, không đăng thật. Chạy từ gốc repo:
    venv\\Scripts\\python.exe -m unittest myvoice/tests/test_khai_bao_ai.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[2]
for _p in ("myvoice/YOUTUBE", "myvoice/scripts"):
    sys.path.insert(0, str(REPO / _p))
import dang_video_youtube as yt  # noqa: E402


class _Dung(Exception):
    pass


def _status_gui_di(contains_ai):
    seen = {}

    def insert(part, body, media_body):
        seen.update(body["status"])
        raise _Dung

    youtube = MagicMock()
    youtube.videos.return_value.insert.side_effect = insert
    opts = dict(video_path="x.mp4", title="t", description="d", tags=[], category_id="24",
                privacy="private", publish_at=None, made_for_kids=False,
                contains_ai=contains_ai, thumbnail_path=None)
    with patch.object(yt, "get_credentials", return_value=object()), \
         patch("googleapiclient.discovery.build", return_value=youtube), \
         patch("googleapiclient.http.MediaFileUpload"):
        with self_raises():
            yt.upload_video(opts, lambda *a, **k: None, lambda p: None)
    return seen


class self_raises:
    def __enter__(self):
        return self

    def __exit__(self, typ, val, tb):
        return typ is _Dung


class TestKhaiBaoAI(unittest.TestCase):
    def test_tat_thi_khong_gui_gi(self):
        self.assertNotIn("containsSyntheticMedia", _status_gui_di(False))

    def test_bat_thi_khai_co(self):
        self.assertIs(_status_gui_di(True)["containsSyntheticMedia"], True)


if __name__ == "__main__":
    unittest.main()
