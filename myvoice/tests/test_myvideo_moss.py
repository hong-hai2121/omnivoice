"""MOSS-Transcribe-Diarize 0.9B làm model nhận diện mặc định của myvideo ① (13/12/2026).

User: "đặt nó làm mặc định thay thế cho whisper luôn, cập nhật webview có thể chuyển đổi qua
lại". Mã MOSS nằm gọn trong myvideo/moss0.9b/ (user: "đừng để lẫn lộn lung tung").
Không nạp model thật ở đây — chỉ kiểm bộ chuyển đoạn → chữ, chia khúc, tên tệp mốc giờ,
đường gọi tiến trình và web (mặc định + ô chọn đủ MOSS lẫn Whisper).
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "myvideo"))
import video_chamlai_srt as v  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "moss_words", REPO / "myvideo" / "moss0.9b" / "moss_words.py")
mw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mw)


class TestMossWords(unittest.TestCase):
    def test_doan_sang_chu_chia_deu_them_cham_het_ve(self):
        w = mw.doan_sang_chu([{"start": 1.0, "end": 2.0, "text": "姑娘，戏过了"},
                              {"start": 3.0, "end": 3.5, "text": "你好吗？"}])
        self.assertEqual([x[2] for x in w], ["姑", "娘,", "戏", "过", "了。", "你", "好", "吗?"])
        self.assertEqual(w[0][:2], [1.0, 1.2])
        self.assertEqual(w[4][1], 2.0)
        self.assertEqual([x[3] for x in w], [0, 0, 0, 0, 1, 0, 0, 1])
        self.assertTrue(v.co_ranh_gioi(w))
        # Định dạng phải chạy thẳng qua build_subs của Whisper: mỗi đoạn một câu.
        subs = v.build_subs(w, max_chars=0, hard_max=0, min_chars=1)
        self.assertEqual([s[2] for s in subs], ["姑娘,戏过了。", "你好吗?"])

    def test_so_latin_va_tieng_anh(self):
        w = mw.doan_sang_chu([{"start": 0, "end": 1, "text": "半夜12点"}])
        self.assertEqual([x[2] for x in w], ["半", "夜", "12", "点。"])
        w = mw.doan_sang_chu([{"start": 0, "end": 2, "text": "I don't know"}], lang="en")
        self.assertEqual([x[2] for x in w], ["I", "don't", "know."])

    def test_chia_khuc_cat_cho_lang(self):
        import numpy as np
        sr = mw.SR
        self.assertEqual(mw.moc_cat(np.ones(200 * sr, dtype=np.float32)), [(0, 200 * sr)])
        a = np.ones(700 * sr, dtype=np.float32)
        a[int(310 * sr):int(311 * sr)] = 0                     # chỗ lặng gần mốc 300 s
        moc = mw.moc_cat(a)
        self.assertGreaterEqual(len(moc), 2)
        self.assertEqual(moc[0][0], 0)
        self.assertEqual(moc[-1][1], len(a))
        self.assertTrue(310 * sr <= moc[0][1] <= 311 * sr)
        for (x0, x1), (y0, _) in zip(moc, moc[1:]):
            self.assertEqual(x1, y0)

    def test_bi_cut(self):
        self.assertFalse(mw.bi_cut({"text": "[1.0][S01]好[2.5]", "generated_tokens": 10}, 4096))
        self.assertTrue(mw.bi_cut({"text": "[1.0][S01]好[2.5][3.0][S02]你说", "generated_tokens": 10}, 4096))
        self.assertTrue(mw.bi_cut({"text": "[1.0][S01]好[2.5]", "generated_tokens": 4096}, 4096))
        self.assertFalse(mw.bi_cut({"text": "", "generated_tokens": 0}, 4096))

    def _chay(self, tra_loi, dai=100, vad=lambda a, b: [], so_khuc=None):
        """Chạy nhan_dien với MOSS giả: tra_loi(số lượt, giây audio nhận) → (text, token).
        Trả (độ dài audio từng lượt, câu ra)."""
        import re
        import types
        import numpy as np
        import soundfile as sf
        import torch  # noqa: F401 — nạp TRƯỚC patch.dict: gỡ khỏi sys.modules rồi nạp lại thì torch vỡ
        sr, luot = mw.SR, []

        def gen(model, processor, msgs, max_new_tokens, **kw):
            luot.append(round(len(sf.read(msgs[0]["content"][0]["audio"])[0]) / sr, 1))
            text, tok = tra_loi(len(luot), luot[-1])
            return {"text": text, "generated_tokens": tok}

        class Seg:
            def __init__(self, a, b, t):
                self.start, self.end, self.speaker, self.text = a, b, "S01", t

        def parse(text):
            return [Seg(float(a), float(b), t) for a, t, b in
                    re.findall(r"\[([\d.]+)\]\[S\d+\]([^\[]+)\[([\d.]+)\]", text)]
        gia = {"moss_transcribe_diarize": types.SimpleNamespace(parse_transcript=parse),
               "moss_transcribe_diarize.inference_utils": types.SimpleNamespace(
                   DEFAULT_PROMPT="p", generate_transcription=gen,
                   load_audio_item=lambda p, sampling_rate: np.zeros(dai * sr, dtype=np.float32))}
        with patch.dict(sys.modules, gia), \
                patch.object(mw, "tieng_noi", side_effect=lambda au, a, b: vad(a, b)), \
                patch.object(mw, "nap_model",
                             return_value=(None, None, types.SimpleNamespace(type="cpu"), None)):
            _, segs = mw.nhan_dien("x.wav", so_khuc=so_khuc)
        return luot, segs

    def test_cham_tran_thi_nghe_tiep_phan_con_lai(self):
        """14/12/2026: bản ghi cụt giữa khúc (phim 《我家超市…》 mất phút 25:50) → gọi lượt 2
        từ cuối câu trọn vẹn cuối cùng; mốc giờ lượt 2 cộng đúng chỗ bắt đầu."""
        def tl(n, giay):
            if n == 1:            # lượt 1: cụt sau câu thứ 2
                return "[1.0][S01]甲[2.0][3.0][S02]乙[40.0][41.0][S01]丙", 4096
            return "[0.5][S01]丁[2.0]", 20
        luot, segs = self._chay(tl)
        self.assertEqual(luot, [100.0, 60.0])                      # lượt 2 nghe từ giây 40
        self.assertEqual([s["text"] for s in segs], ["甲", "乙", "丁"])
        self.assertEqual(segs[-1]["start"], 40.5)

    def test_bo_lap(self):
        def c(t, a):
            return {"start": a, "end": a + 1, "text": t}
        segs = [c("你说什么", 0)] + [c("我不知道。", k) for k in range(1, 7)] + [c("好", 9)]
        ra, lap = mw.bo_lap(segs)
        self.assertEqual([s["text"] for s in ra], ["你说什么", "我不知道。", "好"])
        self.assertEqual(lap, [(2, 7)])
        # Lặp 3 lần là chuyện thường; câu ngắn 嗯 phải lặp ≥ 6 lần mới tính kẹt
        ra, lap = mw.bo_lap([c("我不知道", k) for k in range(3)] + [c("嗯", k) for k in range(5)])
        self.assertEqual((len(ra), lap), (8, []))

    def test_lo_hong_chi_lay_quang_co_tieng(self):
        segs = [{"start": 0, "end": 10, "text": "a"}, {"start": 70, "end": 80, "text": "b"},
                {"start": 90, "end": 95, "text": "c"}]
        self.assertEqual(mw.quang_trong(segs, 130), [(10, 70), (95, 130)])
        tieng = {(10, 70): [(30.0, 40.0), (50.0, 55.0)], (95, 130): [(100.0, 103.0)]}
        lo = mw.lo_hong(segs, 130, lambda a, b: tieng[(a, b)])
        self.assertEqual(lo, [(29.5, 55.5)])         # 95–130 chỉ 3 s tiếng → bỏ qua
        self.assertEqual(mw.lo_hong(segs, 130, lambda a, b: tieng[(a, b)], [(91, 94)]),
                         [(29.5, 55.5), (91, 94)])

    def test_quang_trong_co_tieng_thi_nghe_lai(self):
        """MOSS kết thúc êm (có mốc đóng câu) mà bỏ sót 30–60 s → VAD thấy tiếng → nghe lại
        đúng quãng đó, câu mới cộng mốc đúng chỗ; nghe lại vẫn trống thì chỉ báo ⚠️."""
        def tl(n, giay):
            if n == 1:
                return "[1.0][S01]甲[29.0][61.0][S02]乙[100.0]", 50
            return "[1.0][S01]丙[10.0][12.0][S01]丁[28.0]", 50
        luot, segs = self._chay(tl, dai=100, vad=lambda a, b: [(a + 1, b - 1)])
        self.assertEqual(luot, [100.0, 31.0])                     # quãng 29–61, VAD 30–60 → 29.5–60.5
        self.assertEqual([s["text"] for s in segs], ["甲", "丙", "丁", "乙"])
        self.assertEqual(segs[1]["start"], 30.5)

    def test_vad_hong_khong_lam_hong_nhan_dien(self):
        def tl(n, giay):
            return "[1.0][S01]甲[2.0]", 10
        def vad(a, b):
            raise RuntimeError("onnx")
        luot, segs = self._chay(tl, vad=vad)
        self.assertEqual(([s["text"] for s in segs], luot), (["甲"], [100.0]))

    def test_so_khuc_dung_giua_chung_thi_nghe_tiep(self):
        """User 14/12/2026: phim 30 tiếng dừng/tắt máy giữa chừng không phải làm lại —
        khúc đã xong nằm trong sổ, lần sau chỉ nghe khúc dở trở đi."""
        dung = {"bat": True}

        def tl(n, giay):
            if dung["bat"] and n == 2:
                raise KeyboardInterrupt          # tắt giữa khúc 2
            return f"[1.0][S01]句{n}[3.0]", 10
        with tempfile.TemporaryDirectory() as d:
            so = os.path.join(d, "w_moss_khuc.json")
            with self.assertRaises(KeyboardInterrupt):
                self._chay(tl, dai=700, so_khuc=so)
            self.assertEqual(len(json.loads(Path(so).read_text(encoding="utf-8"))["xong"]), 1)
            dung["bat"] = False
            luot, segs = self._chay(tl, dai=700, so_khuc=so)
            self.assertEqual(len(luot), 2)                       # chỉ khúc 2, 3
            self.assertEqual([s["text"] for s in segs], ["句1", "句1", "句2"])
            self.assertEqual([s["start"] for s in segs], [1.0, 271.1, 541.2])
            # Đổi cách nghe (trần token) → sổ cũ bỏ, nghe lại cả 3 khúc
            with patch.object(mw, "TOKEN_LUOT", 9999):
                luot, _ = self._chay(tl, dai=700, so_khuc=so)
            self.assertEqual(len(luot), 3)

    def test_main_xong_thi_bo_so_khuc(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "v_words_moss.json")
            so = os.path.join(d, "v_words_moss_moss_khuc.json")
            Path(so).write_text("{}", encoding="utf-8")
            seg = [{"start": 0, "end": 1, "text": "收到"}]
            with patch.object(mw, "nhan_dien", return_value=("raw", seg)) as nd:
                self.assertEqual(mw.main(["a.wav", out]), 0)
            self.assertEqual(nd.call_args[0][2], so)
            self.assertFalse(os.path.exists(so))

    def test_tu_segments_khong_nap_model(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "v_x0.8_words_moss.json")
            Path(d, "v_x0.8_words_moss_moss_segments.json").write_text(
                json.dumps([{"start": 0, "end": 1, "text": "收到"}]), encoding="utf-8")
            with patch.object(mw, "nhan_dien", side_effect=AssertionError("không được nạp")):
                self.assertEqual(mw.main(["--tu-segments", out]), 0)
            self.assertEqual(json.loads(Path(out).read_text(encoding="utf-8"))[-1][2], "到。")


class TestBuocMot(unittest.TestCase):
    def test_mac_dinh_moss_va_tep_moc_gio_rieng(self):
        self.assertEqual(v.MODEL_MAC_DINH, "moss")
        self.assertTrue(os.path.isfile(v.MOSS_SCRIPT))
        self.assertIn(os.sep + "moss0.9b" + os.sep, v.MOSS_SCRIPT)
        p = lambda lang, m: os.path.basename(v.words_json_path("o", "video", "_x0.8", lang, m))  # noqa: E731
        self.assertEqual(p("zh", "large-v3"), "video_x0.8_words.json")          # tên cũ giữ nguyên
        self.assertEqual(p("zh", "large-v3-turbo"), "video_x0.8_words.json")
        self.assertEqual(p("zh", "moss"), "video_x0.8_words_moss.json")
        self.assertEqual(p("en", "moss"), "video_x0.8_words_en_moss.json")

    def test_transcribe_moss_goi_tien_trinh_rieng(self):
        with tempfile.TemporaryDirectory() as d:
            wj = os.path.join(d, "w.json")

            def gia(argv, **kw):
                self.assertEqual(argv[2], v.MOSS_SCRIPT)
                self.assertEqual(argv[-2:], ["--lang", "zh"])
                Path(argv[4]).write_text('[[0, 1, "好。", 1]]', encoding="utf-8")
                return type("R", (), {"returncode": 0})()
            with patch.object(v.subprocess, "run", side_effect=gia):
                self.assertEqual(v.transcribe_moss("a.wav", wj), [[0, 1, "好。", 1]])
            with patch.object(v.subprocess, "run", return_value=type("R", (), {"returncode": 1})()):
                os.remove(wj)
                self.assertEqual(v.transcribe_moss("a.wav", wj), [])


class TestWeb(unittest.TestCase):
    def test_mac_dinh_va_o_chon_doi_qua_lai(self):
        from fastapi.testclient import TestClient
        from web import server as sv, steps as st
        self.assertEqual(sv.DEFAULTS["model"], "moss")
        src = str(REPO / "myvideo" / "output" / "x.mp4")
        for m in ("moss", "large-v3"):
            argv = st._steps_for(["cham"], src, st.base_for(src, "0.8"),
                                 {**sv.DEFAULTS, "model": m})[0].argv
            self.assertEqual(argv[argv.index("--model") + 1], m)
        h = TestClient(sv.app).get("/?token=" + sv.TOKEN).text   # GET không ghi cài đặt
        for m in ("moss", "large-v3", "large-v3-turbo", "medium"):
            self.assertIn(f'<option value="{m}"', h)
        self.assertIn("MOSS 0.9B", h)


if __name__ == "__main__":
    unittest.main()
