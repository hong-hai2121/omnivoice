# -*- coding: utf-8 -*-
"""🎬 Outro kênh ghép CUỐI video ngang (12/12/2026): scripts/video_outro.py +
video_intro.loc_ghep_dau_cuoi + build_video(outro=). Phần chọn file / chuỗi lọc không cần ffmpeg;
phần dựng thật (lavfi vài giây, CPU) bỏ qua nếu máy không có ffmpeg. Kiểm cả bốn tổ hợp bật/tắt:
tắt cả hai → không concat; chỉ outro; chỉ intro; cả hai."""
import json
import os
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
import video_outro as vo  # noqa: E402

FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class TimOutroTests(unittest.TestCase):
    def test_thu_muc_khong_co_tra_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(vo.tim_outro(Path(d) / "khong_co"))
            self.assertIsNone(vo.tim_outro(Path(d)))

    def test_lay_file_moi_nhat(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "cu.mp4").write_bytes(b"x")
            t = time.time()
            os.utime(d / "cu.mp4", (t - 100, t - 100))
            (d / "moi.mp4").write_bytes(b"y")
            self.assertEqual(vo.tim_outro(d).name, "moi.mp4")

    def test_kho_that_co_outro(self):
        # outro.mp4 theo git (gitignore có !/myvoice/outro/*.mp4) — mặc định BẬT nên thiếu là mất outro.
        self.assertEqual(vo.OUTRO_DIR.name, "outro")
        self.assertIsNotNone(vo.tim_outro(), "myvoice/outro/ phải có ít nhất 1 file .mp4")


class LocGhepDauCuoiTests(unittest.TestCase):
    def test_chi_outro(self):
        f = vi.loc_ghep_dau_cuoi(None, 3, "[main]", "[2:a]", 1920, 1080, 12.5, 44100, "stereo", fps=30)
        self.assertNotIn("[iv]", f)
        self.assertIn("[3:v]scale=1920:1080", f)
        self.assertIn("[3:a]aresample=44100", f)
        self.assertIn("[main]trim=duration=12.500000", f)
        self.assertTrue(f.endswith("[mv][ma][ov][oa]concat=n=2:v=1:a=1[out][outa]"))

    def test_ca_hai(self):
        f = vi.loc_ghep_dau_cuoi(4, 5, "[main]", "[2:a]", 1920, 1080, 7, 48000, "mono")
        self.assertIn("[4:v]scale=1920:1080", f)
        self.assertIn("[5:v]scale=1920:1080", f)
        self.assertTrue(f.endswith("[iv][ia][mv][ma][ov][oa]concat=n=3:v=1:a=1[out][outa]"))

    def test_chi_intro_giong_ban_cu(self):
        self.assertEqual(vi.loc_ghep_dau_cuoi(4, None, "[m]", "[2:a]", 1920, 1080, 5, 48000, "mono"),
                         vi.loc_ghep(4, "[m]", "[2:a]", 1920, 1080, 5, 48000, "mono"))

    def test_khong_co_gi_loi(self):
        with self.assertRaises(ValueError):
            vi.loc_ghep_dau_cuoi(None, None, "[m]", "[2:a]", 1920, 1080, 5, 48000, "mono")


@unittest.skipUnless(FFMPEG, "cần ffmpeg + ffprobe")
class DungThatTests(unittest.TestCase):
    """build_video(source_video=…, intro=…, outro=…) trên file lavfi ngắn."""

    def _lavfi(self, out: Path, dur: float, w=640, h=360, fps=25, sr=24000, ch=1, mau="red"):
        subprocess.run(["ffmpeg", "-v", "error", "-y",
                        "-f", "lavfi", "-i", f"color=c={mau}:s={w}x{h}:r={fps}",
                        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate={sr}",
                        "-t", f"{dur}", "-ac", str(ch), "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)

    def _dung(self, d: Path, *, intro: bool, outro: bool, ten: str):
        import video_khung as vk
        nguon, giong = d / "nguon.mp4", d / "giong.wav"
        if not nguon.exists():
            self._lavfi(nguon, 6.0, mau="blue")
            self._lavfi(d / "intro.mp4", 2.0, w=1280, h=720, fps=30, sr=44100, ch=2, mau="red")
            self._lavfi(d / "outro.mp4", 3.0, w=1280, h=720, fps=30, sr=44100, ch=2, mau="green")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                            "-i", "sine=frequency=330:sample_rate=24000", "-t", "5",
                            "-ac", "1", str(giong)], check=True)
        out, goc = d / f"{ten}.mp4", d / f"{ten}_goc.mp4"
        vk.USE_GPU = False
        logs = []
        vk.build_video(giong, log=logs.append, output=out, goc_out=goc,
                       source_video=nguon, source_zoom=1.0,
                       intro=(d / "intro.mp4") if intro else None,
                       outro=(d / "outro.mp4") if outro else None)
        self.assertTrue(out.exists() and goc.exists())
        meta = json.loads(goc.with_suffix(".json").read_text(encoding="utf-8"))
        return vi.thong_so(out), vi.thong_so(goc), meta, logs

    def test_bon_to_hop(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            # Tắt cả hai → đúng độ dài giọng, tiếng giữ mẫu giọng (map thẳng 2:a, không concat).
            ts, goc, meta, logs = self._dung(d, intro=False, outro=False, ten="ra_tat")
            self.assertAlmostEqual(ts["dur"], 5.0, delta=0.25)
            self.assertEqual(meta["intro"], "")
            self.assertEqual(meta["outro"], "")
            self.assertFalse(any("Outro" in m or "Intro" in m for m in logs))
            # Chỉ outro (mặc định mới) → 5 s giọng + 3 s outro.
            ts, goc, meta, logs = self._dung(d, intro=False, outro=True, ten="ra_outro")
            self.assertAlmostEqual(ts["dur"], 8.0, delta=0.25)
            self.assertAlmostEqual(goc["dur"], 5.0, delta=0.25)        # video gốc không outro
            self.assertEqual((ts["w"], ts["h"]), (1920, 1080))
            self.assertEqual((ts["sr"], ts["ch"]), (44100, 2))
            self.assertEqual(meta["outro"], "outro.mp4")
            self.assertAlmostEqual(meta["outro_dur"], 3.0, delta=0.1)
            self.assertEqual(meta["intro_dur"], 0)
            self.assertTrue(any("Outro" in m for m in logs))
            # Chỉ intro → 2 + 5.
            ts, goc, meta, logs = self._dung(d, intro=True, outro=False, ten="ra_intro")
            self.assertAlmostEqual(ts["dur"], 7.0, delta=0.25)
            self.assertEqual(meta["outro"], "")
            # Cả hai → 2 + 5 + 3 trong một lượt ffmpeg.
            ts, goc, meta, logs = self._dung(d, intro=True, outro=True, ten="ra_cahai")
            self.assertAlmostEqual(ts["dur"], 10.0, delta=0.25)
            self.assertAlmostEqual(goc["dur"], 5.0, delta=0.25)
            self.assertEqual((meta["intro"], meta["outro"]), ("intro.mp4", "outro.mp4"))


if __name__ == "__main__":
    unittest.main()
