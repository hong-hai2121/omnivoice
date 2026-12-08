# -*- coding: utf-8 -*-
"""⏰ Khung giờ đăng mỗi ngày chỉnh trên web (08/12/2026 — user: "1 ngày đăng được 3 video, thêm
khung giờ 12h; chỉnh được ở trên webview"). Nguồn duy nhất: YOUTUBE/dang_tudong.json khoá khung_gio
(dang_tap_youtube.upload_slots) — đường API next_publish_slot, đường trình duyệt khung_gio_cua và
chữ gợi ý web/GUI đều đọc từ đó."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvoice" / "YOUTUBE"), str(REPO / "myvoice" / "TRINHDUYET")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import dang_tap_youtube as up  # noqa: E402
import dang_video_youtube as yt  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from myvoice.web import server  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(up.parse_khung_gio(["08:00", "18:00"]), [(8, 0), (18, 0)])
        self.assertEqual(up.parse_khung_gio("08:00, 12:00, 18:00"), [(8, 0), (12, 0), (18, 0)])
        self.assertEqual(up.parse_khung_gio("18h30 8h; 12:00 / 8:00"), [(8, 0), (12, 0), (18, 30)])
        self.assertEqual(up.parse_khung_gio(""), [(8, 0), (12, 0), (18, 0)])
        self.assertEqual(up.parse_khung_gio(["25:00", "x"]), [(8, 0), (12, 0), (18, 0)])
        self.assertEqual(up.khung_gio_text("12h, 8:00"), ["08:00", "12:00"])
        self.assertEqual(up.DEFAULTS["khung_gio"], ["08:00", "12:00", "18:00"])


class SlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="khunggio_"))
        self.f = self.tmp / "dang_tudong.json"
        self._p = patch.object(up, "SETTINGS_FILE", self.f)
        self._p.start()

    def tearDown(self):
        self._p.stop()

    def test_api_doc_tu_cai_dat(self):
        """Chưa có file → mặc định 3 khung; lưu 2 khung → next_publish_slot theo 2 khung."""
        self.assertEqual(yt.upload_slots(), [(8, 0), (12, 0), (18, 0)])
        now = datetime(2026, 10, 30, 10, 0).astimezone()
        self.assertEqual(yt.next_publish_slot(now=now, taken=[]).strftime("%d/%m %H:%M"), "30/10 12:00")
        up.save_settings({"khung_gio": ["08:00", "18:00"]})
        self.assertEqual(yt.upload_slots(), [(8, 0), (18, 0)])
        self.assertEqual(yt.next_publish_slot(now=now, taken=[]).strftime("%d/%m %H:%M"), "30/10 18:00")
        # 3 khung: 3 tập liên tiếp trong một ngày rồi mới sang sáng mai.
        up.save_settings({"khung_gio": "08:00, 12:00, 18:00"})
        now = datetime(2026, 10, 30, 6, 0).astimezone()
        taken = []
        for _ in range(4):
            taken.append(yt.next_publish_slot(now=now, taken=taken))
        self.assertEqual([t.strftime("%d/%m %H:%M") for t in taken],
                         ["30/10 08:00", "30/10 12:00", "30/10 18:00", "31/10 08:00"])

    def test_web_luu_va_hien(self):
        pipe = {"upload": True}
        # taogiong_pipeline.json THẬT không được đụng: load/save pipeline trỏ vào dict giả.
        with patch.object(server, "_vram", return_value={}), \
             patch.object(server.core, "episodes_pending_upload", return_value=[]), \
             patch.object(server.core, "trinhduyet_status", return_value={}), \
             patch.object(server.core, "load_pipeline", side_effect=lambda: dict(pipe)), \
             patch.object(server.core, "save_pipeline", side_effect=pipe.update):
            c = TestClient(server.app)
            c.cookies.set(server.COOKIE, server.TOKEN)
            r = c.post("/dangyoutube/luu", data={"category_id": "22", "privacy": "schedule",
                                                  "khung_gio": "8h, 12:00, 18:00, 25:00"},
                       headers={"HX-Request": "true"})
            self.assertEqual(r.status_code, 200, r.text[:300])
            self.assertEqual(json.loads(self.f.read_text(encoding="utf-8"))["khung_gio"],
                             ["08:00", "12:00", "18:00"])
            self.assertIn("3 tập/ngày", r.text)
            # Trang chủ: ô ⏰ hiện đúng giờ đã lưu, chữ gợi ý cùng số khung.
            r = c.get("/")
            self.assertEqual(r.status_code, 200)
            self.assertIn('name="khung_gio"', r.text)
            self.assertIn('value="08:00, 12:00, 18:00"', r.text)
            self.assertIn("08:00 &amp; 12:00 &amp; 18:00", r.text)
            # Form CŨ không có ô ⏰ → không reset khung giờ.
            c.post("/dangyoutube/luu", data={"category_id": "22", "privacy": "schedule"},
                   headers={"HX-Request": "true"})
            self.assertEqual(json.loads(self.f.read_text(encoding="utf-8"))["khung_gio"],
                             ["08:00", "12:00", "18:00"])


if __name__ == "__main__":
    unittest.main()
