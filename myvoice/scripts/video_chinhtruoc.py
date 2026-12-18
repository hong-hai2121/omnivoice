# -*- coding: utf-8 -*-
"""video_chinhtruoc.py — 🎛 Chỉnh trước VIDEO NGUỒN theo TỪNG TẬP (08/12/2026).

User: "sau khi tải (⏬) có thể ấn xem trước mỗi video và chèn icon che đi vào video gốc,
các icon giống bên myvideo; và có thể chỉnh phóng to và lật".

Bản ghi theo SỐ TẬP ở myvoice/chinh_truoc.json:
    {"95": {"zoom": 120, "lat": true, "cat_dau": 5,
            "hinhdan": {"mau": "live_ngang.png", "x": 1400, "y": 40, "w": 480} | {"tat": true},
            "src": "BV1xxx.mp4", "updated": "2026-12-08 10:00"}}
Khoá "_mac_dinh" (09/12/2026, nút 📌 ở khung) = cài đặt MẶC ĐỊNH user đã bấm lưu: tập nào
không có bản riêng thì mở khung / dựng video theo đây (hình dán nhớ cỡ video lúc lưu kw×kh để
dời theo tỷ lệ sang video cỡ khác). Thứ tự áp: RIÊNG TẬP > 📌 MẶC ĐỊNH > ô CHUNG (ô 🔎 Phóng to
video nguồn / ↔ Lật ngang ở khối Giọng nói & video, taogiong_options.json). User: "lưu cài đặt
hiện tại, video sau mở lên là áp dụng, có chỉnh gì chỉnh sau rồi lưu riêng cho video đó". Chỉ có tác dụng khi dựng với 🎞 "Lấy video tải xuống làm
video nguồn" (video_khung.build_video source_video) — kho clip videongang/ không đụng.

Hình dán: PNG nền trong suốt ở myvoice/hinhdan/. Bộ mẫu do myvideo/hinhdan_thietke.py vẽ
(CÙNG mẫu bên myvideo — user yêu cầu; chỉ khác tên kênh in lên, mặc định "Mimi Audio"); user
bỏ thêm PNG vào thư mục là dùng được. Toạ độ x, y, w = PIXEL VIDEO GỐC (sau lật ngang nếu
có); dán TRƯỚC khi phóng nên phóng theo hình, bản dọc dựng từ YOUTUBE_goc.mp4 cũng có.

12/12/2026 — BA bộ 📌 mặc định theo HÌNH DÁNG video nguồn (loai_khung): dọc chuẩn (w/h ≤ 0,8) lưu ở
"_mac_dinh_doc", vuông ở "_mac_dinh_vuong" (chưa lưu → theo bộ ngang), ngang (cả 4:3) ở "_mac_dinh"
như cũ. Bộ dọc chưa lưu → phóng 115 % (user 12/12/2026), không lật, không dán (KHÔNG theo ô chung / bộ ngang, vì số
đó chỉnh cho khung ngang).

12/12/2026 — ✂ CHE CHỮ TRUNG theo tập (khoá "che": true/false): user "mang chức năng này vào phần
chỉnh trước, ấn check / bỏ xem được ở preview". Thứ tự như zoom/lật: riêng tập > 📌 mặc định > ô ✂
chung (che_chu_trung ở khối 4 Video ngang). amain_taogiong_gui.run_tts → che_cho_tap() đổi cờ che
cho CẢ tập (ngang, dọc, TikTok, Short) khi 🎞 bật và tập có video nguồn.

Dùng:  web/server.py (khung 🎛 ở bảng tập) ghi; amain_taogiong_gui.run_tts → ap_dung_cho_tap()
đọc lúc dựng video ngang (cả GUI lẫn runner web vì cùng hàm).
"""
from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
BASE_DIR = SCRIPTS_DIR.parent                       # myvoice/
ROOT = BASE_DIR.parent                              # repo
FILE = BASE_DIR / "chinh_truoc.json"
HINHDAN_DIR = BASE_DIR / "hinhdan"
MYVIDEO_DIR = ROOT / "myvideo"
TEN_MAC_DINH = "Mimi Audio"
DOC_TI_LE = 0.8              # w/h ≤ → video DỌC chuẩn (khớp video_khung.BIA_DOC_TI_LE)
VUONG_TI_LE = 1.2            # DOC_TI_LE < w/h < → VUÔNG; từ đây trở lên là NGANG (4:3, 16:9)
TEN_LOAI = {"doc": "DỌC chuẩn", "vuong": "VUÔNG", "ngang": "NGANG"}
DOC_ZOOM, DOC_LAT = 115, False   # bộ dọc khi chưa 📌 lưu (ô video nở theo, xem video_khung.o_bia_doc)
MAC_DINH = "_mac_dinh"       # khoá cài đặt mặc định trong chinh_truoc.json (không phải số tập)
ZOOM_MIN, ZOOM_MAX = 100, 200
# ✂ Bỏ N giây ĐẦU video nguồn trước khi làm video nền (11/12/2026 — user: "cắt số giây đầu video
# trước khi làm video nền, cùng cấp với tắt âm thanh video gốc; đoạn đầu vẫn cần nhận diện giọng
# nói trước khi cắt; mặc định 5s, có thể thay đổi sau"). Nhận diện/dịch nghe trọn video (chạy
# trước), chỉ video_khung.build_video(source_cat_dau) bỏ quãng đầu lúc dựng (ffmpeg -ss trước -i,
# -stream_loop lặp lại cũng từ mốc đó). Thứ tự áp như zoom/lật: riêng tập > 📌 mặc định > CAT_DAU_MAC_DINH.
CAT_DAU_MAC_DINH = 5.0
CAT_DAU_MAX = 600.0
_KHOA = threading.Lock()


def chuan_ep(ep) -> str:
    """"5" / 5 / " 05 " → "05"; không phải số → ""."""
    s = str(ep or "").strip()
    return s.zfill(2) if s.isdecimal() else ""


def _doc() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ghi(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, FILE)


def doc_zoom(v, mac_dinh=None):
    """% phóng to hợp lệ (kẹp 100–200) hoặc mac_dinh."""
    try:
        z = int(round(float(v)))
    except (TypeError, ValueError):
        return mac_dinh
    return max(ZOOM_MIN, min(ZOOM_MAX, z))


def doc_cat_dau(v, mac_dinh=None):
    """✂ số giây bỏ đầu hợp lệ (0…CAT_DAU_MAX, cho lẻ "2,5") hoặc mac_dinh (rỗng / rác / None)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return mac_dinh
    try:
        g = float(str(v).strip().replace(",", "."))
    except (TypeError, ValueError):
        return mac_dinh
    return round(max(0.0, min(CAT_DAU_MAX, g)), 3)


def doc_hinhdan(d) -> dict | None:
    """dict bất kỳ → {"mau","x","y","w"} hợp lệ, hoặc None (giống myvideo/web/chinhtruoc.py)."""
    if not isinstance(d, dict):
        return None
    mau = str(d.get("mau") or "").strip()
    if not mau or mau != Path(mau).name or not mau.lower().endswith(".png"):
        return None
    try:
        x, y, w = int(float(d.get("x", 0))), int(float(d.get("y", 0))), int(float(d.get("w", 0)))
    except (TypeError, ValueError):
        return None
    if w < 8:
        return None
    return {"mau": mau, "x": max(0, x), "y": max(0, y), "w": w}


def doc(ep) -> dict:
    """Bản ghi riêng của tập (dict rỗng = chưa chỉnh gì)."""
    k = chuan_ep(ep)
    v = _doc().get(k) if k else None
    return dict(v) if isinstance(v, dict) else {}


def tat_ca() -> dict:
    """{số tập: bản ghi} — cho bảng tập đánh dấu tập nào đã chỉnh riêng (bỏ khoá _mac_dinh)."""
    return {k: v for k, v in _doc().items() if isinstance(v, dict) and v and not k.startswith("_")}


def loai_khung(kich_thuoc=None) -> str:
    """(w, h) video nguồn → "doc" | "vuong" | "ngang"; không biết cỡ → "ngang" (như trước)."""
    try:
        w, h = float(kich_thuoc[0]), float(kich_thuoc[1])
        r = w / h
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        return "ngang"
    if r <= 0:
        return "ngang"
    return "doc" if r <= DOC_TI_LE else "vuong" if r < VUONG_TI_LE else "ngang"


def khoa_mac_dinh(loai: str = "ngang") -> str:
    """Khoá trong chinh_truoc.json của bộ 📌 mặc định theo loại khung."""
    return MAC_DINH if loai not in ("doc", "vuong") else f"{MAC_DINH}_{loai}"


def chung_theo_loai(loai: str, zoom_chung, lat_chung) -> tuple:
    """(zoom, lật) khi chưa 📌 lưu: video dọc DOC_ZOOM %, không lật; còn lại theo ô chung."""
    return (DOC_ZOOM, DOC_LAT) if loai == "doc" else (zoom_chung, bool(lat_chung))


def doc_mac_dinh(loai: str = "ngang") -> dict:
    """📌 Cài đặt mặc định đã lưu của loại khung ({} = chưa lưu → chung_theo_loai). Vuông chưa
    lưu riêng → theo bộ ngang."""
    d = _doc()
    v = d.get(khoa_mac_dinh(loai))
    if not isinstance(v, dict) and loai == "vuong":
        v = d.get(MAC_DINH)
    return dict(v) if isinstance(v, dict) else {}


def bo_mac_dinh() -> dict:
    """{loại: bộ 📌 đã lưu RIÊNG cho loại đó hoặc {}} — khung 🎛 liệt kê."""
    d = _doc()
    return {k: (dict(v) if isinstance(v := d.get(khoa_mac_dinh(k)), dict) else {}) for k in TEN_LOAI}


def luu_mac_dinh(zoom=None, lat=None, hinhdan=None, hinhdan_tat: bool = False, kich_thuoc=None,
                 cat_dau=None, che=None) -> dict:
    """📌 Lưu cài đặt ĐANG HIỆN làm MẶC ĐỊNH cho mọi tập chưa có bản riêng. kich_thuoc=(w, h)
    của video đang mở → chọn bộ dọc / vuông / ngang (loai_khung) và ghi kèm hình dán (kw, kh) để video cỡ khác dời theo tỷ lệ.
    cat_dau = ✂ giây bỏ đầu (None/rỗng = không ghi → theo CAT_DAU_MAC_DINH).
    che = ✂ che chữ Trung (None = không ghi → theo ô ✂ chung)."""
    moi: dict = {}
    z = doc_zoom(zoom)
    if z is not None:
        moi["zoom"] = z
    if lat is not None:
        moi["lat"] = bool(lat)
    if che is not None:
        moi["che"] = bool(che)
    c = doc_cat_dau(cat_dau)
    if c is not None:
        moi["cat_dau"] = c
    hd = doc_hinhdan(hinhdan)
    if hd:
        try:
            kw, kh = int(kich_thuoc[0]), int(kich_thuoc[1])
        except (TypeError, ValueError, IndexError):
            kw = kh = 0
        if kw > 0 and kh > 0:
            hd["kw"], hd["kh"] = kw, kh
        moi["hinhdan"] = hd
    elif hinhdan_tat:
        moi["hinhdan"] = {"tat": True}
    moi["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _KHOA:
        d = _doc()
        d[khoa_mac_dinh(loai_khung(kich_thuoc))] = moi
        _ghi(d)
    return moi


def hinhdan_theo_co(hd_raw, w=None, h=None) -> dict | None:
    """Hình dán hợp lệ, dời theo tỷ lệ nếu bản ghi nhớ cỡ video khác (kw, kh) và biết cỡ
    video đích (w, h); thiếu số nào thì giữ nguyên toạ độ."""
    hd = doc_hinhdan(hd_raw)
    if not hd:
        return None
    try:
        kw, kh, w, h = int(hd_raw.get("kw") or 0), int(hd_raw.get("kh") or 0), int(w or 0), int(h or 0)
    except (TypeError, ValueError):
        return hd
    if kw > 0 and kh > 0 and w > 0 and h > 0 and (kw, kh) != (w, h):
        tx, ty = w / kw, h / kh
        hd = {"mau": hd["mau"], "x": int(round(hd["x"] * tx)), "y": int(round(hd["y"] * ty)),
              "w": max(8, int(round(hd["w"] * tx)))}
    return hd


def hieu_luc(ep, zoom_chung, lat_chung, kich_thuoc=None, che_chung=False) -> dict:
    """Cài đặt SẼ ÁP cho tập `ep`: riêng tập > 📌 mặc định > ô chung.
    → {"zoom": %, "lat": bool, "che": bool, "cat_dau": giây, "hinhdan": dict|None,
       "tu": {khoá: "riêng"|"mặc định"|"chung"}}. ✂ cat_dau không có ô chung: "chung" = CAT_DAU_MAC_DINH.
    che_chung = ô ✂ Che chữ Trung chung (che_chu_trung) — áp cho mọi loại khung, kể cả dọc."""
    loai = loai_khung(kich_thuoc)
    r, md = doc(ep), doc_mac_dinh(loai)
    zoom_chung, lat_chung = chung_theo_loai(loai, zoom_chung, lat_chung)
    w, h = (kich_thuoc or (None, None))[:2]
    out: dict = {}
    tu: dict = {}
    for k, chung in (("zoom", doc_zoom(zoom_chung, 100)), ("lat", bool(lat_chung)),
                     ("che", bool(che_chung)), ("cat_dau", CAT_DAU_MAC_DINH)):
        if k in r:
            val, tu[k] = r[k], "riêng"
        elif k in md:
            val, tu[k] = md[k], "mặc định"
        else:
            val, tu[k] = chung, "chung"
        if k == "zoom":
            out[k] = doc_zoom(val, 100)
        elif k == "cat_dau":
            out[k] = doc_cat_dau(val, CAT_DAU_MAC_DINH)
        else:
            out[k] = bool(val)
    if isinstance(r.get("hinhdan"), dict):
        out["hinhdan"], tu["hinhdan"] = doc_hinhdan(r["hinhdan"]), "riêng"
    elif isinstance(md.get("hinhdan"), dict):
        out["hinhdan"], tu["hinhdan"] = hinhdan_theo_co(md["hinhdan"], w, h), "mặc định"
    else:
        out["hinhdan"], tu["hinhdan"] = None, "chung"
    out["tu"] = tu
    out["loai"] = loai
    return out


def luu(ep, zoom=None, lat=None, hinhdan=None, hinhdan_tat: bool = False, src: str = "",
        cat_dau=None, che=None) -> dict:
    """Ghi bản ghi riêng của tập. zoom None = theo chung; lat None = theo chung; hinhdan dict
    hợp lệ = dán; không hợp lệ + hinhdan_tat = "không dán" (dấu riêng); còn lại = bỏ khoá.
    cat_dau = ✂ giây bỏ đầu riêng tập (None/rỗng = không ghi).
    che = ✂ che chữ Trung riêng tập (None = không ghi → theo 📌 mặc định / ô chung).
    Trả bản ghi đã ghi ({} = đã xoá vì không còn gì riêng)."""
    k = chuan_ep(ep)
    if not k:
        raise ValueError(f"số tập không hợp lệ: {ep!r}")
    moi: dict = {}
    z = doc_zoom(zoom)
    if z is not None:
        moi["zoom"] = z
    if lat is not None:
        moi["lat"] = bool(lat)
    if che is not None:
        moi["che"] = bool(che)
    c = doc_cat_dau(cat_dau)
    if c is not None:
        moi["cat_dau"] = c
    hd = doc_hinhdan(hinhdan)
    if hd:
        moi["hinhdan"] = hd
    elif hinhdan_tat:
        moi["hinhdan"] = {"tat": True}
    if moi:
        if src:
            moi["src"] = Path(str(src)).name
        moi["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _KHOA:
        d = _doc()
        if moi:
            d[k] = moi
        else:
            d.pop(k, None)
        _ghi(d)
    return moi


def bo(ep) -> bool:
    """Xoá bản ghi riêng → tập về theo cài đặt chung. True nếu có bản ghi để xoá."""
    k = chuan_ep(ep)
    with _KHOA:
        d = _doc()
        co = k in d
        if co:
            d.pop(k)
            _ghi(d)
    return co


def hinhdan_path(mau: str) -> Path | None:
    """Tên mẫu → file PNG trong myvoice/hinhdan/ (None = không có)."""
    mau = str(mau or "").strip()
    if not mau or mau != Path(mau).name or not mau.lower().endswith(".png"):
        return None
    p = HINHDAN_DIR / mau
    return p if p.is_file() else None


def ap_dung(ep, zoom_chung, lat_chung, log=None, kich_thuoc=None):
    """(zoom %, lật, hình dán) SẼ dùng khi dựng tập `ep`: riêng tập > 📌 mặc định > ô chung.
    Hình dán → (Path, x, y, w) hay None (mẫu mất file → None + log). kich_thuoc=(w, h) video
    nguồn để hình dán mặc định dời theo tỷ lệ."""
    hl = hieu_luc(ep, zoom_chung, lat_chung, kich_thuoc)
    zoom, lat, hd, tu = hl["zoom"], hl["lat"], hl["hinhdan"], hl["tu"]
    hd_tuple = None
    if hd:
        p = hinhdan_path(hd["mau"])
        if p:
            hd_tuple = (p, hd["x"], hd["y"], hd["w"])
        elif log:
            log(f"⚠️ Tập {chuan_ep(ep)}: mẫu hình dán {hd['mau']} không còn trong {HINHDAN_DIR} → không dán.")
    if log and any(v != "chung" for v in tu.values()):
        log(f"🎛 Tập {chuan_ep(ep)} chỉnh trước (video {TEN_LOAI[hl['loai']]}): phóng {zoom}% ({tu['zoom']})"
            + (f", ↔ lật ({tu['lat']})" if lat else "")
            + (f", hình dán {hd['mau']} ({tu['hinhdan']})" if hd_tuple else ""))
    return zoom, lat, hd_tuple


def _do_co(video):
    """(w, h) của file video hay None (không đưa / không đo được → giữ toạ độ, coi là ngang)."""
    if not video:
        return None
    try:
        import video_khung                        # cùng scripts/
        return video_khung.get_resolution(Path(video))
    except Exception:                             # noqa: BLE001
        return None


def ap_dung_cho_tap(folder, zoom_chung, lat_chung, log=None, video=None):
    """Như ap_dung nhưng nhận THƯ MỤC TẬP (…/G95 - tên) — số tập lấy từ tên thư mục.
    video = file video nguồn sắp dựng (đo cỡ để hình dán mặc định dời theo tỷ lệ)."""
    try:
        import amain_taogiong_gui as gui          # cùng scripts/
        ep = gui.episode_of(Path(folder).name)
    except Exception:
        ep = None
    kich_thuoc = _do_co(video)
    if not ep:
        z, lat = chung_theo_loai(loai_khung(kich_thuoc), zoom_chung, lat_chung)
        return doc_zoom(z, 100), bool(lat), None
    return ap_dung(ep, zoom_chung, lat_chung, log=log, kich_thuoc=kich_thuoc)


def cat_dau_hieu_luc(ep, kich_thuoc=None) -> float:
    """✂ Số giây bỏ đầu video nguồn SẼ dùng khi dựng tập `ep`: riêng > 📌 mặc định > CAT_DAU_MAC_DINH."""
    return float(hieu_luc(ep, 100, False, kich_thuoc)["cat_dau"])


def cat_dau_cho_tap(folder, log=None, video=None) -> float:
    """Như cat_dau_hieu_luc nhưng nhận THƯ MỤC TẬP (…/G95 - tên); không ra số tập → mặc định.
    Có log → ghi một dòng cho biết lấy theo đâu (khi > 0)."""
    try:
        import amain_taogiong_gui as gui          # cùng scripts/
        ep = gui.episode_of(Path(folder).name)
    except Exception:
        ep = None
    if not ep:
        return CAT_DAU_MAC_DINH
    hl = hieu_luc(ep, 100, False, _do_co(video))
    g = float(hl["cat_dau"])
    if log and g > 0:
        log(f"✂ Tập {chuan_ep(ep)}: bỏ {g:g} giây đầu video nguồn trước khi làm video nền ({hl['tu']['cat_dau']}).")
    return g


def che_cho_tap(folder, che_chung, log=None, video=None) -> bool:
    """✂ Che chữ Trung SẼ dùng cho tập ở THƯ MỤC `folder`: riêng tập > 📌 mặc định (theo hình dáng
    `video` nguồn) > ô ✂ chung `che_chung`. Không ra số tập → theo ô chung. Có log → ghi một dòng
    khi KHÁC ô chung (để biết vì sao tập này che / không che)."""
    try:
        import amain_taogiong_gui as gui          # cùng scripts/
        ep = gui.episode_of(Path(folder).name)
    except Exception:
        ep = None
    if not ep:
        return bool(che_chung)
    hl = hieu_luc(ep, 100, False, _do_co(video), che_chung=che_chung)
    che = bool(hl["che"])
    if log and hl["tu"]["che"] != "chung":
        log(f"✂ Tập {chuan_ep(ep)}: {'CHE' if che else 'KHÔNG che'} chữ Trung cháy sẵn "
            f"({hl['tu']['che']} — khung 🎛 Chỉnh trước; ô ✂ chung đang {'bật' if che_chung else 'tắt'}).")
    return che


# ── Bộ mẫu hình dán (dùng chung bộ vẽ của myvideo) ───────────────────────────
def _hdt():
    """module myvideo/hinhdan_thietke (vẽ mẫu LIVE / ĐĂNG KÝ KÊNH) — None nếu thiếu."""
    if str(MYVIDEO_DIR) not in sys.path:
        sys.path.append(str(MYVIDEO_DIR))
    try:
        import hinhdan_thietke as hdt             # noqa: WPS433
        return hdt
    except Exception:                             # noqa: BLE001 — thiếu PIL/font: vẫn dùng PNG có sẵn
        return None


def danh_sach_mau() -> list[Path]:
    """PNG đang có trong myvoice/hinhdan/ (mẫu vẽ sẵn trước, theo thứ tự bên myvideo)."""
    try:
        co = {p.name: p for p in HINHDAN_DIR.iterdir() if p.suffix.lower() == ".png"}
    except OSError:
        return []
    hdt = _hdt()
    thu_tu = list(getattr(hdt, "MAU_TEN", []) or [])
    return [co[n] for n in thu_tu if n in co] + sorted(p for n, p in co.items() if n not in thu_tu)


def ve_mau(ten: str = "", force: bool = True) -> list[Path]:
    """Vẽ bộ mẫu vào myvoice/hinhdan/ với tên kênh `ten` (rỗng = tên đã lưu / "Mimi Audio").
    Không có bộ vẽ → chép PNG của myvideo/hinhdan sang (cùng mẫu, khác tên kênh)."""
    ten = (ten or "").strip()[:40] or ten_kenh()
    HINHDAN_DIR.mkdir(parents=True, exist_ok=True)
    hdt = _hdt()
    if hdt is not None:
        ra = hdt.ve_tat_ca(ten, out_dir=HINHDAN_DIR, force=force)
    else:
        ra = []
        try:
            for p in sorted((MYVIDEO_DIR / "hinhdan").glob("*.png")):
                q = HINHDAN_DIR / p.name
                if force or not q.is_file():
                    q.write_bytes(p.read_bytes())
                ra.append(q)
        except OSError:
            pass
    try:
        (HINHDAN_DIR / "ten.txt").write_text(ten, encoding="utf-8")
    except OSError:
        pass
    return ra


def ten_kenh() -> str:
    """Tên kênh in lên hình dán (hinhdan/ten.txt, ghi khi 🎨 Vẽ lại mẫu); chưa có → mặc định."""
    try:
        t = (HINHDAN_DIR / "ten.txt").read_text(encoding="utf-8").strip().splitlines()
        if t and t[0].strip():
            return t[0].strip()[:40]
    except OSError:
        pass
    return TEN_MAC_DINH


def mau_hinhdan() -> list[dict]:
    """[{ten, path, w, h, doc}] các mẫu — thư mục trống thì vẽ bộ mặc định trước."""
    if not danh_sach_mau():
        try:
            ve_mau(force=False)
        except Exception as e:                    # noqa: BLE001
            print(f"⚠️ Không vẽ được bộ hình dán: {e}")
    ra = []
    for p in danh_sach_mau():
        w, h = kich_thuoc(p)
        ra.append({"ten": p.name, "path": p, "w": w, "h": h, "doc": h > w})
    return ra


def kich_thuoc(p: Path) -> tuple[int, int]:
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:                             # noqa: BLE001
        return 0, 0
