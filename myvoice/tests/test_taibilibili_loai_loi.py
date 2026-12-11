# -*- coding: utf-8 -*-
"""video_taibilibili.py: token dpapi + mã thoát theo LOẠI lỗi (09/12/2026).

Đêm 08→09/12/2026: app Bili23 bản mới lưu mcp_token dạng "dpapi:v1:<base64>" (mã hoá DPAPI
Windows); script gửi nguyên chuỗi → app trả 401 → runner báo "link đã xoá/sai mã (76)" và bỏ
luôn việc của tập 216 dù link tốt. Bài thử: giải mã token; lỗi tại app thoát mã 3, lỗi tại
link mã 2; runner map 3 → APP_LOI (75), còn lại → LINK_HONG (76). Không mở app, không gọi mạng."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvideo"), str(REPO / "myvoice" / "scripts"), str(REPO / "myvoice" / "web" / "runners")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import video_taibilibili as tb  # noqa: E402


@unittest.skipUnless(sys.platform == "win32", "DPAPI chỉ có trên Windows")
class TokenDpapiTests(unittest.TestCase):
    def test_giai_ma_vong_tron(self):
        goc = "abc-TOKEN-123"
        ma = tb.ma_hoa_token(goc)
        self.assertTrue(ma.startswith("dpapi:v1:"))
        self.assertEqual(tb.giai_ma_token(ma), goc)

    def test_token_thuong_giu_nguyen(self):
        self.assertEqual(tb.giai_ma_token("plain"), "plain")

    def test_base64_hong_la_loi_app(self):
        with self.assertRaises(tb.ThatBai) as cm:
            tb.giai_ma_token("dpapi:v1:@@@không-phải-base64")
        self.assertEqual(cm.exception.loai, "app")

    def test_doc_cau_hinh_giai_ma(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "config.json"
            cfg.write_text(json.dumps({"MCP": {"mcp_enabled": True, "mcp_port": 23330,
                                               "mcp_token": tb.ma_hoa_token("tk")}}), encoding="utf-8")
            with patch.object(tb, "CFG_PATH", cfg):
                self.assertEqual(tb.doc_cau_hinh(), ("http://127.0.0.1:23330/mcp", "tk"))


class LoaiLoiTests(unittest.TestCase):
    def test_ma_thoat(self):
        self.assertEqual(tb.MA_THOAT, {"khac": 1, "link": 2, "app": 3, "dai": 4})
        self.assertEqual(tb.ThatBai("x").loai, "khac")
        self.assertEqual(tb.ThatBai("x", loai="app").loai, "app")
        self.assertEqual(tb.ThatBai("x", loai="lạ").loai, "khac")

    def test_chon_tap_khong_co_tap_la_loi_link(self):
        with self.assertRaises(tb.ThatBai) as cm:
            tb.chon_tap({"episodes": []})
        self.assertEqual(cm.exception.loai, "link")

    def test_401_la_loi_app(self):
        import io
        import urllib.error
        err = urllib.error.HTTPError("u", 401, "Unauthorized", {}, io.BytesIO(b""))
        with patch.object(tb.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(tb.ThatBai) as cm:
                tb.rpc("http://127.0.0.1:1/mcp", "t", "ping")
        self.assertEqual(cm.exception.loai, "app")
        self.assertIn("Link KHÔNG hỏng", str(cm.exception))

    def test_main_thoat_dung_ma(self):
        with patch.object(tb, "doc_cau_hinh", side_effect=tb.ThatBai("app tắt", loai="app")), \
             patch.object(sys, "argv", ["x", "BV1abc", "--out", "C:/khong/co/BV1abc.mp4"]):
            with self.assertRaises(SystemExit) as cm:
                try:
                    tb.main()
                except tb.ThatBai as e:
                    sys.exit(tb.MA_THOAT[e.loai])
        self.assertEqual(cm.exception.code, 3)


class RunnerMapTests(unittest.TestCase):
    """run_episode._tai_video_bilibili: mã thoát script → LINK_HONG / APP_LOI."""

    def _chay(self, rc: int, dong: str):
        import run_episode as re_  # noqa: WPS433

        class _P:
            stdout = iter([dong + "\n"])

            def wait(self):
                return rc

        with patch.object(re_.subprocess, "Popen", return_value=_P()), \
             patch.object(re_.gui, "TAI_VE_DIR", Path(tempfile.mkdtemp(prefix="tbm_"))):
            return re_._tai_video_bilibili("https://www.bilibili.com/video/BV1QJkDzSEAQ/", "auto"), re_

    def test_ma_3_la_app_loi(self):
        (path, ly_do, ma), re_ = self._chay(3, "❌ App Bili23 từ chối token (401)")
        self.assertEqual((path, ma), ("", re_.APP_LOI))
        self.assertIn("401", ly_do)

    def test_ma_2_va_1_la_link_hong(self):
        (_, _, ma2), re_ = self._chay(2, "❌ Link không ra tập nào")
        (_, _, ma1), _ = self._chay(1, "❌ Quá giờ")
        self.assertEqual((ma2, ma1), (re_.LINK_HONG, re_.LINK_HONG))


if __name__ == "__main__":
    unittest.main()
