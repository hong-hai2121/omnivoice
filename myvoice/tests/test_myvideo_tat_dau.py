# -*- coding: utf-8 -*-
"""🔇 Tắt tiếng video gốc N phút đầu (myvideo, 08/12/2026) — user: "sau khi nhận diện giọng
nói xong thì có 1 chức năng nữa là tắt tiếng video gốc đi 3p đầu … làm trước khi giảm tốc độ
video gốc".

• video_chamlai_srt.loc_tat_dau / slow_video: bộ lọc volume=0 đặt TRƯỚC atempo (giây theo
  video GỐC); render khúc từ giây `tu` thì trừ đi; có ffmpeg thật: dựng 10 s sine, chậm 0,8
  với --tat-dau 4 → 5 s đầu bản chậm im, phần sau còn tiếng.
• steps: ô bật → lệnh ① mang --tat-dau <giây>; lối cắt gốc trước chỉ đoạn 1; ô tắt → không.
• server: đọc ô form tat_dau / tat_dau_phut; trang chủ có ô tick có chữ."""
import os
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

TMP = Path(tempfile.mkdtemp(prefix="tatdau_"))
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
    """Đỉnh âm lượng (dB) của khúc [tu, tu+dai) — volumedetect; im hẳn → -91 (hay thấp hơn)."""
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


class LocTests(unittest.TestCase):
    def test_bieu_thuc_loc(self):
        self.assertEqual(vc.loc_tat_dau(0), "")
        self.assertEqual(vc.loc_tat_dau(180), "volume=0:enable='lt(t,180.000)',")
        # Khúc bắt đầu ở giây 100 trong 180 phải tắt → còn 80; khúc sau mốc → không lọc.
        self.assertEqual(vc.loc_tat_dau(180, tu=100), "volume=0:enable='lt(t,80.000)',")
        self.assertEqual(vc.loc_tat_dau(180, tu=180), "")
        self.assertEqual(vc.loc_tat_dau(180, tu=3600), "")

    def test_render_cham_tat_4_giay_goc(self):
        """Nguồn 10 s, chậm 0,8 → 12,5 s; --tat-dau 4 (gốc) = 5 s đầu bản chậm im, sau đó có tiếng."""
        dst = TMP / "cham_x0.8.mp4"
        self.assertEqual(vc.slow_video(str(NGUON), str(dst), speed=0.8, tat_dau=4), str(dst))
        self.assertLess(_max_volume(dst, 0.2, 4.3), -60)      # quãng im
        self.assertGreater(_max_volume(dst, 6, 5), -20)       # còn tiếng
        self.assertAlmostEqual(doan.thoi_luong(dst), 12.5, delta=0.6)

    def test_render_khuc_sau_moc_giu_nguyen_tieng(self):
        """Khúc gốc 6→10 s nằm sau mốc 4 s → không tắt gì."""
        dst = TMP / "khuc_x0.8.mp4"
        self.assertEqual(vc.slow_video(str(NGUON), str(dst), speed=0.8, tu=6, dai=4, tat_dau=4), str(dst))
        self.assertGreater(_max_volume(dst, 0.2, 4), -20)

    def test_khong_tat_thi_nhu_cu(self):
        dst = TMP / "nguyen_x0.8.mp4"
        self.assertEqual(vc.slow_video(str(NGUON), str(dst), speed=0.8), str(dst))
        self.assertGreater(_max_volume(dst, 0.2, 4), -20)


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
        b = [x for x in steps if x.label.startswith("①")]
        return b

    def test_tat_dau_giay(self):
        self.assertEqual(st.tat_dau_giay(dict(tat_dau=False, tat_dau_phut="3")), 0.0)
        self.assertEqual(st.tat_dau_giay(dict(tat_dau=True, tat_dau_phut="3")), 180.0)
        self.assertEqual(st.tat_dau_giay(dict(tat_dau=True, tat_dau_phut="2,5")), 150.0)
        self.assertEqual(st.tat_dau_giay(dict(tat_dau=True, tat_dau_phut="rác")), 180.0)
        self.assertEqual(st.tat_dau_giay(dict(tat_dau=True, tat_dau_phut="0")), 0.0)

    def test_mac_dinh_tat_khong_gui_co(self):
        _, steps, err = st.build("cham", str(NGUON), self.s)
        self.assertEqual(err, "")
        b1 = self._b1(steps)[0]
        self.assertNotIn("--tat-dau", b1.argv)
        self.assertNotIn("🔇", b1.label)

    def test_bat_o_thi_lenh_1_mang_co(self):
        s = dict(self.s, tat_dau=True, tat_dau_phut="3")
        _, steps, err = st.build("tatca", str(NGUON), s)
        self.assertEqual(err, "")
        b1 = self._b1(steps)[0]
        self.assertEqual(b1.argv[b1.argv.index("--tat-dau") + 1], "180")
        self.assertIn("🔇 tắt tiếng gốc 3' đầu", b1.label)
        self.assertTrue(b1.label.startswith("①"))
        # Lệnh ①: nhận diện vẫn trọn bài (không có cờ cắt/bỏ gì khác), ② ③ ④ không dính cờ.
        for x in steps:
            if not x.label.startswith("①"):
                self.assertNotIn("--tat-dau", x.argv, x.label)

    def test_cat_goc_truoc_chi_doan_1(self):
        s = dict(self.s, tat_dau=True, tat_dau_phut="3", chia_goc=True, chiadoan=True, chia_goc_phut="60")
        base = self.out / "Phim Dai" / "video_x0.8"
        steps = st._steps_goc(["cham", "dich"], str(NGUON), base, s, 3)
        b1 = self._b1(steps)
        self.assertEqual(len(b1), 3)
        self.assertIn("--tat-dau", b1[0].argv)
        self.assertIn("· đoạn 1/3", b1[0].label)
        for x in b1[1:]:
            self.assertNotIn("--tat-dau", x.argv, x.label)

    def test_form_doc_o(self):
        d = sv._settings_from_form({"tat_dau": "on", "tat_dau_phut": "2,5", "speed": "0.8"})
        self.assertEqual((d["tat_dau"], d["tat_dau_phut"]), (True, "2.5"))
        d = sv._settings_from_form({"speed": "0.8"})
        self.assertEqual((d["tat_dau"], d["tat_dau_phut"]), (False, "3"))
        d = sv._settings_from_form({"tat_dau": "on", "tat_dau_phut": "rác"})
        self.assertEqual(d["tat_dau_phut"], "3")

    def test_trang_chu_co_o_tick_co_chu(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn('name="tat_dau"', r.text)
        self.assertIn('name="tat_dau_phut"', r.text)
        self.assertIn("🔇 Tắt tiếng video gốc", r.text)


if __name__ == "__main__":
    unittest.main()
