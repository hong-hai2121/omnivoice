# -*- coding: utf-8 -*-
"""🧹 Xoá rác (17/12/2026): scripts/xoa_rac_tap.py + core.xet_don_rac/tap_don_rac + route
/tap/xoa-rac. Mọi file ở thư mục tạm; Thùng rác được thay bằng một thư mục tạm."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from myvoice.web import core, server  # noqa: E402
import xoa_rac_tap  # noqa: E402

RAC = ("tiengTrung.docx", "gemini_result.docx", "input.docx", "seoYoutube.docx", "thumbnail261.png",
       "thumbnail261_doc.png", "output.wav", "output_bgm.wav", "YOUTUBE_goc.mp4", "bubbles_output.mp4", "a.srt")
DANG_XONG = {"upload": True, "short": True}


class Nen(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.goc = Path(t.name) / "kich_ban"
        self.thung = Path(t.name) / "thung_rac"
        self.goc.mkdir()
        self.thung.mkdir()

        def vao_rac(paths, on_log=None):
            for p in paths:
                shutil.move(str(p), str(self.thung / f"{p.parent.name}__{p.name}"))
            return len(paths), 0
        for p in (patch.object(xoa_rac_tap.xoa_antoan, "send_to_recycle_bin", vao_rac),
                  patch.object(core.gui, "SCRIPT_DIR", self.goc),
                  patch.object(core.gui, "load_manifest", return_value={}),
                  patch.object(core, "video_hop_le", lambda p: Path(p).is_file()),
                  patch.object(core, "seo_docx_valid", lambda p: Path(p).is_file()),
                  patch.object(core, "_facebook_posted", return_value=False),
                  patch.object(core, "facebook_auto", return_value=False),
                  patch.object(core, "load_options", return_value=dict(core.OPTS_DEFAULTS, make_video=True,
                                                                       make_video_doc=True, make_tiktok=False))):
            p.start()
            self.addCleanup(p.stop)

    def tap(self, ten="A261 - 复仇", video=("YOUTUBE.mp4", "facebook.mp4", "tiktok.mp4", "short.mp4"),
            rac=RAC, bien_nhan=None):
        f = self.goc / ten
        (f / "output_chunks").mkdir(parents=True)
        (f / "output_chunks" / "1.wav").write_bytes(b"x")
        for n in (*video, *rac):
            (f / n).write_bytes(b"x")
        if bien_nhan is not None:
            (f / "youtube_upload.json").write_text(json.dumps(bien_nhan), encoding="utf-8")
        return f

    @staticmethod
    def con(f):
        return sorted(p.name for p in f.iterdir())


class PhanLoaiTests(Nen):
    def test_giu_video_ke_ca_ten_da_doi(self):
        f = self.tap(video=("YOUTUBE.mp4", "[Full] Truyện.mp4", "Full Truyện.mp4", "ten la.mp4", "short.mp4"),
                     bien_nhan={"video_id": "v", "tiktok_file": "ten la.mp4"})
        giu, rac = xoa_rac_tap.phan_loai(f)
        self.assertEqual({p.name for p in giu},
                         {"YOUTUBE.mp4", "[Full] Truyện.mp4", "Full Truyện.mp4", "ten la.mp4", "short.mp4"})
        self.assertEqual({p.name for p in rac}, {*RAC, "output_chunks"})

    def test_khong_co_thanh_pham_thi_khong_dung(self):
        f = self.tap(video=())
        truoc = self.con(f)
        self.assertEqual(xoa_rac_tap.don(f), (0, 0))
        self.assertEqual(self.con(f), truoc)


class XetTests(Nen):
    def test_chi_don_tap_dung_xong(self):
        self.tap("A261 - a", bien_nhan={"video_id": "v", "short_video_id": "s"})      # đăng xong
        self.tap("B262 - b")                                                          # dựng xong, chưa đăng
        self.tap("C263 - c", video=())                                                # đang dịch
        self.tap("D264 - d", video=("YOUTUBE.mp4",))                                  # còn thiếu video dọc
        self.tap("E265 - e", rac=(*RAC, core.DOC_CHO_SEO))
        self.tap("F266 - f", video=("YOUTUBE.mp4",), bien_nhan={"video_id": "v"})     # đã đăng từ hồi tắt bản dọc
        lam, bo = core.tap_don_rac()
        self.assertEqual({t["tap"]: t["con_dang"] for t in lam}, {"261": False, "262": True, "266": False})
        self.assertEqual({ep for ep, _ in bo}, {"263", "264", "265"})
        giu_dang = next(t for t in lam if t["tap"] == "262")
        self.assertFalse({"seoYoutube.docx", "thumbnail261.png"} & {p.name for p in giu_dang["rac"]})

    def test_don_xong_thi_chay_tiep_khong_lam_lai(self):
        f = self.tap(bien_nhan=dict(video_id="v", short_video_id="s"))
        xoa_rac_tap.don(f)
        self.assertEqual(self.con(f), sorted(["YOUTUBE.mp4", "facebook.mp4", "tiktok.mp4", "short.mp4",
                                              "youtube_upload.json", xoa_rac_tap.TEN_FILE]))
        r = core.episode_rows()[0]
        self.assertTrue(r["steps"]["da_don"])
        self.assertEqual(r["done_count"], r["total_steps"])
        self.assertEqual([k for k in core.missing_steps(r["steps"], "full", upload=True) if k != "facebook"], [])
        self.assertEqual(core.tap_don_rac(), ([], []))                 # bấm lần nữa: không còn gì
        st = core.gui.App._folder_steps(None, f, "261")
        self.assertTrue(all(st.values()), st)

    def test_chua_dang_thi_van_dang_duoc_roi_don_not(self):
        f = self.tap()
        xoa_rac_tap.don(f, con_dang=True)
        self.assertTrue((f / "seoYoutube.docx").is_file() and (f / "thumbnail261.png").is_file())
        st = core.episode_rows()[0]["steps"]
        self.assertEqual(core.missing_steps(st, "full", upload=True), ["upload", "facebook"])
        (f / "youtube_upload.json").write_text('{"video_id": "v", "short_video_id": "s"}', encoding="utf-8")
        lam, _ = core.tap_don_rac()
        self.assertEqual({p.name for p in lam[0]["rac"]}, {"seoYoutube.docx", "thumbnail261.png", "thumbnail261_doc.png"})

    def test_khoi_phuc_ban_nhan_dien_thi_het_danh_dau(self):
        f = self.tap(bien_nhan={"video_id": "v"})
        xoa_rac_tap.don(f)
        self.assertTrue(xoa_rac_tap.da_don(f))
        (f / "tiengTrung.docx").write_bytes(b"x")
        self.assertFalse(xoa_rac_tap.da_don(f))
        self.assertFalse(core.folder_steps(f, "261")["audio"])


class RouteTests(Nen):
    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient
        self.c = TestClient(server.app, cookies={server.COOKIE: server.TOKEN})
        for o in (server.runner, server.upload_runner, server.fb_runner):
            p = patch.object(o, "busy", return_value=False)
            p.start()
            self.addCleanup(p.stop)

    def test_xem_khong_xoa_va_bam_moi_xoa(self):
        f = self.tap(bien_nhan={"video_id": "v", "short_video_id": "s"})
        g = self.tap("B262 - b", video=())
        truoc, truoc_g = self.con(f), self.con(g)
        d = self.c.get("/api/tap/xoa-rac").json()
        self.assertEqual((d["tap"], d["giu"], d["con_dang"], [b[0] for b in d["bo"]], d["ly_do"]),
                         (["261"], 4, [], ["262"], ""))
        self.assertEqual(self.con(f), truoc)
        r = self.c.post("/tap/xoa-rac", headers={"X-Ajax": "1"})
        self.assertIn("Đã xoá rác 1 tập", " ".join(r.json()["notes"]))
        self.assertNotIn("output.wav", self.con(f))
        self.assertEqual(self.con(g), truoc_g)

    def test_dang_chay_thi_tu_choi(self):
        f = self.tap(bien_nhan={"video_id": "v"})
        with patch.object(server.runner, "busy", return_value=True):
            self.assertTrue(self.c.get("/api/tap/xoa-rac").json()["ly_do"])
            self.c.post("/tap/xoa-rac")
        self.assertTrue((f / "output.wav").is_file())


if __name__ == "__main__":
    unittest.main()
