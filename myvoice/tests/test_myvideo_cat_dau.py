# -*- coding: utf-8 -*-
"""✂ Bỏ N giây đầu video gốc trước khi làm video nền (myvideo, 11/12/2026) — user: "cắt số giây
đầu video trước khi làm video nền, cùng cấp với tắt âm thanh video gốc; đoạn đầu vẫn cần nhận
diện giọng nói trước khi cắt; mặc định 5s có thể thay đổi sau".

• video_chamlai_srt.cat_dau_subs: SRT (mốc theo video đã chậm) dời lên cat_dau/speed; câu nằm
  quá nửa trong quãng bỏ thì bỏ, câu vắt qua mốc giữ và kéo đầu về 0.
• slow_video(tu=N, dai=None): render từ giây N tới hết; 🔇 tat_dau còn lại = tat_dau − N.
• video_dung_duoc: video chậm có sẵn mà lệch thời lượng → render lại.
• steps: ô bật → lệnh ① mang --cat-dau <giây>; lối cắt gốc trước chỉ đoạn 1; ô tắt → không.
• server: mặc định bật 5 s; đọc ô form cat_dau / cat_dau_giay; trang chủ có ô tick có chữ."""
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvideo")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
with patch.object(threading.Thread, "start", lambda self: None):     # không bật luồng nền
    from myvideo.web import chinhtruoc as ct, server as sv, steps as st
import doan  # noqa: E402
import video_chamlai_srt as vc  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="catdau_"))
NGUON = TMP / "nguon" / "Phim Dai.mp4"


def _dung_nguon(giay: int = 10) -> None:
    """Video `giay` giây, tiếng sine 440 Hz đều suốt."""
    NGUON.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", f"testsrc=size=160x90:rate=25:duration={giay}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={giay}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest",
                    str(NGUON)], check=True, timeout=120)


def _max_volume(p: Path, tu: float, dai: float) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{tu}", "-t", f"{dai}", "-i", str(p),
                        "-vn", "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=120)
    m = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", r.stderr)
    assert m, r.stderr
    return float("-inf") if m.group(1) == "-inf" else float(m.group(1))


def setUpModule():
    _dung_nguon()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class SubsTests(unittest.TestCase):
    def test_doi_moc_va_bo_cau_dau(self):
        subs = [[0.0, 3.0, "nhạc hiệu"], [3.0, 7.0, "lời mở đầu"], [5.5, 9.0, "vắt qua mốc"],
                [9.0, 12.0, "câu sau"]]
        # 5 s gốc ở 0,8 = 6,25 s bản chậm: 2 câu đầu (giữa câu < 6,25) bỏ; câu 5,5→9 giữa = 7,25 giữ.
        ra, bo = vc.cat_dau_subs(subs, 5, speed=0.8)
        self.assertEqual(bo, 2)
        self.assertEqual([s[2] for s in ra], ["vắt qua mốc", "câu sau"])
        self.assertEqual(ra[0][0], 0.0)                 # đầu câu vắt qua kéo về 0
        self.assertAlmostEqual(ra[0][1], 2.75)
        self.assertAlmostEqual(ra[1][0], 2.75)
        self.assertAlmostEqual(ra[1][1], 5.75)

    def test_khong_cat_thi_nguyen_si(self):
        subs = [[0.0, 3.0, "a"]]
        self.assertEqual(vc.cat_dau_subs(subs, 0, 0.8), (subs, 0))
        self.assertEqual(vc.cat_dau_subs(subs, -3, 0.8), (subs, 0))


class RenderTests(unittest.TestCase):
    def test_render_bo_4_giay_goc(self):
        """Nguồn 10 s, bỏ 4 s gốc, chậm 0,8 → còn 6/0,8 = 7,5 s, tiếng còn đủ."""
        dst = TMP / "cat_x0.8.mp4"
        self.assertEqual(vc.slow_video(str(NGUON), str(dst), speed=0.8, tu=4), str(dst))
        self.assertAlmostEqual(doan.thoi_luong(dst), 7.5, delta=0.6)
        self.assertGreater(_max_volume(dst, 0.2, 4), -20)

    def test_bo_dau_kem_tat_tieng(self):
        """Bỏ 4 s + 🔇 tắt 6 s gốc → bản chậm chỉ còn (6−4)/0,8 = 2,5 s đầu im, sau có tiếng."""
        dst = TMP / "cat_tat_x0.8.mp4"
        self.assertEqual(vc.slow_video(str(NGUON), str(dst), speed=0.8, tu=4, tat_dau=6), str(dst))
        self.assertLess(_max_volume(dst, 0.2, 2.0), -60)
        self.assertGreater(_max_volume(dst, 3.5, 3), -20)

    def test_video_dung_duoc_lech_thi_render_lai(self):
        dst = TMP / "kiem_x0.8.mp4"
        self.assertEqual(vc.slow_video(str(NGUON), str(dst), speed=0.8), str(dst))   # 12,5 s
        self.assertTrue(vc.video_dung_duoc(str(dst), 12.5))
        self.assertTrue(vc.video_dung_duoc(str(dst), None))
        self.assertFalse(vc.video_dung_duoc(str(dst), 6.25))       # vừa bật ✂ bỏ 5 s → lệch
        self.assertFalse(vc.video_dung_duoc(str(TMP / "khong_co.mp4"), 1))
        hong = TMP / "hong_x0.8.mp4"
        hong.write_bytes(b"\x00" * 100)
        self.assertFalse(vc.video_dung_duoc(str(hong), None))


class StepsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = TMP / "out_steps"
        cls.caidat = TMP / "web_settings.json"
        cls._va = [patch.object(sv, "SETTINGS_FILE", cls.caidat),
                   patch.object(sv, "OUTPUT_DIR", cls.out), patch.object(st, "OUTPUT_DIR", cls.out),
                   patch.object(ct, "KHO_FILE", TMP / "chinh_truoc.json"),
                   patch.object(ct, "XEM_DIR", TMP / "xemtruoc"),
                   patch.object(sv.q, "note", lambda *a, **k: None)]
        for p in cls._va:
            p.start()
        cls.c = TestClient(sv.app)
        cls.c.cookies.set(sv.COOKIE, sv.TOKEN)

    @classmethod
    def tearDownClass(cls):
        for p in cls._va:
            p.stop()

    def setUp(self):
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir()
        self.caidat.write_text("{}", encoding="utf-8")
        self.s = dict(sv.DEFAULTS, speed="0.8", chia_goc=False, chiadoan=False,
                      xuat_short=False, xuat_1h=False)

    @staticmethod
    def _b1(steps):
        return [x for x in steps if x.label.startswith("①")]

    def test_cat_dau_giay(self):
        self.assertEqual(st.cat_dau_giay(dict(cat_dau=False, cat_dau_giay="5")), 0.0)
        self.assertEqual(st.cat_dau_giay(dict(cat_dau=True, cat_dau_giay="5")), 5.0)
        self.assertEqual(st.cat_dau_giay(dict(cat_dau=True, cat_dau_giay="2,5")), 2.5)
        self.assertEqual(st.cat_dau_giay(dict(cat_dau=True, cat_dau_giay="rác")), 5.0)
        self.assertEqual(st.cat_dau_giay(dict(cat_dau=True, cat_dau_giay="0")), 0.0)
        self.assertEqual(st.cat_dau_giay(dict(cat_dau=True)), 5.0)

    def test_mac_dinh_tat_bat_thi_5_giay(self):
        self.assertFalse(sv.DEFAULTS["cat_dau"])          # mặc định TẮT (bên myvideo chỉ là ô làm thêm)
        self.assertEqual(sv.DEFAULTS["cat_dau_giay"], "5")
        _, steps, err = st.build("tatca", str(NGUON), dict(self.s, cat_dau=True))
        self.assertEqual(err, "")
        b1 = self._b1(steps)[0]
        self.assertEqual(b1.argv[b1.argv.index("--cat-dau") + 1], "5")
        self.assertIn("✂ bỏ 5s đầu", b1.label)
        for x in steps:                        # ②③④ không dính cờ
            if not x.label.startswith("①"):
                self.assertNotIn("--cat-dau", x.argv, x.label)

    def test_tat_o_khong_gui_co(self):
        _, steps, err = st.build("cham", str(NGUON), dict(self.s, cat_dau=False))
        self.assertEqual(err, "")
        b1 = self._b1(steps)[0]
        self.assertNotIn("--cat-dau", b1.argv)
        self.assertNotIn("✂ bỏ", b1.label)

    def test_ban_thu_3_phut_cung_bo_dau(self):
        _, steps, err = st.build("thu3p", str(NGUON), dict(self.s, cat_dau=True, cat_dau_giay="8"))
        self.assertEqual(err, "")
        b1 = self._b1(steps)[0]
        self.assertEqual(b1.argv[b1.argv.index("--cat-dau") + 1], "8")

    def test_cat_goc_truoc_chi_doan_1(self):
        s = dict(self.s, cat_dau=True, chia_goc=True, chiadoan=True, chia_goc_phut="60")
        base = self.out / "Phim Dai" / "video_x0.8"
        steps = st._steps_goc(["cham", "dich"], str(NGUON), base, s, 3)
        b1 = self._b1(steps)
        self.assertEqual(len(b1), 3)
        self.assertIn("--cat-dau", b1[0].argv)
        for x in b1[1:]:
            self.assertNotIn("--cat-dau", x.argv, x.label)

    def test_form_doc_o(self):
        d = sv._settings_from_form({"cat_dau": "on", "cat_dau_giay": "2,5", "speed": "0.8"})
        self.assertEqual((d["cat_dau"], d["cat_dau_giay"]), (True, "2.5"))
        d = sv._settings_from_form({"speed": "0.8"})
        self.assertEqual((d["cat_dau"], d["cat_dau_giay"]), (False, "5"))
        d = sv._settings_from_form({"cat_dau": "on", "cat_dau_giay": "rác"})
        self.assertEqual(d["cat_dau_giay"], "5")

    def test_trang_chu_co_o_tick_co_chu(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn('name="cat_dau"', r.text)
        self.assertIn('name="cat_dau_giay"', r.text)
        self.assertIn("giây đầu video gốc trước khi làm video nền", r.text)
        # Mặc định (chưa lưu gì) ô KHÔNG tick, số sẵn 5.
        self.assertNotRegex(r.text, r'name="cat_dau"\s+checked')
        self.assertIn('value="5"', r.text)


if __name__ == "__main__":
    unittest.main()
