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

    def test_bo_chia_deu_7h_20h(self):
        """10/12/2026: bộ 2/3/5/7 khung chia đều 7h–20h, làm tròn 5 phút."""
        self.assertEqual(up.khung_gio_chia_deu(2), ["07:00", "20:00"])
        self.assertEqual(up.khung_gio_chia_deu("3"), ["07:00", "13:30", "20:00"])
        self.assertEqual(up.khung_gio_chia_deu(5), ["07:00", "10:15", "13:30", "16:45", "20:00"])
        self.assertEqual(up.khung_gio_chia_deu(7),
                         ["07:00", "09:10", "11:20", "13:30", "15:40", "17:50", "20:00"])
        self.assertEqual(up.khung_gio_chia_deu(4), [])
        self.assertEqual(up.khung_gio_chia_deu("x"), [])
        self.assertEqual(up.khung_gio_bo_hien_tai(["20:00", "7h", "13:30"]), 3)
        self.assertEqual(up.khung_gio_bo_hien_tai(["08:00", "12:00", "18:00"]), None)
        self.assertEqual(up.khung_gio_bo_hien_tai("07:00, 20:00"), 2)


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

    def test_chon_bo_ghi_thang_vao_cai_dat(self):
        """Chọn bộ 5 khung → dang_tudong.json có đúng 5 giờ; API và chữ gợi ý đọc ra cùng bộ."""
        up.save_settings({"khung_gio": up.khung_gio_chia_deu(5)})
        self.assertEqual(yt.upload_slots(), [(7, 0), (10, 15), (13, 30), (16, 45), (20, 0)])
        self.assertEqual(up.khung_gio_bo_hien_tai(), 5)
        now = datetime(2026, 10, 30, 6, 0).astimezone()
        self.assertEqual(yt.next_publish_slot(now=now, taken=[]).strftime("%d/%m %H:%M"), "30/10 07:00")
        up.save_settings({"khung_gio": "08:00, 10:00"})
        self.assertIsNone(up.khung_gio_bo_hien_tai())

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


class GuiBoKhungTests(unittest.TestCase):
    """Ô chọn 2/3/5/7 khung trên GUI amain (10/12/2026): chọn là ghi dang_tudong.json và đổi
    chữ gợi ý + nút ⑥; "Tự gõ" giữ nguyên. Chỉ gọi các phương thức trên một đối tượng gọn,
    không dựng cả App; bỏ qua khi máy không có màn hình."""

    def setUp(self):
        import tkinter as tk
        from tkinter import ttk
        from myvoice.web import core
        self.gui = core.gui
        self.tmp = Path(tempfile.mkdtemp(prefix="khunggio_gui_"))
        self._p = patch.object(up, "SETTINGS_FILE", self.tmp / "dang_tudong.json")
        self._p.start()
        self.addCleanup(self._p.stop)
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            raise unittest.SkipTest(f"không mở được Tk: {e}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        App = self.gui.App

        class Gon:   # chỉ các phương thức khung giờ của App, không dựng cả cửa sổ
            _chon_khung_bo = App._chon_khung_bo
            _refresh_upload_slots_text = App._refresh_upload_slots_text
            _upload_slots_hint = staticmethod(App._upload_slots_hint)
            _khung_bo_hien_tai = staticmethod(App._khung_bo_hien_tai)
        self.obj = Gon()
        self.obj.var_khung_bo = tk.StringVar(value=App._khung_bo_hien_tai())
        self.obj.lbl_upload_slots = ttk.Label(self.root, text="")
        self.obj.recog_upload_btn = ttk.Button(self.root, text="")

    def test_chon_bo_roi_tu_go(self):
        App = self.gui.App
        self.assertEqual(self.obj.var_khung_bo.get(), "tu")          # mặc định 08/12/18 không trùng bộ
        self.obj.var_khung_bo.set("5")
        self.obj._chon_khung_bo()
        self.assertEqual(json.loads(up.SETTINGS_FILE.read_text(encoding="utf-8"))["khung_gio"],
                         ["07:00", "10:15", "13:30", "16:45", "20:00"])
        self.assertIn("07:00 & 10:15 & 13:30 & 16:45 & 20:00", self.obj.lbl_upload_slots.cget("text"))
        self.assertIn("mỗi ngày 5 tập", self.obj.lbl_upload_slots.cget("text"))
        self.assertIn("hẹn 07:00 & 10:15", self.obj.recog_upload_btn.cget("text"))
        self.assertEqual(App._khung_bo_hien_tai(), "5")
        # "Tự gõ": không ghi gì, giờ đã lưu giữ nguyên.
        self.obj.var_khung_bo.set("tu")
        self.obj._chon_khung_bo()
        self.assertEqual(up.khung_gio_text(up.load_settings()["khung_gio"]),
                         ["07:00", "10:15", "13:30", "16:45", "20:00"])
        self.obj.var_khung_bo.set("2")
        self.obj._chon_khung_bo()
        self.assertEqual(up.upload_slots(), [(7, 0), (20, 0)])


if __name__ == "__main__":
    unittest.main()
