# -*- coding: utf-8 -*-
"""video_it_view.py — 🧹 Dọn video ít view (16/12/2026, user: "video nào đăng 1 tháng mà không
được 100 view video dài xóa, dựa vào tiêu đề xóa video short luôn").

Hai bước tách hẳn nhau, lõi cho trang web /donvideo:
  1. QUÉT (chỉ đọc) các video công khai đăng ≥ `ngay` ngày, hai luật user chốt 16/12/2026:
     • video DÀI dưới `nguong` (20) view → xóa CÙNG Short của nó, Short bao nhiêu view cũng vậy
       (ghép theo tiêu đề — ghep_short);
     • SHORT dưới `nguong_short` (500) view → xóa riêng Short, video dài giữ nguyên.
  2. XÓA: chỉ các dòng người dùng đã tick ở lượt quét gần nhất. Không có đường tự động nào gọi
     xóa. YouTube xóa là MẤT HẲN, nên ngay trước khi xóa mỗi video còn hỏi lại view; đã vượt
     ngưỡng / không còn công khai thì giữ lại.

Short xóa TRƯỚC, video dài xóa SAU: đứt giữa chừng (hết hạn mức, mất mạng) thì video dài vẫn còn
trong danh sách lần quét sau, không bỏ lại Short lẻ không ai tìm ra. Short xóa lỗi → giữ video dài.

Mỗi video xóa xong ghi một dòng vào video_da_xoa.jsonl (tiêu đề, mô tả, tag, view, ngày đăng) —
video thì không lấy lại được, nhưng còn đủ chữ để đăng lại từ file trên máy.

Hạn mức API 10.000 điểm/ngày: quét ~1 điểm / 50 video, mỗi lần XÓA 50 điểm. Đăng video dùng chung
hạn mức này → xóa nhiều thì hôm đó có thể không đăng được qua API.
"""
import json
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

YT_DIR = Path(__file__).resolve().parent
if str(YT_DIR) not in sys.path:
    sys.path.insert(0, str(YT_DIR))

import dang_video_youtube as yt      # noqa: E402

SETTINGS_FILE = YT_DIR / "video_it_view.json"
SO_DA_XOA = YT_DIR / "video_da_xoa.jsonl"
NGAY_MAC_DINH, NGUONG_MAC_DINH, NGUONG_SHORT_MAC_DINH = 30, 20, 500
SHORT_TOI_DA_GIAY = 180              # YouTube: Short dài tối đa 3 phút
DIEM_XOA = 50                        # điểm hạn mức API cho một lần videos.delete
LOI_LIEN_TIEP_DUNG = 3
MAX_LINES = 300
HET_HAN_MUC = ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded")


class DonVideoError(RuntimeError):
    pass


# ── Cài đặt ──────────────────────────────────────────────────────────────────
def _so(v, mac_dinh, tu, den):
    try:
        return max(tu, min(den, int(str(v).strip())))
    except (TypeError, ValueError):
        return mac_dinh


def doc_cai_dat():
    try:
        d = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    return {"ngay": _so(d.get("ngay"), NGAY_MAC_DINH, 7, 3650),
            "nguong": _so(d.get("nguong"), NGUONG_MAC_DINH, 1, 1_000_000),
            "nguong_short": _so(d.get("nguong_short"), NGUONG_SHORT_MAC_DINH, 0, 1_000_000)}


def luu_cai_dat(ngay=None, nguong=None, nguong_short=None):
    d = doc_cai_dat()
    d = {"ngay": _so(ngay, d["ngay"], 7, 3650), "nguong": _so(nguong, d["nguong"], 1, 1_000_000),
         "nguong_short": _so(nguong_short, d["nguong_short"], 0, 1_000_000)}
    SETTINGS_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


# ── Đọc kênh ─────────────────────────────────────────────────────────────────
def mo_youtube(log):
    creds = yt.get_credentials(log, interactive=False)
    if creds is None:
        raise DonVideoError("Chưa đăng nhập YouTube — bấm 🔑 Đăng nhập YouTube ở trang Đăng bài.")
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def giay(iso):
    """'PT1H2M3S' → 3723; không đọc được → 0."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    return sum(int(x or 0) * k for x, k in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0


def _gon(v):
    sn, st = v.get("snippet", {}), v.get("status", {})
    view = v.get("statistics", {}).get("viewCount")
    return {"id": v["id"], "tieu_de": sn.get("title", ""), "mo_ta": sn.get("description", ""),
            "tag": sn.get("tags", []), "che_do": st.get("privacyStatus", ""),
            "dang_luc": yt._parse_yt_time(sn.get("publishedAt")),
            "view": int(view) if view is not None else None,
            "giay": giay(v.get("contentDetails", {}).get("duration"))}


def doc_video(youtube, ids):
    out = []
    for i in range(0, len(ids), 50):
        r = youtube.videos().list(part="snippet,status,statistics,contentDetails",
                                  id=",".join(ids[i:i + 50])).execute()
        out += [_gon(v) for v in r.get("items", [])]
    return out


def doc_kenh(youtube):
    """→ (kênh, MỌI video của kênh)."""
    items = youtube.channels().list(part="snippet,contentDetails", mine=True).execute().get("items", [])
    if not items:
        raise DonVideoError("Tài khoản đang đăng nhập không có kênh YouTube nào.")
    c = items[0]
    uploads = c["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, trang = [], None
    while True:
        r = youtube.playlistItems().list(part="contentDetails", playlistId=uploads,
                                         maxResults=50, pageToken=trang).execute()
        ids += [it["contentDetails"]["videoId"] for it in r.get("items", [])]
        trang = r.get("nextPageToken")
        if not trang:
            break
    return {"id": c["id"], "title": c["snippet"]["title"]}, doc_video(youtube, list(dict.fromkeys(ids)))


# ── Lọc + ghép Short ─────────────────────────────────────────────────────────
def la_short(v):
    return bool(yt._SHORTS_RE.search(v["tieu_de"])) or 0 < v["giay"] <= SHORT_TOI_DA_GIAY


def khoa(tieu_de):
    """(tên truyện, số tập | None) — tên đã bỏ 'Full ở', '#Shorts', 'Mimi audio', 'Số N'."""
    m = yt._EP_RE.search(tieu_de or "")
    return yt.title_key(tieu_de), int(m.group(1)) if m else None


def ghep_short(dai, video):
    """Mọi Short gắn với ĐÚNG MỘT video dài → ({id video dài: [short]}, {id video dài: [short mơ hồ]}).

    Cùng tên truyện mới xét. Kênh có 6 tập khác số mà trùng tên (Số 08, 49, 55–58), nên khi cả
    hai bên đều ghi số thì số phải khớp; một bên không ghi số (tiêu đề từ 15/12/2026) thì chỉ
    ghép khi tên đó có duy nhất một video dài. Còn lại là mơ hồ: báo ra chứ không xóa."""
    theo_ten = {}
    for v in dai:
        ten, so = khoa(v["tieu_de"])
        if ten:
            theo_ten.setdefault(ten, []).append((v["id"], so))
    chac, mo_ho = {}, {}
    for s in video:
        if not la_short(s):
            continue
        ten, so = khoa(s["tieu_de"])
        ung = [(i, n) for i, n in theo_ten.get(ten, []) if n is None or so is None or n == so]
        if len(ung) > 1:
            dung_so = [(i, n) for i, n in ung if n == so]
            if len(dung_so) == 1 and so is not None:
                ung = dung_so
        if len(ung) == 1:
            chac.setdefault(ung[0][0], []).append(s)
        else:
            for i, _n in ung:
                mo_ho.setdefault(i, []).append(s)
    return chac, mo_ho


def it_view(v, ngay, nguong, now):
    """Công khai, đủ ngày, dưới ngưỡng view? Thiếu số view / ngày đăng → KHÔNG."""
    return (v["giay"] > 0 and v["che_do"] == "public"
            and v["view"] is not None and v["view"] < nguong
            and v["dang_luc"] is not None and (now - v["dang_luc"]).days >= ngay)


def loc(video, ngay, nguong, nguong_short, now=None):
    """→ các dòng đề nghị xóa: video dài (kèm Short) trước, rồi Short xóa riêng; ít view trước.
    Short đã đi kèm một video dài trong danh sách thì không lặp lại ở phần Short."""
    now = now or datetime.now().astimezone()
    dai = [v for v in video if not la_short(v)]
    chac, mo_ho = ghep_short(dai, video)

    def dong(v, loai, short, n_mo_ho):
        return dict(v, loai=loai, tuoi=(now - v["dang_luc"]).days, short=short, mo_ho=n_mo_ho, tt="", loi="")
    ds = [dong(v, "dai", chac.get(v["id"], []), len(mo_ho.get(v["id"], [])))
          for v in dai if it_view(v, ngay, nguong, now)]
    di_kem = {s["id"] for v in ds for s in v["short"]}
    ds += [dong(v, "short", [], 0) for v in video
           if la_short(v) and v["id"] not in di_kem and it_view(v, ngay, nguong_short, now)]
    return sorted(ds, key=lambda v: (v["loai"], v["view"], -v["tuoi"]))


# ── Xóa ──────────────────────────────────────────────────────────────────────
def _ghi_so(v, loai, cua=""):
    d = {"luc": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "loai": loai, "id": v["id"],
         "tieu_de": v["tieu_de"], "view": v["view"],
         "dang_luc": v["dang_luc"].isoformat() if v["dang_luc"] else None,
         "mo_ta": v["mo_ta"], "tag": v["tag"]}
    if cua:
        d["cua_video"] = cua
    with SO_DA_XOA.open("a", encoding="utf-8") as f:
        f.write(json.dumps(d, ensure_ascii=False) + "\n")


def xoa_mot(youtube, video_id):
    """Xóa một video. Video đã không còn (404) coi như xong."""
    from googleapiclient.errors import HttpError
    try:
        youtube.videos().delete(id=video_id).execute()
    except HttpError as e:
        if getattr(e.resp, "status", 0) in (404, "404"):
            return
        raise


def _ly_do(e):
    return yt._http_reason(e) if hasattr(e, "content") else ""


class QuanLy:
    """Danh sách quét + việc quét / xóa chạy ở luồng nền, mỗi lúc một việc.

    ham_youtube thay được để thử (không đụng YouTube thật)."""

    def __init__(self, ham_youtube=None):
        self._mo_youtube = ham_youtube or mo_youtube
        self._lock = threading.RLock()
        self._dung = threading.Event()
        self._thread = None
        self.kenh, self.ds, self.lines = {}, [], []
        self.dang, self.loi, self.quet_luc = "", "", ""      # dang: "" | "quet" | "xoa"
        self.dieu_kien = {}          # ngày + ngưỡng của lượt quét đang hiện
        self.tong_dai = 0            # số video dài đủ tuổi, để thấy tỉ lệ
        self.xong = self.tong = 0

    def log(self, msg, *_a, **_k):
        with self._lock:
            self.lines.append(f"{time.strftime('%H:%M:%S')} {msg}")
            del self.lines[:-MAX_LINES]

    def state(self):
        def gon(v):
            return {"id": v["id"], "tieu_de": v["tieu_de"], "view": v["view"]}
        with self._lock:
            return {"kenh": dict(self.kenh), "dang": self.dang, "loi": self.loi,
                    "quet_luc": self.quet_luc, "xong": self.xong, "tong": self.tong,
                    "tong_dai": self.tong_dai, "dieu_kien": dict(self.dieu_kien),
                    "lines": list(self.lines),
                    "ds": [dict(gon(v), loai=v["loai"], phut=v["giay"] // 60, tuoi=v["tuoi"], mo_ho=v["mo_ho"],
                                ngay=v["dang_luc"].strftime("%d/%m/%Y"), tt=v["tt"], loi=v["loi"],
                                short=[gon(s) for s in v["short"]]) for v in self.ds]}

    def _bat_dau(self, viec, ham, *args):
        with self._lock:
            if self.dang:
                raise DonVideoError("Đang quét / xóa dở — đợi xong đã.")
            self.dang, self.loi = viec, ""
            self._dung.clear()

            def chay():
                try:
                    ham(*args)
                except Exception as e:
                    with self._lock:
                        self.loi = str(e) or type(e).__name__
                    self.log(f"❌ {e}")
                finally:
                    with self._lock:
                        self.dang = ""
            self._thread = threading.Thread(target=chay, daemon=True, name="don-video")
            self._thread.start()

    # ── lệnh từ giao diện ──
    def quet(self):
        self._bat_dau("quet", self._quet)

    def dung(self):
        self._dung.set()

    def xoa(self, ids):
        """ids: các dòng đã tick ở lượt quét này. Dòng video dài kéo theo Short của nó."""
        ids = set(ids)
        with self._lock:
            chon = [v for v in self.ds if v["id"] in ids and v["tt"] != "xong"]
        if not chon:
            raise DonVideoError("Chưa tick video nào trong danh sách vừa quét.")
        if len({v["id"] for v in chon}) != len(ids):
            raise DonVideoError("Danh sách đã đổi so với lúc tick — quét lại rồi chọn lại.")
        self._bat_dau("xoa", self._xoa, chon, dict(self.dieu_kien))

    # ── việc nền ──
    def _quet(self):
        cd = doc_cai_dat()
        self.log("🔎 Đọc toàn bộ video của kênh…")
        kenh, video = doc_kenh(self._mo_youtube(self.log))
        now = datetime.now().astimezone()
        ds = loc(video, cd["ngay"], cd["nguong"], cd["nguong_short"], now)
        with self._lock:
            self.kenh, self.ds, self.dieu_kien = kenh, ds, cd
            self.quet_luc = now.strftime("%H:%M %d/%m")
            self.tong_dai = sum(1 for v in video
                                if not la_short(v) and it_view(v, cd["ngay"], float("inf"), now))
            self.xong = self.tong = 0
        so_dai = sum(v["loai"] == "dai" for v in ds)
        self.log(f"✅ {kenh['title']}, đăng từ {cd['ngay']} ngày: {so_dai}/{self.tong_dai} video dài dưới "
                 f"{cd['nguong']} view (kèm {sum(len(v['short']) for v in ds)} Short); thêm {len(ds) - so_dai} "
                 f"Short dưới {cd['nguong_short']} view xóa riêng được.")

    def _xoa(self, chon, cd):
        youtube = self._mo_youtube(self.log)
        with self._lock:
            self.xong, self.tong = 0, len(chon)
        dai = short = loi_lien_tiep = 0
        for v in chon:
            if self._dung.is_set():
                self.log("⏹ Đã dừng theo lệnh.")
                break
            try:
                nguong = cd["nguong"] if v["loai"] == "dai" else cd["nguong_short"]
                moi = doc_video(youtube, [v["id"]])
                if moi and not it_view(moi[0], cd["ngay"], nguong, datetime.now().astimezone()):
                    self._dat(v, "giu", f"Giữ lại: giờ {moi[0]['view']} view, chế độ {moi[0]['che_do']}")
                    self.log(f"↩ Giữ “{v['tieu_de']}” — không còn đúng điều kiện.")
                    continue
                self._dat(v, "dang")
                for s in list(v["short"]):
                    xoa_mot(youtube, s["id"])
                    _ghi_so(s, "short", v["id"])
                    with self._lock:
                        v["short"] = [x for x in v["short"] if x["id"] != s["id"]]
                    short += 1
                xoa_mot(youtube, v["id"])
                _ghi_so(v, v["loai"])
                if v["loai"] == "dai":
                    dai += 1
                else:
                    short += 1
                loi_lien_tiep = 0
                self._dat(v, "xong")
                self.log(f"🗑 Đã xóa “{v['tieu_de']}” ({v['view']} view).")
            except Exception as e:
                ly_do = _ly_do(e)
                self._dat(v, "loi", ly_do or str(e)[:200])
                if ly_do in HET_HAN_MUC:
                    raise DonVideoError(f"YouTube báo hết hạn mức API hôm nay ({ly_do}). Đã xóa {dai} video "
                                        f"dài + {short} Short; phần còn lại làm tiếp vào hôm sau.") from None
                self.log(f"❌ “{v['tieu_de']}”: {ly_do or e}")
                loi_lien_tiep += 1
                if loi_lien_tiep >= LOI_LIEN_TIEP_DUNG:
                    raise DonVideoError(f"Lỗi {loi_lien_tiep} video liên tiếp nên dừng ({ly_do or e}). Đã xóa "
                                        f"{dai} video dài + {short} Short.") from None
            finally:
                with self._lock:
                    self.xong += 1
        self.log(f"🏁 Xong: xóa {dai} video dài + {short} Short.")

    def _dat(self, v, tt, loi=""):
        with self._lock:
            v["tt"], v["loi"] = tt, loi


_QL = None
_QL_LOCK = threading.Lock()


def quan_ly():
    global _QL
    with _QL_LOCK:
        if _QL is None:
            _QL = QuanLy()
        return _QL
