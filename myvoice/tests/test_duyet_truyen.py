# -*- coding: utf-8 -*-
"""🚦 Trang Duyệt truyện (16/12/2026): scripts/duyet_truyen.py + route /duyettruyen. Không hỏi AI
thật; cài đặt, đánh giá, lượt chấm thử đều ở thư mục tạm."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from myvoice.web import core, server  # noqa: E402
import duyet_truyen as d  # noqa: E402
import loc_the_loai as loc  # noqa: E402

N4, N2 = loc.NHOM[3]["ten"], loc.NHOM[1]["ten"]


def kq(diem, nhom=N4, ly_do="vì thế"):
    return {"nhom": nhom, "diem": diem, "tom_tat": f"Truyện {diem} điểm.", "ly_do": ly_do,
            "co_tom_tat_dau": True, "bi_hai": "cô vợ", "ke_xau": "", "lat_nguoc": "", "ket_cuc": ""}


class Nen(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.goc = Path(t.name)
        for o, ten in ((loc, "CAI_DAT_FILE"), (d, "DANH_GIA_FILE"), (d, "THU_FILE")):
            p = patch.object(o, ten, self.goc / (ten + ".json"))
            p.start()
            self.addCleanup(p.stop)
        self.tap = []
        for so, chu in (("261", "chữ 261"), ("262", "chữ 262"), ("263", "")):
            f = self.goc / f"A{so} - 复仇"
            f.mkdir()
            self.tap.append({"tap": so, "folder": f, "nguon": "https://x/" + so, "da_nghe": bool(chu),
                             "doan_1": lambda _f, c=chu: c})
        self.q = d.QuanLy(lambda: self.tap)

    def duyet(self, i, k):
        loai = loc.quyet_dinh(k, 6)
        loc.ghi(self.tap[i]["folder"], **dict(k, thuoc=not loai, ai_duyet=not loai, loai=loai, diem_can=6, ban=1))

    def cham(self, tra, muc=6, so=10, pc="kiểu mới"):
        with patch.object(loc, "hoi_ai", side_effect=tra) as hoi:
            self.q.cham_thu(pc, muc, so)
            self.q._thread.join(5)
        return hoi


class CaiDatTests(Nen):
    def test_mac_dinh_luu_va_ban_cu(self):
        cd = loc.doc_cai_dat()
        self.assertEqual((cd["ban"], cd["diem_toi_thieu"], cd["phong_cach"]), (1, 6, loc.PHONG_CACH_MAC_DINH))
        self.q.luu("Bản hai\r\n- dòng", "7")
        self.q.luu("Bản hai\n- dòng", 7)                         # không đổi → không thêm bản
        cd = loc.doc_cai_dat()
        self.assertEqual((cd["ban"], cd["diem_toi_thieu"], len(cd["lich_su"])), (2, 7, 1))
        self.assertEqual(cd["lich_su"][0]["phong_cach"], loc.PHONG_CACH_MAC_DINH)
        for pc, so in (("", 5), ("x", 11), ("x", ""), ("x" * 2001, 5)):
            with self.assertRaises(d.DuyetError):
                self.q.luu(pc, so)
        self.assertEqual(loc.doc_cai_dat()["ban"], 2)


class BangTests(Nen):
    def test_hien_ca_duyet_lan_bo_kem_ly_do(self):
        self.duyet(0, kq(8))
        self.duyet(1, kq(2, ly_do="không có kẻ xấu"))
        s = self.q.state()
        self.assertEqual([(h["tap"], h["lam"], h["diem"]) for h in s["ds"]], [("262", False, 2), ("261", True, 8)])
        self.assertEqual(s["ds"][0]["vi_sao_bo"], "hợp phong cách 2/10, cần 6 — không có kẻ xấu")
        self.assertEqual(s["ds"][1]["chi_tiet"], [["Ai bị hại", "cô vợ"]])

    def test_vanlam_bo_chi_danh_dau(self):
        self.duyet(1, kq(2))
        self.q.chon("262", True)
        self.assertEqual(loc.ly_do_bi_loai(self.tap[1]["folder"]), "")
        h = self.q.state()["ds"][0]
        self.assertEqual((h["lam"], h["tay"], h["ai_duyet"]), (True, True, False))
        self.q.chon("262", False)
        self.assertTrue(loc.bo_tay_tap(self.tap[1]["folder"]))
        with self.assertRaises(d.DuyetError):
            self.q.chon("999", True)

    def test_danh_gia_giu_ban_chup_khi_xoa_thu_muc(self):
        self.duyet(0, kq(8))
        self.q.danh_gia("261", "sai", "  nhạt   quá ")
        h = self.q.state()["ds"][0]
        self.assertEqual((h["y"], h["ghi_chu"]), ("sai", "nhạt quá"))
        self.tap.pop(0)
        g = json.loads(d.DANH_GIA_FILE.read_text(encoding="utf-8"))["261"]
        self.assertEqual((g["duyet"], g["diem"], g["tom_tat"]), (True, 8, "Truyện 8 điểm."))
        with self.assertRaises(d.DuyetError):
            self.q.danh_gia("263", "dung")                       # chưa chấm thì chưa đánh giá được


class ChamThuTests(Nen):
    def test_khong_doi_ket_qua_that_va_bao_dong_doi(self):
        self.duyet(0, kq(8))
        hoi = self.cham([kq(9), kq(3)])
        self.assertEqual(hoi.call_count, 2)                       # 263 chưa nghe → bỏ qua
        self.assertEqual(hoi.call_args.kwargs["phong_cach"], "kiểu mới")
        s = self.q.state()
        ds = {h["tap"]: h for h in s["ds"]}
        self.assertEqual((ds["261"]["lam"], ds["261"]["diem"], ds["261"]["thu"]["diem"], ds["261"]["thu"]["doi"]),
                         (True, 8, 3, True))
        self.assertEqual((ds["262"]["co_duyet"], ds["262"]["thu"]["duyet"], ds["262"]["thu"]["doi"]), (False, True, False))
        self.assertEqual(loc.doc(self.tap[1]["folder"]), {})      # tập cũ không bị ghi gì
        self.assertEqual((s["cai_dat"]["ban"], s["dang"], s["xong"]), (1, "", 2))

    def test_gioi_han_so_truyen_va_ai_hong(self):
        self.assertEqual(self.cham([kq(9)], so=1).call_count, 1)
        self.cham([None, None])
        self.assertIn("không trả lời", self.q.state()["loi"])

    def test_ai_ban_thi_tu_choi(self):
        self.q._ai_ban = lambda: "đang bận"
        with self.assertRaises(d.DuyetError):
            self.q.cham_thu("x", 6, 5)
        self.assertEqual(self.q.dang, "")


class GoiYTests(Nen):
    TRA = 'Đây:\n{"phong_cach": "Hợp:\\n- vả mặt", "diem_toi_thieu": 7, "giai_thich": "siết lại"}'

    def test_can_co_can_cu(self):
        with self.assertRaises(d.DuyetError):
            self.q.goi_y("")

    def test_gui_danh_gia_va_chi_de_xuat(self):
        self.duyet(0, kq(8))
        self.q.danh_gia("261", "sai", "nhạt quá")
        with patch.object(loc, "hoi", side_effect=lambda cau, doc_kq, *a: (setattr(self, "cau", cau), doc_kq(self.TRA))[1]):
            self.q.goi_y("bớt tận thế")
            self.q._thread.join(5)
        for chu in ("bớt tận thế", "SAI Ý", "nhạt quá", "Truyện 8 điểm."):
            self.assertIn(chu, self.cau)
        s = self.q.state()
        self.assertEqual((s["goi_y"]["phong_cach"], s["goi_y"]["diem_toi_thieu"]), ("Hợp:\n- vả mặt", 7))
        self.assertEqual(s["cai_dat"]["ban"], 1)                  # chưa lưu thì chưa áp dụng
        self.q.luu(s["goi_y"]["phong_cach"], 7)
        self.assertIsNone(self.q.state()["goi_y"])

    def test_doc_goi_y_hong(self):
        for x in ("", None, "không có", '{"phong_cach": "", "diem_toi_thieu": 5}', '{"phong_cach": "x"}'):
            self.assertIsNone(d.doc_goi_y(x), x)


class RouteTests(Nen):
    def test_trang_va_lenh(self):
        from fastapi.testclient import TestClient
        c = TestClient(server.app, cookies={server.COOKIE: server.TOKEN})
        self.duyet(0, kq(8))
        with patch.object(server, "_DUYET", self.q):
            html = c.get("/duyettruyen").text
            self.assertIn('id="dt-phongcach"', html)
            self.assertIn("Duyệt truyện", html)
            self.assertEqual(c.get("/api/duyettruyen").json()["ds"][0]["tap"], "261")
            r = c.post("/api/duyettruyen/chon", data={"tap": "261", "lam": "0"})
            self.assertEqual((r.status_code, r.json()["ds"][0]["lam"]), (200, False))
            r = c.post("/api/duyettruyen/luu", data={"phong_cach": "x", "diem": "99"})
            self.assertEqual(r.status_code, 400)
            self.assertIn("0 đến 10", r.json()["error"])

    def test_extension_ban_khi_hang_doi_chay(self):
        import gemini_backend
        for be, ban, chan in (("gemini_cli", True, False), ("extension", True, True), ("extension", False, False)):
            with patch.object(gemini_backend, "get_backend", return_value=be), \
                 patch.object(server.runner, "busy", return_value=ban):
                self.assertEqual(bool(server._duyet_ai_ban()), chan, (be, ban))

    def test_ds_tap_duyet_doc_doan_1(self):
        f = self.tap[0]["folder"]
        with patch.object(core.gui, "episode_dirs", return_value=[f]), \
             patch.object(core.gui, "load_manifest", return_value={"a": {"episode": "261", "source": "https://b/BV"}}), \
             patch.object(core.gui, "find_zh_docx", return_value=f / "tiengTrung.docx"), \
             patch.object(core.gui, "read_zh_docx_chunks", return_value=["một", "hai"]):
            t = core.ds_tap_duyet()[0]
            self.assertEqual((t["tap"], t["nguon"], t["da_nghe"], t["doan_1"](f)), ("261", "https://b/BV", True, "một"))


if __name__ == "__main__":
    unittest.main()
