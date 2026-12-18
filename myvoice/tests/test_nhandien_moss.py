"""MOSS 0.9B là model nhận diện tiếng Trung MẶC ĐỊNH của myvoice (14/12/2026).

User: "đổi mặc định moss thay thế nhận diện giọng nói ở myvoice nữa, dùng cái này làm mặc
định để nhận diện giọng nói tiếng trung". Dùng lại đúng bản MOSS của myvideo/moss0.9b/
(tiến trình riêng moss_words.py); Whisper vẫn chọn được ở mọi ô Model. Không nạp model thật.
"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "myvoice" / "scripts"))
import nhandien_giongnoi as recog  # noqa: E402

from myvoice.web import server, steps  # noqa: E402


class _PopenGia:
    """Giả moss_words.py: in 2 dòng tiến độ, ghi _moss_segments.json cạnh tệp ra."""
    def __init__(self, argv, **kw):
        self.argv, self.returncode = argv, 0
        out = argv[4]
        Path(os.path.splitext(out)[0] + "_moss_segments.json").write_text(json.dumps(
            [{"start": 0, "end": 1, "text": "姑娘，戏过了"}, {"start": 2, "end": 3, "text": "你好吗？"}],
            ensure_ascii=False), encoding="utf-8")
        self.stdout = iter(["🎙 MOSS khúc 1/2 (0.0–5.0 phút): 1 đoạn · 9 s\n",
                            "🎙 MOSS khúc 2/2 (5.0–6.0 phút): 1 đoạn · 12 s\n"])

    def wait(self):
        return 0


class TestNhanDien(unittest.TestCase):
    def test_mac_dinh_va_duong_dan_dung_chung_myvideo(self):
        self.assertEqual(recog.MODEL_MAC_DINH, "moss")
        self.assertEqual(recog.MODELS[0], "moss")
        self.assertIn("large-v3", recog.MODELS)
        self.assertTrue(os.path.isfile(recog.MOSS_SCRIPT))
        self.assertEqual(Path(recog.MOSS_SCRIPT).parent, REPO / "myvideo" / "moss0.9b")

    def test_van_ban_them_cham_cuoi_luot_noi(self):
        self.assertEqual(recog._moss_van_ban([{"text": "姑娘，戏过了，"}, {"text": " "},
                                              {"text": "你好吗？"}]),
                         ["姑娘，戏过了。", "你好吗？"])
        self.assertEqual(recog.split_sentences("".join(["姑娘，戏过了。", "你好吗？"])),
                         ["姑娘，戏过了。", "你好吗？"])

    def test_transcribe_moss_tien_do_cau_va_partial(self):
        tien, cau = [], []
        with tempfile.TemporaryDirectory() as d:
            part = os.path.join(d, "p.txt")
            with patch.object(recog.subprocess, "Popen", _PopenGia) as _:
                t = recog.transcribe_moss("a.wav", on_segment=lambda c, f: cau.append(c),
                                          on_progress=tien.append, partial_path=part)
            self.assertEqual(Path(part).read_text(encoding="utf-8"), "姑娘，戏过了。你好吗？")
        self.assertEqual(t, "姑娘，戏过了。你好吗？")
        self.assertEqual(cau, ["姑娘，戏过了。", "你好吗？"])
        self.assertEqual(tien, [0.5, 0.99])

    def test_transcribe_moss_loi_tra_none(self):
        class Hong(_PopenGia):
            def __init__(self, argv, **kw):
                self.returncode, self.stdout = 1, iter([])
        with patch.object(recog.subprocess, "Popen", Hong):
            self.assertIsNone(recog.transcribe_moss("a.wav"))

    def test_transcribe_chinese_chon_duong_theo_model(self):
        with tempfile.TemporaryDirectory() as d:
            wav = os.path.join(d, "a.wav")
            Path(wav).write_bytes(b"RIFF")
            with patch.object(recog, "transcribe_moss", return_value="好。") as m, \
                    patch.object(recog, "get_model", side_effect=AssertionError("không gọi Whisper")):
                self.assertEqual(recog.transcribe_chinese(wav, speed=1.0), "好。")   # mặc định moss
            self.assertEqual(m.call_args.args[0], wav)
            with patch.object(recog, "transcribe_moss", side_effect=AssertionError("không gọi MOSS")), \
                    patch.object(recog, "get_model", side_effect=RuntimeError("whisper")):
                with self.assertRaisesRegex(RuntimeError, "whisper"):
                    recog.transcribe_chinese(wav, model_name="large-v3", speed=1.0)


class TestWebGui(unittest.TestCase):
    def test_mac_dinh_pipeline_va_argv(self):
        self.assertEqual(server.core.gui.PIPE_DEFAULTS["model"], "moss")
        with patch.object(steps.core, "load_pipeline", return_value={}):
            argv = steps._base_argv("nhandien", "x.mp4", "", False)
        self.assertEqual(argv[argv.index("--model") + 1], "moss")
        with patch.object(steps.core, "load_pipeline", return_value={"model": "large-v3"}):
            argv = steps._base_argv("nhandien", "x.mp4", "", False)
        self.assertEqual(argv[argv.index("--model") + 1], "large-v3")

    def test_o_chon_doi_qua_lai(self):
        from fastapi.testclient import TestClient
        for luu in ("moss", "large-v3"):
            with patch.object(server, "_vram", return_value={}), \
                    patch.object(server.core, "upload_slots_text", return_value="08:00"), \
                    patch.object(server.core, "load_pipeline", return_value={"model": luu}):
                client = TestClient(server.app)
                client.cookies.set(server.COOKIE, server.TOKEN)
                for trang in ("/", "/nhandien"):
                    html = client.get(trang).text
                    self.assertIn("🆕 MOSS 0.9B", html, trang)
                    self.assertIn('<option value="large-v3-turbo"', html, trang)
                    self.assertRegex(html, rf'value="{re.escape(luu)}"\s+selected', trang)


if __name__ == "__main__":
    unittest.main()
