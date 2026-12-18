# -*- coding: utf-8 -*-
"""🚦 Lọc 4 nhóm thể loại từ đoạn 1 (15/12/2026): scripts/loc_the_loai.py + chỗ nối ở
nhandien_giongnoi, run_episode, steps, core, server; và số tập mới không lấy lại số thiếu.
Không nạp model, không gọi AI, không ghi cài đặt thật."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[2]
for _p in (REPO, REPO / "myvoice" / "scripts", REPO / "myvoice" / "web" / "runners",
           REPO / "myvideo" / "moss0.9b"):
    sys.path.insert(0, str(_p))

with patch("threading.Thread.start"):
    from myvoice.web import core, server, steps  # noqa: E402
import loc_the_loai as loc  # noqa: E402
import moss_words  # noqa: E402
import nhandien_giongnoi as recog  # noqa: E402
import run_episode as re_  # noqa: E402

CHU = "我重生回到了十年前，那时候我还没有嫁给他。" * 8
CO = ('{"nhom": 2, "diem": 8, "co_tom_tat_dau": true, "tom_tat": "Cô gái bị chồng phản bội, trùng sinh trả đũa.", '
      '"bi_hai": "cô vợ", "ke_xau": "gã chồng", "lat_nguoc": "lộ bằng chứng", "ket_cuc": "chưa thấy", '
      '"ly_do": "nữ chính trùng sinh"}')
KHONG = '{"nhom": 0, "diem": 7, "ly_do": "chuyện công sở"}'
NHAT = '{"nhom": 4, "diem": 3, "tom_tat": "Hai vợ chồng hiểu lầm rồi làm hòa.", "ly_do": "không có kẻ xấu"}'


class _CaiDatTam(unittest.TestCase):
    """Cài đặt phong cách ở thư mục tạm — không đọc duyet_truyen.json thật."""
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p = patch.object(loc, "CAI_DAT_FILE", Path(t.name) / "duyet_truyen.json")
        p.start()
        self.addCleanup(p.stop)


class DeBaiTests(_CaiDatTam):
    def test_de_bai_co_du_cac_nhom_tieu_de_va_doan_1(self):
        p = loc.de_bai("【已完结】复仇 爽文", CHU)
        for i, n in enumerate(loc.NHOM, 1):
            self.assertIn(f"{i}. {n['ten']}", p)
        self.assertIn('{"nhom": <0|1|2|3|4>, "diem"', p)
        self.assertIn(loc.PHONG_CACH_MAC_DINH, p)
        self.assertIn("chỉ truyện mẹ chồng", loc.de_bai("x", CHU, "chỉ truyện mẹ chồng"))
        self.assertIn("nhóm 4 chỉ chọn khi không hợp nhóm 1–3", p)
        self.assertNotIn("Vườn Trường", p)                      # bỏ 16/12/2026
        self.assertIn("【已完结】复仇 爽文", p)
        self.assertIn(CHU, p)
        self.assertLess(len(loc.de_bai("x", "字" * 99999)), loc.NOI_DUNG_TOI_DA + 5000)

    def test_doc_tra_loi(self):
        k = loc.doc_tra_loi("Đây:\n```json\n" + CO + "\n```")
        self.assertEqual((k["nhom"], k["diem"], k["ly_do"], k["lat_nguoc"]),
                         (loc.NHOM[1]["ten"], 8, "nữ chính trùng sinh", "lộ bằng chứng"))
        self.assertEqual(loc.doc_tra_loi(KHONG)["nhom"], "")
        self.assertEqual(loc.doc_tra_loi('{"nhom": "Hào Môn", "diem": "7/10"}')["nhom"], loc.NHOM[2]["ten"])
        self.assertEqual(loc.doc_tra_loi('{"nhom": "4", "diem": 5}')["nhom"], loc.NHOM[3]["ten"])
        self.assertEqual(loc.doc_tra_loi('{"nhom": 4, "diem": 0}')["nhom"], "Truyện Tâm Lý Xã Hội – Gia Đình, Hôn Nhân")
        for hong in ("", None, "Truyện thuộc nhóm 2", '{"nhom": 5, "diem": 5}',
                     '{"nhom": null, "diem": 5}', '{"nhom": true, "diem": 5}', '{"nhom": 1}', '{"nhom": 1, "diem": 11}',
                     '{"nhom": "Trinh thám", "diem": 5}', '{"khac": 1}'):
            self.assertIsNone(loc.doc_tra_loi(hong), hong)


class BoLocTests(_CaiDatTam):
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tap = Path(t.name) / "A260 - 【已完结】复仇 爽文"
        self.tap.mkdir()

    def _kiem(self, tra_loi, state=None, chu=CHU):
        import dich_gemini as g
        driver = MagicMock(is_gpt_cli=True)
        with patch.object(g, "init_firefox", return_value=driver) as mo, \
             patch.object(g, "send_to_gemini", side_effect=tra_loi) as gui:
            b = loc.BoLoc(self.tap, "https://x/BV1", state, log=lambda *_: None)
            return b, b.kiem(chu), mo, gui

    def test_thuoc_nhom_thi_lam_tiep_va_khong_hoi_lai(self):
        state = {}
        b, ok, mo, gui = self._kiem([CO], state)
        self.assertTrue(ok)
        self.assertIn("复仇 爽文", gui.call_args.args[1])
        self.assertIs(state["driver"], mo.return_value)      # phiên AI để lại cho bước dịch
        self.assertEqual(loc.ly_do_bi_loai(self.tap), "")
        self.assertIsNone(loc.tao(self.tap))                 # chạy lại: khỏi hỏi

    def test_ngoai_nhom_thi_dung_ghi_so_va_giu_lai_duoc(self):
        b, ok, *_ = self._kiem([KHONG])
        self.assertFalse(ok)
        self.assertEqual(b.ket_qua, loc.NGOAI)
        self.assertEqual(loc.ly_do_bi_loai(self.tap), f"ngoài {len(loc.NHOM)} nhóm truyện, hợp phong cách 7/10, cần 8 — chuyện công sở")
        self.assertEqual(b.ly_do, loc.ly_do_bi_loai(self.tap))
        loc.giu_lai(self.tap)
        self.assertEqual(loc.ly_do_bi_loai(self.tap), "")
        self.assertIsNone(loc.tao(self.tap))

    def test_thieu_diem_phong_cach_thi_bo_va_noi_ro(self):
        b, ok, *_ = self._kiem([NHAT])
        self.assertFalse(ok)
        self.assertEqual(b.ly_do, "hợp phong cách 3/10, cần 6 — không có kẻ xấu")
        d = loc.doc(self.tap)
        self.assertEqual((d["loai"], d["ai_duyet"], d["tom_tat"]), ("diem", False, "Hai vợ chồng hiểu lầm rồi làm hòa."))
        self.assertEqual(d["doan_1"], CHU)                    # để chấm thử lại mà khỏi nghe lại
        loc.CAI_DAT_FILE.write_text(json.dumps({"diem_toi_thieu": 3}), encoding="utf-8")
        self.assertTrue(self._kiem([NHAT])[1])

    def test_ngoai_nhom_tu_8_diem_thi_lam_nhung_khong_xep_danh_sach(self):
        import danh_sach_phat as ds
        b, ok, *_ = self._kiem(['{"nhom": 0, "diem": 8, "tom_tat": "Tận thế vả mặt.", "ly_do": "lật kèo mạnh"}'])
        self.assertTrue(ok)
        d = loc.doc(self.tap)
        self.assertEqual((d["thuoc"], d["nhom"], d["diem_can"]), (True, "", 8))
        self.assertTrue(ds.ngoai_nhom_da_duyet(self.tap))
        self._kiem([CO])
        self.assertFalse(ds.ngoai_nhom_da_duyet(self.tap))
        self.assertFalse(ds.ngoai_nhom_da_duyet(self.tap / "khong_co"))
        # Mức tối thiểu đặt cao hơn 8 thì truyện ngoài nhóm cũng phải theo mức đó.
        self.assertEqual([loc.quyet_dinh({"nhom": "", "diem": x}, m) for x, m in ((7, 6), (8, 6), (8, 9), (9, 9))],
                         ["nhom", "", "nhom", ""])

    def test_nguoi_dung_bo_hon_y_ai(self):
        self._kiem([CO])
        self.assertFalse(loc.bo_tay_tap(self.tap))
        loc.bo_tay(self.tap)
        self.assertTrue(loc.bo_tay_tap(self.tap))
        self.assertEqual(loc.ly_do_bi_loai(self.tap), "bạn chọn bỏ")
        self.assertIs(loc.doc(self.tap)["ai_duyet"], True)
        loc.giu_lai(self.tap)
        self.assertFalse(loc.bo_tay_tap(self.tap))

    def test_ai_hong_thi_dung_nhung_khong_ghi_la_ngoai_nhom(self):
        b, ok, _, gui = self._kiem([RuntimeError("mạng"), "không phải json"])
        self.assertFalse(ok)
        self.assertEqual(gui.call_count, 2)
        self.assertEqual(b.ket_qua, loc.LOI)
        self.assertEqual(loc.doc(self.tap), {})              # lần sau hỏi lại

    def test_doan_1_gan_nhu_trong_thi_khong_hoi(self):
        _, ok, _, gui = self._kiem([KHONG], chu="嗯。")
        self.assertTrue(ok)
        gui.assert_not_called()


class NhanDienDoanDauTests(unittest.TestCase):
    def _chay(self, kiem):
        goi = []

        def gia(audio, so_khuc=None, chi_khuc=0, **kw):
            goi.append((chi_khuc, so_khuc))
            return "đoạn 1" if chi_khuc else "đoạn 1 đoạn 2"
        with tempfile.TemporaryDirectory() as d:
            mp3 = Path(d) / "a.mp3"
            mp3.write_bytes(b"0")
            with patch.object(recog, "transcribe_moss", gia):
                try:
                    return recog.transcribe_chinese(str(mp3), speed=1.0, kiem_doan_dau=kiem), goi
                except recog.DungSauDoanDau:
                    return "DUNG", goi

    def test_moss_hai_chang_chung_so_khuc(self):
        nhan = []
        kq, goi = self._chay(lambda t: nhan.append(t) or True)
        self.assertEqual((kq, nhan), ("đoạn 1 đoạn 2", ["đoạn 1"]))
        self.assertEqual([g[0] for g in goi], [1, 0])
        self.assertTrue(goi[0][1])
        self.assertEqual(goi[0][1], goi[1][1])

    def test_moss_ngoai_nhom_khong_nghe_phan_con_lai(self):
        kq, goi = self._chay(lambda t: False)
        self.assertEqual((kq, [g[0] for g in goi]), ("DUNG", [1]))

    def test_so_khuc_trong_thu_muc_tap(self):
        """17/12/2026: tắt web giữa chừng → lượt sau nghe tiếp; cả hai chặng cùng ghi vào sổ của tập."""
        goi = []
        with tempfile.TemporaryDirectory() as d:
            mp3, so = Path(d) / "a.mp3", Path(d) / recog.TEN_SO_DO
            mp3.write_bytes(b"0")
            with patch.object(recog, "transcribe_moss", lambda a, so_khuc=None, chi_khuc=0, **k: goi.append(so_khuc) or "x"):
                recog.transcribe_chinese(str(mp3), speed=1.0, kiem_doan_dau=lambda t: True, so_khuc=so)
                recog.transcribe_chinese(str(mp3), speed=1.0, so_khuc=so)
        self.assertEqual(goi, [str(so)] * 3)

    def test_nghe_tiep_bao_dung_phan_tram(self):
        p = MagicMock(stdout=iter(["♻ Sổ khúc MOSS: 4/7 khúc đã nhận diện lần trước — nghe tiếp từ khúc 5",
                                   "🎙 MOSS khúc 5/7 (18.2–23.3 phút): 63 đoạn · 120 s"]), returncode=1)
        pt = []
        with patch.object(recog.subprocess, "Popen", return_value=p):
            recog.transcribe_moss("a.wav", on_progress=pt.append)
        self.assertEqual([round(x, 2) for x in pt], [0.57, 0.71])

    def test_whisper_hoi_mot_lan_sau_doan_dau(self):
        class Seg:
            def __init__(self, i):
                self.start, self.end, self.text, self.compression_ratio = i * 100, (i + 1) * 100, f"câu{i}。", 1.0
        doc, hoi = [], []

        def segs():
            for i in range(10):
                doc.append(i)
                yield Seg(i)
        model = MagicMock()
        for tra, dem in ((True, 10), (False, 3)):
            doc.clear(), hoi.clear()
            model.transcribe.return_value = (segs(), MagicMock(duration=1000))
            with tempfile.TemporaryDirectory() as d, \
                 patch.object(recog, "get_model", return_value=(model, None, "cpu")), \
                 patch.object(recog, "get_audio_duration", return_value=1000):
                mp3 = Path(d) / "a.mp3"
                mp3.write_bytes(b"0")
                try:
                    recog.transcribe_chinese(str(mp3), "small", speed=1.0, use_batched=False,
                                             kiem_doan_dau=lambda t: hoi.append(t) or tra)
                except recog.DungSauDoanDau:
                    self.assertFalse(tra)
            self.assertEqual(hoi, ["câu0。câu1。câu2。"])
            self.assertEqual(len(doc), dem)

    def test_moss_words_chi_khuc_giu_so_khuc(self):
        with tempfile.TemporaryDirectory() as d:
            so, out = os.path.join(d, "so.json"), os.path.join(d, "w.json")
            Path(so).write_text("{}", encoding="utf-8")
            with patch.object(moss_words, "nhan_dien", return_value=("", [])) as nd:
                self.assertEqual(moss_words.main(["a.wav", out, "--lang", "zh", "--so-khuc", so,
                                                  "--chi-khuc", "1"]), 0)      # toàn nhạc: không lỗi
                self.assertEqual(nd.call_args.args, ("a.wav", "zh", so, 1))
                self.assertTrue(os.path.isfile(so))
                self.assertEqual(moss_words.main(["a.wav", out, "--so-khuc", so]), 1)
            self.assertFalse(os.path.isfile(so))


class StepRecognizeTests(_CaiDatTam):
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tap = Path(t.name) / "A260 - 复仇"
        self.tap.mkdir()

    def _chay(self, tra_loi=None, loc_bat=True, force=False):
        def gia(media, kiem_doan_dau=None, **kw):
            if kiem_doan_dau and not kiem_doan_dau(CHU):
                raise recog.DungSauDoanDau
            return CHU
        with patch.object(re_, "_fetch_media", return_value=("x.mp4", "", 0)) as tai, \
             patch.object(recog, "transcribe_chinese", side_effect=gia), \
             patch.object(recog, "free_model"), \
             patch.object(loc, "hoi_ai", return_value=tra_loi) as hoi:
            ma = re_.step_recognize(None, self.tap, "260", "https://x/BV1", "moss", 0.7, force,
                                    loc=loc_bat, state={})
        return ma, tai.call_count, hoi.call_count

    def test_thuoc_nhom(self):
        self.assertEqual(self._chay({"nhom": "x", "diem": 9, "tom_tat": "", "ly_do": ""}), (0, 1, 1))
        self.assertTrue((self.tap / re_.gui.ZH_DOCX_NAME).is_file())

    def test_ngoai_nhom_roi_chay_lai_khong_tai_khong_hoi(self):
        kq = {"nhom": "", "diem": 7, "tom_tat": "", "ly_do": "công sở"}
        self.assertEqual(self._chay(kq), (re_.NGOAI_NHOM, 1, 1))
        self.assertFalse((self.tap / re_.gui.ZH_DOCX_NAME).exists())
        self.assertEqual(self._chay(kq), (re_.NGOAI_NHOM, 0, 0))
        loc.giu_lai(self.tap)
        self.assertEqual(self._chay(kq), (0, 1, 0))

    def test_ai_hong_tra_stop(self):
        self.assertEqual(self._chay(None), (re_.STOP, 1, 1))
        self.assertEqual(loc.doc(self.tap), {})

    def test_tat_loc_thi_nhan_dien_thang(self):
        loc.ghi(self.tap, thuoc=False, nhom="", ly_do="x")
        self.assertEqual(self._chay(None, loc_bat=False), (0, 1, 0))

    def test_ban_chon_bo_thi_bo_ca_khi_tat_loc(self):
        loc.ghi(self.tap, thuoc=True, nhom="x", ly_do="")
        loc.bo_tay(self.tap)
        self.assertEqual(self._chay(None, loc_bat=False), (re_.NGOAI_NHOM, 0, 0))


class NoiWebTests(unittest.TestCase):
    def test_ma_thoat_va_co_argv(self):
        self.assertEqual(steps.NGOAI_NHOM_CODE, re_.NGOAI_NHOM)
        self.assertIn(steps.NGOAI_NHOM_CODE, steps.SOFT_CODES)
        self.assertNotIn(steps.NGOAI_NHOM_CODE, steps.PAUSE_CODES)
        for pipe, v in (({}, "1"), ({"loc_the_loai": False}, "0")):
            with patch.object(core, "load_pipeline", return_value=pipe):
                a = steps._base_argv("recognize", "x", "", False)
            self.assertEqual(a[a.index("--loc-the-loai") + 1], v)

    def test_o_tick_bo_tick_va_form_khong_co_o(self):
        p = {}
        server._nho_bili_quality(p, {"co_loc_the_loai": "1"})
        self.assertIs(p["loc_the_loai"], False)
        server._nho_bili_quality(p, {"co_loc_the_loai": "1", "loc_the_loai": "1"})
        self.assertIs(p["loc_the_loai"], True)
        p = {"loc_the_loai": False}
        server._nho_bili_quality(p, {"model": "moss"})
        self.assertIs(p["loc_the_loai"], False)

    def test_bang_tap_hien_nhan(self):
        r = {"episode": "260", "name": "A260", "title": "复仇", "source": "x", "cho": False, "ngoai_nhom": "công sở",
             "steps": {"recognize": False}, "trong": [], "do": [], "co_dich": False, "done_count": 0,
             "total_steps": 6, "nguon_video": "", "ct_rieng": False}
        html = server.templates.env.get_template("_recog_table.html").render(
            rows=[r], step_labels=[("recognize", "Nhận diện")], bform="")
        self.assertIn("nut-vanlam", html)
        self.assertIn("công sở", html)
        self.assertIn("0 tập còn việc", html)

    def test_bang_tap_hien_dang_chay_cho_va_da_duyet(self):
        """17/12/2026: tập bấm Vẫn làm mà bảng chỉ toàn dấu — thì không biết đã chạy hay chưa."""
        def r(ep, **kw):
            return dict({"episode": ep, "name": ep, "title": ep, "source": "x", "cho": False, "ngoai_nhom": "",
                         "giu_tay": True, "steps": {"recognize": True, "translate": False}, "trong": [], "do": [],
                         "co_dich": False, "done_count": 1, "total_steps": 6, "nguon_video": "", "ct_rieng": False}, **kw)
        with patch("threading.Thread.start"):                   # không cho worker lấy việc giả
            hd = type(server.runner)()
        hd._current = type("J", (), {"episodes": ("263",), "title": "⏩ Tập 263"})()
        hd._pending = [type("J", (), {"episodes": ("265",), "title": "⏩ Tập 265"})()]
        hd._step_tail.extend(["▶ Bước: recognize", "⏳ Nhận diện 71%"])
        self.assertEqual((hd.viec_tap()["dang"], hd.viec_tap()["cho"], hd.viec_tap()["tien_do"]), ({"263"}, {"265"}, "71%"))
        ve = lambda rows: server.templates.env.get_template("_recog_table.html").render(
            rows=rows, step_labels=[("recognize", "Nhận diện"), ("translate", "Dịch")], bform="")
        with patch.object(server, "runner", hd):
            html = ve([r("263", steps={"recognize": False, "translate": False})])
            self.assertIn("▶ 71%", html)
            self.assertNotIn("✋ duyệt", html)
            self.assertIn("⏳ chờ</span>", ve([r("265")]))
            self.assertIn("✋ duyệt", ve([r("267")]))
            self.assertNotIn("✋ duyệt", ve([r("268", giu_tay=False)]))
            self.assertNotIn("✋ duyệt", ve([r("259", done_count=6)]))
            hd._step_tail.append("▶ Bước: translate")                # sang bước khác: % cũ hết nghĩa
            self.assertIn("▶ đang làm", ve([r("263")]))


class SoTapMoiTests(unittest.TestCase):
    def test_khong_lay_lai_so_con_thieu(self):
        """Đã dùng 5 và 9 (thiếu 6–8) → nguồn mới nhận 10, 11, không phải 6, 7."""
        m = {"cu": {"source": "cu", "episode": "09"}}
        with patch.object(core.gui, "load_manifest", return_value=m), \
             patch.object(core.gui, "save_manifest"), \
             patch.object(core.gui, "episode_dirs", return_value=[Path("E05 - a"), Path("I09 - cu")]), \
             patch.object(core.gui, "load_episode_number", return_value=9), \
             patch.object(core.gui, "next_episode_number", side_effect=lambda n, *a, **k: n + 1):
            kq = core.register_sources(["moi1.mp3", "cu", "moi2.mp3"])
        self.assertEqual([(s, int(ep), moi) for s, ep, moi in kq],
                         [("moi1.mp3", 10, True), ("cu", 9, False), ("moi2.mp3", 11, True)])
        self.assertFalse(hasattr(core, "missing_episodes"))


if __name__ == "__main__":
    unittest.main()
