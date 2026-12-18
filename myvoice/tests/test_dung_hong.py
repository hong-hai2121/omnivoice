"""13/12/2026: kho ngang bỏ clip dọc, canh bộ nhớ ffmpeg, xoá file cụt, lý do lỗi rõ."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import video_khung as vk  # noqa: E402


def _clip(p: Path, w: int, h: int, d: float = 3):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size={w}x{h}:rate=30:duration={d}", "-pix_fmt", "yuv420p",
                    str(p)], check=True)


class DungHongTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.ngang = cls.tmp / "ngang.mp4"
        cls.doc = cls.tmp / "doc.mp4"
        _clip(cls.ngang, 320, 180)
        _clip(cls.doc, 180, 320)
        vk.WH_CACHE_FILE = cls.tmp / "wh.json"
        vk._wh_cache = None

    def test_bo_clip_doc(self):
        log = []
        con = vk.bo_clip_doc([self.ngang, self.doc], log.append)
        self.assertEqual(con, [self.ngang])
        self.assertIn("doc.mp4", log[0])

    def test_toan_clip_doc_giu_nguyen(self):
        log = []
        self.assertEqual(vk.bo_clip_doc([self.doc], log.append), [self.doc])
        self.assertIn("toàn clip DỌC", log[0])

    def test_cache_kich_thuoc(self):
        vk.clip_kich_thuoc([self.doc])
        vk._wh_cache = None
        self.assertEqual(vk.clip_kich_thuoc([self.doc])[self.doc], (180, 320))

    def test_xoa_file_cut_theo_thoi_luong(self):
        p = self.tmp / "cut.mp4"
        _clip(p, 640, 360, 4)
        cu, vk.VIDEO_MIN_BYTES = vk.VIDEO_MIN_BYTES, 1000
        self.addCleanup(setattr, vk, "VIDEO_MIN_BYTES", cu)
        vk.xoa_video_cut(p, log=lambda *_: None, can_dai={p: 4.0})
        self.assertTrue(p.exists(), "đủ dài thì giữ")
        vk.xoa_video_cut(p, log=lambda *_: None, can_dai={p: 30.0})
        self.assertFalse(p.exists(), "ngắn hơn mức cần → xoá")

    def test_ly_do(self):
        self.assertIn("Cannot allocate", vk.ly_do_ffmpeg(
            "abc\nCannot allocate memory\n[libx264 @ 0] kb/s:123\nConversion failed!x264 @"))
        self.assertTrue(vk.ly_do_ffmpeg("bx264 @ 1] mb B\n").startswith("ffmpeg dừng"))
        t = f"{vk.PHINH_BO_NHO}: chiếm 9 GB\nConversion failed!"
        self.assertTrue(vk.ly_do_ffmpeg(t).startswith(vk.PHINH_BO_NHO))

    def test_canh_bo_nho_kill(self):
        cu = vk.FFMPEG_MEM_GB_MIN, vk.FFMPEG_MEM_TI_LE
        vk.FFMPEG_MEM_GB_MIN, vk.FFMPEG_MEM_TI_LE = 0.0, 0.0   # ngưỡng 0 → kill ngay
        try:
            cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30",
                   "-t", "600", "-f", "null", "-"]
            rc, tail = vk.run_ffmpeg_progress(cmd, 600, log=lambda *_: None)
        finally:
            vk.FFMPEG_MEM_GB_MIN, vk.FFMPEG_MEM_TI_LE = cu
        self.assertNotEqual(rc, 0)
        self.assertTrue(tail.startswith(vk.PHINH_BO_NHO))


if __name__ == "__main__":
    unittest.main()
