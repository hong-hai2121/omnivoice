# -*- coding: utf-8 -*-
"""Bỏ qua video nguồn QUÁ DÀI (11/12/2026, user: "video nào 2h không chạy, bỏ qua").

Tập 241 (BV1Znnr6aEJa) dài 240 phút, 3 GB → 4673 câu; tải + nhận diện + dịch xong mới thấy.
Giờ: ô "Bỏ qua video dài hơn" (phút, mặc định 120) → steps.py truyền --toi-da-phut → runner:
- link Bilibili: script tải đọc episodes[].duration của app Bili23 NGAY lúc phân tích link,
  dài quá thì thoát mã 4, không tải; runner map 4 → QUA_DAI (74);
- file đã có / local / mp3: runner đo ffprobe → QUA_DAI;
- hàng đợi coi 74 là dừng CÓ CHỦ Ý (soft fail, không tạm dừng, không note sổ link lỗi).
Không tải gì thật, không mở app, không gọi ffprobe thật.

Chạy từ gốc repo:  venv\\Scripts\\python.exe -m unittest myvoice/tests/test_video_qua_dai.py
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from myvoice.web import core, server, steps
from myvoice.web.runners import run_episode as re_

gui = core.gui

_spec = importlib.util.spec_from_file_location("video_taibilibili_dai", re_.TAIBILI_SCRIPT)
tb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tb)

LINK = "https://www.bilibili.com/video/BV1Znnr6aEJa/"
KQ_4H = {"link_target_episode_id": "1",
         "episodes": [{"episode_id": "1", "title": "九个同事", "duration": 14424}]}


class ScriptTaiTests(unittest.TestCase):
    def test_ma_thoat_dai_la_4(self):
        self.assertEqual(tb.MA_THOAT["dai"], 4)
        self.assertEqual(tb.ThatBai("x", loai="dai").loai, "dai")

    def test_thoi_luong_tu_parse_url(self):
        self.assertEqual(tb.thoi_luong_giay(KQ_4H, "1"), 14424)
        self.assertEqual(tb.thoi_luong_giay(KQ_4H, "2"), 0)
        self.assertEqual(tb.thoi_luong_giay({"episodes": [{"episode_id": "1", "duration": "x"}]}, "1"), 0)
        self.assertEqual(tb.thoi_luong_giay({}, "1"), 0)

    def test_dai_qua_thi_khong_tai(self):
        with self.assertRaises(tb.ThatBai) as cm:
            tb.kiem_thoi_luong(KQ_4H, "1", 120)
        self.assertEqual(cm.exception.loai, "dai")
        self.assertIn("240 phút", str(cm.exception))
        self.assertIn("120", str(cm.exception))

    def test_trong_gioi_han_hoac_khong_gioi_han_thi_qua(self):
        self.assertEqual(tb.kiem_thoi_luong(KQ_4H, "1", 300), 14424)
        self.assertEqual(tb.kiem_thoi_luong(KQ_4H, "1", 0), 14424)
        # App không báo thời lượng → không chặn ở script (runner đo lại bằng ffprobe).
        self.assertEqual(tb.kiem_thoi_luong({"episodes": [{"episode_id": "1"}]}, "1", 120), 0)

    def test_co_flag_trong_argparse(self):
        ap_args = tb.main.__code__.co_consts
        self.assertTrue(any("--toi-da-phut" in str(c) for c in ap_args))


class RunnerTests(unittest.TestCase):
    def _chay(self, rc: int, dong: str, toi_da: float):
        class _P:
            stdout = iter([dong + "\n"])

            def wait(self):
                return rc

        lenh = {}

        def popen(argv, **kw):
            lenh["argv"] = argv
            return _P()

        with patch.object(re_.subprocess, "Popen", side_effect=popen), \
             patch.object(re_.gui, "TAI_VE_DIR", Path(tempfile.mkdtemp(prefix="qd_"))):
            return re_._tai_video_bilibili(LINK, "auto", toi_da), lenh["argv"]

    def test_ma_4_la_qua_dai_va_flag_duoc_truyen(self):
        (path, ly_do, ma), argv = self._chay(4, "❌ Video dài 240 phút, quá giới hạn 120 phút", 120)
        self.assertEqual((path, ma), ("", re_.QUA_DAI))
        self.assertIn("240 phút", ly_do)
        i = argv.index("--toi-da-phut")
        self.assertEqual(argv[i + 1], "120")

    def test_khong_gioi_han_thi_khong_truyen_flag(self):
        _, argv = self._chay(2, "❌ Link không ra tập nào", 0)
        self.assertNotIn("--toi-da-phut", argv)

    def test_ma_2_van_la_link_hong(self):
        (_, _, ma), _ = self._chay(2, "❌ Link không ra tập nào", 120)
        self.assertEqual(ma, re_.LINK_HONG)

    def test_file_local_dai_qua_thi_bo_qua(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "goc.mp4"
            f.write_bytes(b"0")
            with patch.object(re_, "_thoi_luong_phut", return_value=240.4), \
                 patch.object(re_, "note_link_loi") as note:
                media, ly_do, ma = re_._fetch_media(str(f), "241", "auto", 120)
            self.assertEqual((media, ma), ("", re_.QUA_DAI))
            self.assertIn("240 phút", ly_do)
            self.assertIn("120", ly_do)
            note.assert_not_called()           # không phải link hỏng → không note sổ

    def test_file_local_ngan_hoac_khong_gioi_han_thi_dung(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "goc.mp4"
            f.write_bytes(b"0")
            with patch.object(re_, "_thoi_luong_phut", return_value=240.4):
                self.assertEqual(re_._fetch_media(str(f), "1", "auto", 0), (str(f), "", 0))
            with patch.object(re_, "_thoi_luong_phut", return_value=38.0):
                self.assertEqual(re_._fetch_media(str(f), "1", "auto", 120), (str(f), "", 0))

    def test_video_bilibili_da_co_san_cung_do_lai(self):
        """File <mã BV>.mp4 có sẵn → script thoát 0 ngay (không hỏi app) → runner đo ffprobe."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "BV1Znnr6aEJa.mp4"
            out.write_bytes(b"0" * 10)

            class _P:
                stdout = iter(["✅ Đã có sẵn BV1Znnr6aEJa.mp4 — bỏ qua tải.\n"])

                def wait(self):
                    return 0

            with patch.object(re_.subprocess, "Popen", return_value=_P()), \
                 patch.object(re_.gui, "TAI_VE_DIR", Path(d)), \
                 patch.object(re_, "_thoi_luong_phut", return_value=240.4), \
                 patch.object(re_, "note_link_loi") as note:
                media, ly_do, ma = re_._fetch_media(LINK, "241", "auto", 120)
            self.assertEqual((media, ma), ("", re_.QUA_DAI))
            note.assert_not_called()

    def test_step_tai_tra_qua_dai(self):
        with patch.object(re_, "_fetch_media", return_value=("", "Video dài 240 phút", re_.QUA_DAI)), \
             patch.object(re_.gui, "find_zh_docx", return_value=None):
            self.assertEqual(re_.step_tai(Path("."), "241", LINK, False, "auto", 120), re_.QUA_DAI)

    def test_thoi_luong_phut_khong_co_file_la_0(self):
        self.assertEqual(re_._thoi_luong_phut(""), 0.0)
        self.assertEqual(re_._thoi_luong_phut(r"C:\khong\co\file.mp4"), 0.0)
        self.assertEqual(re_._qua_dai(r"C:\khong\co\file.mp4", 120), "")


class CaiDatTests(unittest.TestCase):
    def test_mac_dinh_120_phut(self):
        self.assertEqual(gui.PIPE_DEFAULTS["toi_da_phut"], 120)

    def test_chuan_toi_da_phut(self):
        self.assertEqual(gui.chuan_toi_da_phut("90"), 90)
        self.assertEqual(gui.chuan_toi_da_phut(" 150.0 "), 150)
        self.assertEqual(gui.chuan_toi_da_phut("0"), 0)          # 0 = không giới hạn
        self.assertEqual(gui.chuan_toi_da_phut(0), 0)
        for la in ("", None, "abc", "-5"):
            self.assertEqual(gui.chuan_toi_da_phut(la), 120)

    def test_steps_truyen_flag_tu_pipe(self):
        with patch.object(core, "load_pipeline", return_value={"toi_da_phut": 90}):
            argv = steps._base_argv("tai", LINK, "241", False)
        i = argv.index("--toi-da-phut")
        self.assertEqual(argv[i + 1], "90")
        with patch.object(core, "load_pipeline", return_value={}):
            argv = steps._base_argv("tai", LINK, "241", False)
        self.assertEqual(argv[argv.index("--toi-da-phut") + 1], "120")

    def test_ma_74_la_dung_co_chu_y_khong_tam_dung(self):
        self.assertEqual(steps.QUA_DAI_CODE, re_.QUA_DAI)
        self.assertNotIn(steps.QUA_DAI_CODE, steps.PAUSE_CODES)
        with patch.object(core, "load_pipeline", return_value={}), \
             patch.object(steps, "_write_tts_json", return_value=("x.json", "")):
            step, err = steps.resume_step(["tai", "recognize"], LINK, "241")
            self.assertEqual(err, "")
            self.assertIn(steps.QUA_DAI_CODE, step.soft_fail_codes)
            self.assertNotIn(steps.QUA_DAI_CODE, step.pause_codes)
            built, err = steps.build_steps(["recognize"], LINK, "241")
        self.assertEqual(err, "")
        for s in built:
            self.assertIn(steps.QUA_DAI_CODE, s.soft_fail_codes)

    def test_server_nho_o_tu_form(self):
        pipe = {"bili_quality": "auto", "toi_da_phut": 120}
        server._nho_bili_quality(pipe, {"toi_da_phut": "90"})
        self.assertEqual(pipe["toi_da_phut"], 90)
        server._nho_bili_quality(pipe, {})                    # form cũ thiếu ô → giữ
        self.assertEqual(pipe["toi_da_phut"], 90)
        server._nho_bili_quality(pipe, {"toi_da_phut": ""})   # ô trống → giữ
        self.assertEqual(pipe["toi_da_phut"], 90)
        server._nho_bili_quality(pipe, {"toi_da_phut": "0"})  # 0 = không giới hạn, phải lưu
        self.assertEqual(pipe["toi_da_phut"], 0)

    def test_template_co_o(self):
        html = (core.WEB_DIR / "templates" / "_bili_quality.html").read_text(encoding="utf-8")
        self.assertIn('name="toi_da_phut"', html)
        self.assertIn("Bỏ qua video dài hơn", html)


if __name__ == "__main__":
    unittest.main()
