# -*- coding: utf-8 -*-
"""🎬 Intro kênh ghép đầu video ngang (09/12/2026): scripts/video_intro.py + build_video(intro=).
Phần chọn file / chuỗi lọc / mẫu tiếng không cần ffmpeg. Phần dựng thật (ffmpeg) tự tạo video
nguồn + giọng + intro bằng lavfi vài giây, bỏ qua nếu máy không có ffmpeg."""
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvoice" / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import video_intro as vi  # noqa: E402

FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class TimIntroTests(unittest.TestCase):
    def test_thu_muc_khong_co_tra_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(vi.tim_intro(Path(d) / "khong_co"))
            self.assertIsNone(vi.tim_intro(Path(d)))

    def test_lay_file_moi_nhat_bo_file_rong(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "cu.mp4").write_bytes(b"x")
            t = time.time()
            import os
            os.utime(d / "cu.mp4", (t - 100, t - 100))
            (d / "moi.mp4").write_bytes(b"y")
            (d / "rong.mp4").write_bytes(b"")
            os.utime(d / "rong.mp4", (t + 100, t + 100))
            (d / "khac.txt").write_bytes(b"z")
            self.assertEqual(vi.tim_intro(d).name, "moi.mp4")

    def test_kho_that_co_intro(self):
        # intro.mp4 theo git (gitignore có !/myvoice/intro/*.mp4) — thiếu là mất intro cả pipeline.
        p = vi.tim_intro()
        self.assertIsNotNone(p, "myvoice/intro/ phải có ít nhất 1 file .mp4")


class AmThanhLocTests(unittest.TestCase):
    def test_chon_muc_cao_hon(self):
        self.assertEqual(vi.chon_am_thanh({"sr": 24000, "ch": 1}, {"sr": 44100, "ch": 2}),
                         (44100, "stereo"))
        self.assertEqual(vi.chon_am_thanh({"sr": 48000, "ch": 1}, {"sr": 44100, "ch": 1}),
                         (48000, "mono"))
        self.assertEqual(vi.chon_am_thanh({}, {}), (48000, "mono"))

    def test_loc_ghep_dung_nhan_va_input(self):
        f = vi.loc_ghep(4, "[main]", "[2:a]", 1920, 1080, 12.5, 44100, "stereo", fps=30)
        self.assertIn("[4:v]scale=1920:1080", f)
        self.assertIn("[4:a]aresample=44100", f)
        self.assertIn("[main]trim=duration=12.500000", f)
        self.assertIn("[2:a]aresample=44100", f)
        self.assertIn("channel_layouts=stereo", f)
        self.assertIn(",fps=30,", f)
        self.assertTrue(f.endswith("concat=n=2:v=1:a=1[out][outa]"))

    def test_loc_ghep_khong_fps(self):
        self.assertNotIn("fps=", vi.loc_ghep(3, "[m]", "[2:a]", 1920, 1080, 5, 48000, "mono"))


@unittest.skipUnless(FFMPEG, "cần ffmpeg + ffprobe")
class DungThatTests(unittest.TestCase):
    """build_video(source_video=…, intro=…) trên file lavfi ngắn: tổng thời lượng = intro + giọng,
    video gốc (goc_out) KHÔNG có intro, tiếng ra theo mẫu cao hơn."""

    def _lavfi(self, out: Path, dur: float, w=640, h=360, fps=25, sr=24000, ch=1, mau="red"):
        subprocess.run(["ffmpeg", "-v", "error", "-y",
                        "-f", "lavfi", "-i", f"color=c={mau}:s={w}x{h}:r={fps}",
                        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate={sr}",
                        "-t", f"{dur}", "-ac", str(ch), "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)

    def test_ghep_intro_thuc(self):
        import video_khung as vk
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            nguon, intro, giong = d / "nguon.mp4", d / "intro.mp4", d / "giong.wav"
            self._lavfi(nguon, 6.0, mau="blue")
            self._lavfi(intro, 2.0, w=1280, h=720, fps=30, sr=44100, ch=2, mau="red")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                            "-i", "sine=frequency=330:sample_rate=24000", "-t", "5",
                            "-ac", "1", str(giong)], check=True)
            out, goc = d / "YOUTUBE.mp4", d / "YOUTUBE_goc.mp4"
            vk.USE_GPU = False          # test không cần NVENC; CPU chạy được ở mọi máy
            logs = []
            vk.build_video(giong, log=logs.append, output=out, goc_out=goc,
                           source_video=nguon, source_zoom=1.0, intro=intro)
            self.assertTrue(out.exists() and goc.exists())
            ts_out, ts_goc = vi.thong_so(out), vi.thong_so(goc)
            self.assertAlmostEqual(ts_out["dur"], 7.0, delta=0.25)    # 2 s intro + 5 s giọng
            self.assertAlmostEqual(ts_goc["dur"], 5.0, delta=0.25)    # video gốc không intro
            self.assertEqual((ts_out["w"], ts_out["h"]), (1920, 1080))
            self.assertEqual((ts_out["sr"], ts_out["ch"]), (44100, 2))
            self.assertTrue(any("Intro" in m for m in logs))
            import json
            meta = json.loads(goc.with_suffix(".json").read_text(encoding="utf-8"))
            self.assertEqual(meta["intro"], "intro.mp4")
            self.assertAlmostEqual(meta["intro_dur"], 2.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
