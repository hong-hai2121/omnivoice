# -*- coding: utf-8 -*-
"""🧹 Dọn video ít view (16/12/2026): YOUTUBE/video_it_view.py. YouTube giả — không gọi mạng,
không xóa gì thật; sổ + cài đặt trỏ vào thư mục tạm."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

GOC = Path(__file__).resolve().parent.parent
for _p in (GOC / "YOUTUBE", GOC / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import video_it_view as dv   # noqa: E402
from googleapiclient.errors import HttpError   # noqa: E402


def vid(i, ten, view=5, ngay=40, dai="PT45M", che_do="public"):
    luc = datetime.now(timezone.utc) - timedelta(days=ngay, hours=1)
    st = {} if view is None else {"viewCount": str(view)}
    return {"id": i, "snippet": {"title": ten, "description": "mô tả", "tags": ["a"],
                                 "publishedAt": luc.strftime("%Y-%m-%dT%H:%M:%SZ")},
            "status": {"privacyStatus": che_do}, "statistics": st, "contentDetails": {"duration": dai}}


def short(i, ten, **k):
    return vid(i, f"Full ở {ten} #Shorts", dai="PT2M50S", **k)


class _Lenh:
    def __init__(self, ham):
        self.execute = ham


class _Loi(HttpError):
    def __init__(self, ma, ly_do):
        self.resp = type("R", (), {"status": ma, "reason": ly_do})()
        self.content = json.dumps({"error": {"errors": [{"reason": ly_do}]}}).encode()
        self.uri = None

    def __str__(self):
        return "lỗi giả"


class YouTubeGia:
    def __init__(self, video, trang=2):
        self.kho = {v["id"]: v for v in video}
        self.trang = trang           # số video mỗi trang, để thử đọc hết nhiều trang
        self.da_xoa, self.loi = [], {}

    def channels(self):
        return type("C", (), {"list": lambda _s, **k: _Lenh(lambda: {"items": [{
            "id": "UC1", "snippet": {"title": "Kênh thử"},
            "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]})})()

    def playlistItems(self):
        def ds(_s, pageToken=None, **k):
            tu = int(pageToken or 0)
            ids = list(self.kho)[tu:tu + self.trang]
            r = {"items": [{"contentDetails": {"videoId": i}} for i in ids]}
            if tu + self.trang < len(self.kho):
                r["nextPageToken"] = str(tu + self.trang)
            return _Lenh(lambda: r)
        return type("P", (), {"list": ds})()

    def videos(self):
        def xoa(_s, id):
            def chay():
                if id in self.loi:
                    raise self.loi[id]
                if id not in self.kho:
                    raise _Loi(404, "videoNotFound")
                del self.kho[id]
                self.da_xoa.append(id)
            return _Lenh(chay)
        return type("V", (), {
            "list": lambda _s, id, **k: _Lenh(lambda: {"items": [self.kho[i] for i in id.split(",") if i in self.kho]}),
            "delete": xoa})()


def loc(*video, ngay=30, nguong=100):
    return [v for v in dv.loc([dv._gon(v) for v in video], ngay, nguong, 0) if v["loai"] == "dai"]


class LocTests(unittest.TestCase):
    def test_chi_lay_video_dai_cong_khai_du_tuoi_duoi_nguong(self):
        ds = loc(vid("a", "Truyện A", view=99), vid("b", "Truyện B", view=100), vid("c", "Truyện C", ngay=29),
                 vid("d", "Truyện D", ngay=30, view=0), vid("e", "Truyện E", che_do="private"),
                 vid("f", "Truyện F", che_do="unlisted"), vid("g", "Truyện G", view=None),
                 vid("h", "Truyện H", dai="P0D"), short("s", "Truyện Lẻ"),
                 vid("k", "Full ở Truyện K", dai="PT2M48S"))        # Short quên #Shorts
        self.assertEqual([v["id"] for v in ds], ["d", "a"])          # ít view trước

    def test_giay(self):
        for s, n in (("PT1H2M3S", 3723), ("PT45M", 2700), ("P1DT1S", 86401), ("P0D", 0), ("", 0), (None, 0)):
            self.assertEqual(dv.giay(s), n, s)

    def test_ghep_short_theo_ten_truyen(self):
        ds = loc(vid("a", "Mimi audio Số 88 | Màn Trả Thù"), short("sa", "Mimi audio Số 88 | Màn Trả Thù", view=700),
                 vid("b", "Cô Dâu Bỏ Trốn | Mimi audio"), short("sb", "Cô Dâu Bỏ Trốn | Mimi audio"),
                 short("sx", "Mimi audio Số 90 | Truyện Khác"))
        self.assertEqual({v["id"]: [s["id"] for s in v["short"]] for v in ds}, {"a": ["sa"], "b": ["sb"]})

    def test_trung_ten_khac_so_thi_ghep_dung_so(self):
        """Kênh thật: Số 08, 49, 55–58 cùng một tên truyện; chỉ Số 56 đủ view."""
        ds = {v["id"]: v for v in loc(
            vid("d55", "Mimi audio Số 55 | Màn Tiến Cung"), vid("d56", "Mimi audio Số 56 | Màn Tiến Cung", view=148),
            vid("d57", "Mimi audio Số 57 | Màn Tiến Cung"), short("s56", "Mimi audio Số 56 | Màn Tiến Cung"),
            short("s57", "Mimi audio Số 57 | Màn Tiến Cung"))}
        self.assertEqual({k: [s["id"] for s in v["short"]] for k, v in ds.items()}, {"d55": [], "d57": ["s57"]})

    def test_mo_ho_thi_bao_chu_khong_ghep(self):
        """Hai video dài cùng tên, một cái NHIỀU view: Short không số không biết của ai → giữ."""
        ds = loc(vid("a", "Màn Tiến Cung | Mimi audio"), vid("b", "Màn Tiến Cung | Mimi audio", view=5000),
                 short("s", "Màn Tiến Cung | Mimi audio"))
        self.assertEqual([(v["id"], v["short"], v["mo_ho"]) for v in ds], [("a", [], 1)])


class QuanLyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="donvideo_"))
        for ten, f in (("SETTINGS_FILE", "cd.json"), ("SO_DA_XOA", "so.jsonl")):
            p = patch.object(dv, ten, self.tmp / f)
            p.start()
            self.addCleanup(p.stop)
        self.yt = YouTubeGia([vid("a", "Số 1 | Truyện A", view=1), short("sa", "Số 1 | Truyện A", view=700),
                              vid("b", "Số 2 | Truyện B", view=2), short("sb", "Số 2 | Truyện B"),
                              vid("c", "Số 3 | Truyện C", view=3), vid("hot", "Số 4 | Truyện D", view=9999)])
        dv.luu_cai_dat(30, 100, 0)
        self.q = dv.QuanLy(lambda log: self.yt)
        self.q.quet()
        self.cho()

    def cho(self):
        self.q._thread.join(10)
        self.assertEqual(self.q.dang, "")

    def xoa(self, *a, **k):
        self.q.xoa(*a, **k)
        self.cho()

    def tt(self):
        return {v["id"]: v["tt"] for v in self.q.state()["ds"]}

    def test_quet_khong_xoa_gi(self):
        s = self.q.state()
        self.assertEqual([v["id"] for v in s["ds"]], ["a", "b", "c"])
        self.assertEqual((s["tong_dai"], self.yt.da_xoa, s["loi"]), (4, [], ""))
        json.dumps(s)                                   # trả thẳng ra API được

    def test_chi_xoa_dong_da_tick_short_truoc_va_ghi_so(self):
        self.xoa(["a"])
        self.assertEqual(self.yt.da_xoa, ["sa", "a"])
        self.assertEqual(self.tt(), {"a": "xong", "b": "", "c": ""})
        so = [json.loads(x) for x in dv.SO_DA_XOA.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(d["id"], d["loai"], d["view"], d["mo_ta"]) for d in so],
                         [("sa", "short", 700, "mô tả"), ("a", "dai", 1, "mô tả")])
        with self.assertRaises(dv.DonVideoError):       # xóa rồi thì không chọn lại được
            self.q.xoa(["a"])

    def test_id_ngoai_danh_sach_bi_tu_choi(self):
        for ids in ([], ["hot"], ["a", "hot"], ["sa"]):
            with self.assertRaises(dv.DonVideoError):
                self.q.xoa(ids)
        self.assertEqual(self.yt.da_xoa, [])

    def test_vua_vuot_nguong_thi_giu_ca_short(self):
        self.yt.kho["a"]["statistics"]["viewCount"] = "100"
        self.xoa(["a", "b"])
        self.assertEqual(self.yt.da_xoa, ["sb", "b"])
        self.assertEqual(self.tt()["a"], "giu")

    def test_short_loi_thi_khong_xoa_video_dai(self):
        self.yt.loi["sa"] = _Loi(403, "forbidden")
        self.xoa(["a", "b"])
        self.assertEqual(self.yt.da_xoa, ["sb", "b"])
        self.assertEqual(self.tt()["a"], "loi")

    def test_het_han_muc_thi_dung_ngay(self):
        self.yt.loi["sb"] = _Loi(403, "quotaExceeded")
        self.xoa(["a", "b", "c"])
        self.assertEqual(self.yt.da_xoa, ["sa", "a"])
        self.assertIn("hạn mức", self.q.state()["loi"])

    def test_video_da_mat_san_coi_nhu_xong(self):
        del self.yt.kho["c"]
        self.xoa(["c"])
        self.assertEqual(self.tt()["c"], "xong")

    def test_cai_dat(self):
        dv.SETTINGS_FILE.unlink()
        self.assertEqual(dv.doc_cai_dat(), {"ngay": 30, "nguong": 20, "nguong_short": 500})
        self.assertEqual(dv.luu_cai_dat("60", "50", "300"), {"ngay": 60, "nguong": 50, "nguong_short": 300})
        self.assertEqual(dv.luu_cai_dat("x", None), {"ngay": 60, "nguong": 50, "nguong_short": 300})
        self.assertEqual(dv.luu_cai_dat("0", "0", "0"), {"ngay": 7, "nguong": 1, "nguong_short": 0})

    def test_hai_luat_video_dai_va_short(self):
        """Xóa dài kéo theo Short dù Short nhiều view; Short ít view xóa riêng thì video dài còn nguyên."""
        for v in (short("shot", "Số 4 | Truyện D", view=10), short("s5", "Số 5 | Truyện E", view=499),
                  short("s6", "Số 6 | Truyện F", view=500), short("s7", "Số 7 | Truyện G", ngay=5)):
            self.yt.kho[v["id"]] = v
        dv.luu_cai_dat(30, 100, 500)
        self.q.quet()
        self.cho()
        self.assertEqual([(v["loai"], v["id"]) for v in self.q.state()["ds"]],
                         [("dai", "a"), ("dai", "b"), ("dai", "c"), ("short", "shot"), ("short", "s5")])
        self.yt.kho["s5"]["statistics"]["viewCount"] = "500"     # vừa đủ view lúc sắp xóa → giữ
        self.xoa(["a", "shot", "s5"])
        self.assertEqual(self.yt.da_xoa, ["sa", "a", "shot"])
        self.assertIn("hot", self.yt.kho)
        self.assertEqual(self.tt()["s5"], "giu")

    def test_trang_web(self):
        sys.path.insert(0, str(GOC.parent))
        from fastapi.testclient import TestClient
        from myvoice.web import server
        with patch.object(dv, "_QL", self.q):
            c = TestClient(server.app)
            c.cookies.set(server.COOKIE, server.TOKEN)
            r = c.get("/donvideo")
            self.assertEqual(r.status_code, 200)
            self.assertIn('id="dv-xoa" disabled', r.text)
            self.assertEqual(len(c.get("/api/donvideo").json()["ds"]), 3)
            self.assertEqual(c.post("/api/donvideo/xoa", data={"id": ["hot"]}).status_code, 400)
            self.assertEqual(c.post("/api/donvideo/xoa", data={"id": ["a", "b"]}).status_code, 200)
            self.cho()
            self.assertEqual(self.yt.da_xoa, ["sa", "a", "sb", "b"])
            self.assertEqual(c.post("/api/donvideo/quet", data={"ngay": "30", "nguong": "3"}).status_code, 200)
            self.cho()
            self.assertEqual(self.q.state()["ds"], [])


if __name__ == "__main__":
    unittest.main()
