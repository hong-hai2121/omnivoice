# -*- coding: utf-8 -*-
"""Lấy ảnh mèo MỚI từ Pixabay API làm ảnh nền thumbnail (09/12/2026).

Trước đây ảnh nền lấy ngẫu nhiên trong kho `myvoice/Anh/` (user tự bỏ ảnh vào). Nay mỗi
lần tạo thumbnail có thể gọi https://pixabay.com/api/ tìm ảnh theo từ khoá (mặc định
"cat"), tải MỘT ảnh chưa dùng về `Anh/pixabay_<id>.jpg` rồi trả đường dẫn cho renderer.
Kho `Anh/` vì thế vẫn là nơi chứa ảnh duy nhất: mọi chỗ đọc `Anh/` (web, GUI, đăng
YouTube) không phải đổi, và khi Pixabay lỗi (mất mạng, hết hạn mức, key sai) thì rơi
về ảnh có sẵn trong kho như cũ (xem dien_tieu_de_thumbnail.chon_anh_thumbnail).

File cạnh module này — đều trong .gitignore:
  pixabay.json          cấu hình + API KEY (bí mật, không đưa lên git)
  pixabay_da_dung.json  id ảnh đã tải, để mỗi tập một ảnh khác nhau; hết thì dùng lại từ đầu
  pixabay_cache.json    kết quả tìm kiếm giữ 24 giờ (điều khoản Pixabay yêu cầu cache)

Điều khoản Pixabay cần nhớ: tối đa 100 yêu cầu/phút; KHÔNG hotlink ảnh (ta tải hẳn về);
mỗi truy vấn chỉ trả tối đa 500 kết quả (totalHits); `largeImageURL` 1280 px là cỡ lớn
nhất của key thường — đủ cho hộp ảnh trên thumbnail (~900 px).
"""
from __future__ import annotations

import json
import logging
import math
import random
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAU_HINH_FILE = HERE / "pixabay.json"
DA_DUNG_FILE = HERE / "pixabay_da_dung.json"
CACHE_FILE = HERE / "pixabay_cache.json"
ANH_DIR = HERE.parent / "Anh"            # = dien_tieu_de_thumbnail.CAT_IMAGE_DIR

API_URL = "https://pixabay.com/api/"
CACHE_GIAY = 24 * 3600                   # Pixabay: "cache requests for 24 hours"
PIXABAY_TOI_DA = 500                     # API chỉ cho lật tới 500 kết quả/truy vấn
# Đo 09/12/2026: API trả trang 3 ảnh 0,3 s, 20 ảnh 11 s, 50 ảnh 14 s, 100 ảnh > 40 s (phía
# Pixabay chậm theo cỡ trang; tải ảnh từ CDN thì nhanh, 315 KB ≈ 2 s). Nên trang 30 ảnh +
# chờ 60 s, thử lại 1 lần khi hết giờ; kết quả cache 24 h nên mỗi trang chỉ chậm một lần/ngày.
TIMEOUT = 60
TEN_FILE_PREFIX = "pixabay_"

MAC_DINH = {
    "bat": True,              # tắt → không gọi API, chỉ dùng kho Anh/
    "api_key": "",
    "q": "cat",               # từ khoá; ≤ 100 ký tự
    "lang": "en",
    "image_type": "photo",
    "orientation": "vertical",   # khung ảnh trên thumbnail là khung ĐỨNG: ảnh ngang bị crop mất đầu mèo
    "category": "animals",
    "safesearch": True,
    "editors_choice": False,
    "min_width": 1280,
    "min_height": 0,
    "order": "popular",
    "per_page": 30,           # 3–200; API chậm theo cỡ trang (xem TIMEOUT), 30 ≈ 12 s
}


class PixabayError(RuntimeError):
    pass


# ── Cấu hình ────────────────────────────────────────────────────────────────────
def doc_cau_hinh() -> dict:
    """Cấu hình hiện tại (mặc định + pixabay.json). Thiếu file / hỏng → mặc định."""
    cfg = dict(MAC_DINH)
    try:
        d = json.loads(CAU_HINH_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            cfg.update({k: v for k, v in d.items() if k in MAC_DINH})
    except (OSError, ValueError):
        pass
    cfg["api_key"] = str(cfg.get("api_key") or "").strip()
    cfg["q"] = str(cfg.get("q") or MAC_DINH["q"]).strip()[:100] or MAC_DINH["q"]
    cfg["bat"] = bool(cfg.get("bat"))
    return cfg


def luu_cau_hinh(**thay_doi) -> dict:
    """Ghi đè vài khoá rồi lưu pixabay.json (chỉ nhận khoá có trong MAC_DINH)."""
    cfg = doc_cau_hinh()
    for k, v in thay_doi.items():
        if k in MAC_DINH and v is not None:
            cfg[k] = v
    CAU_HINH_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def san_sang(cfg: dict | None = None) -> bool:
    """Có bật và có key → mới gọi API."""
    cfg = cfg or doc_cau_hinh()
    return bool(cfg.get("bat")) and bool(cfg.get("api_key"))


def key_an(api_key: str) -> str:
    """Che key khi ghi log/hiện lên trang: 5907…6007."""
    k = str(api_key or "")
    return f"{k[:4]}…{k[-4:]}" if len(k) > 10 else ("(trống)" if not k else "…")


# ── Gọi API (có cache 24 giờ) ───────────────────────────────────────────────────
def _tham_so(cfg: dict, page: int) -> dict:
    per_page = int(cfg.get("per_page") or 200)
    return {
        "q": cfg["q"],
        "lang": cfg.get("lang") or "en",
        "image_type": cfg.get("image_type") or "photo",
        "orientation": cfg.get("orientation") or "all",
        "category": cfg.get("category") or "",
        "min_width": int(cfg.get("min_width") or 0),
        "min_height": int(cfg.get("min_height") or 0),
        "safesearch": "true" if cfg.get("safesearch", True) else "false",
        "editors_choice": "true" if cfg.get("editors_choice") else "false",
        "order": cfg.get("order") or "popular",
        "per_page": max(3, min(200, per_page)),
        "page": int(page),
    }


def _cache_doc() -> dict:
    try:
        d = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _cache_ghi(cache: dict) -> None:
    now = time.time()
    song = {k: v for k, v in cache.items()
            if isinstance(v, dict) and now - float(v.get("luc", 0)) < CACHE_GIAY}
    try:
        CACHE_FILE.write_text(json.dumps(song, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _cache_key(params: dict) -> str:
    return json.dumps(params, sort_keys=True, ensure_ascii=False)


def goi_api(params: dict, api_key: str) -> dict:
    """GET một trang kết quả. Lỗi mạng / mã HTTP / JSON hỏng → PixabayError."""
    import requests   # import muộn: module này còn được nạp ở nơi không cần mạng
    r = None
    for lan in (1, 2):
        try:
            r = requests.get(API_URL, params={"key": api_key, **params}, timeout=TIMEOUT)
            break
        except requests.Timeout:
            if lan == 2:
                raise PixabayError(f"Pixabay không trả lời sau {TIMEOUT} s (đã thử 2 lần).") from None
        except requests.RequestException as e:
            raise PixabayError(f"không nối được Pixabay: {e}") from None
    if r.status_code == 429:
        raise PixabayError("Pixabay báo quá hạn mức (429) — đợi một phút rồi thử lại.")
    if r.status_code == 400 and "Invalid or missing API key" in r.text:
        raise PixabayError("API key Pixabay sai hoặc đã bị thu hồi (400).")
    if r.status_code != 200:
        raise PixabayError(f"Pixabay trả mã {r.status_code}: {r.text[:120]}")
    try:
        d = r.json()
    except ValueError:
        raise PixabayError("Pixabay trả về không phải JSON.") from None
    if not isinstance(d, dict) or "hits" not in d:
        raise PixabayError(f"Pixabay trả về lạ: {str(d)[:120]}")
    return d


def tim(cfg: dict, page: int = 1, log=None) -> dict:
    """Một trang kết quả theo cấu hình; lấy từ cache nếu còn trong 24 giờ."""
    params = _tham_so(cfg, page)
    key = _cache_key(params)
    cache = _cache_doc()
    muc = cache.get(key)
    if isinstance(muc, dict) and time.time() - float(muc.get("luc", 0)) < CACHE_GIAY \
            and isinstance(muc.get("data"), dict):
        return muc["data"]
    data = goi_api(params, cfg["api_key"])
    # Chỉ giữ phần cần: id + url tải + kích thước + tác giả (file cache gọn).
    hits = [{"id": h.get("id"), "largeImageURL": h.get("largeImageURL"),
             "webformatURL": h.get("webformatURL"), "imageWidth": h.get("imageWidth"),
             "imageHeight": h.get("imageHeight"), "user": h.get("user"),
             "pageURL": h.get("pageURL"), "tags": h.get("tags")}
            for h in data.get("hits", []) if h.get("id")]
    data = {"total": data.get("total", 0), "totalHits": data.get("totalHits", 0), "hits": hits}
    cache[key] = {"luc": time.time(), "data": data}
    _cache_ghi(cache)
    if log:
        log(f"🌐 Pixabay “{cfg['q']}” trang {page}: {len(hits)} ảnh (tổng {data['totalHits']}).")
    return data


def thu_ket_noi(api_key: str, q: str = "cat") -> tuple[bool, str]:
    """Nút 🔌 Thử: gọi 1 trang nhỏ (không cache) → (ok, dòng báo)."""
    api_key = (api_key or "").strip()
    if not api_key:
        return False, "Chưa nhập API key."
    cfg = dict(MAC_DINH, api_key=api_key, q=(q or "cat").strip()[:100] or "cat", per_page=3)
    try:
        d = goi_api(_tham_so(cfg, 1), api_key)
    except PixabayError as e:
        return False, str(e)
    n = int(d.get("totalHits") or 0)
    return (n > 0), (f"OK — “{cfg['q']}” có {n} ảnh dùng được." if n
                     else f"Nối được nhưng “{cfg['q']}” không có ảnh nào.")


# ── Sổ ảnh đã dùng ──────────────────────────────────────────────────────────────
def doc_da_dung() -> set[int]:
    try:
        d = json.loads(DA_DUNG_FILE.read_text(encoding="utf-8"))
        return {int(x) for x in d} if isinstance(d, list) else set()
    except (OSError, ValueError, TypeError):
        return set()


def ghi_da_dung(ids) -> None:
    try:
        DA_DUNG_FILE.write_text(json.dumps(sorted(int(x) for x in ids)), encoding="utf-8")
    except OSError:
        pass


def chon_hit(hits: list[dict], da_dung: set[int]) -> dict | None:
    """Ảnh ngẫu nhiên CHƯA dùng (có url tải); hết thì None."""
    ung = [h for h in hits
           if h.get("id") and int(h["id"]) not in da_dung
           and (h.get("largeImageURL") or h.get("webformatURL"))]
    return random.choice(ung) if ung else None


# ── Tải ảnh về kho Anh/ ─────────────────────────────────────────────────────────
def anh_da_co(hit_id: int, anh_dir: Path | None = None) -> Path | None:
    anh_dir = anh_dir or ANH_DIR
    for p in anh_dir.glob(f"{TEN_FILE_PREFIX}{int(hit_id)}.*"):
        if p.is_file() and p.stat().st_size > 0:
            return p
    return None


def tai_anh(hit: dict, anh_dir: Path | None = None, log=None) -> Path:
    """Tải largeImageURL (1280 px) về anh_dir/pixabay_<id>.<đuôi>; kiểm bằng PIL.
    anh_dir mặc định là ANH_DIR (tra lúc gọi, để test đổi được)."""
    import requests
    from PIL import Image

    anh_dir = anh_dir or ANH_DIR
    url = hit.get("largeImageURL") or hit.get("webformatURL")
    hit_id = int(hit["id"])
    co = anh_da_co(hit_id, anh_dir)
    if co:
        return co
    ext = Path(url.split("?")[0]).suffix.lower() or ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    anh_dir.mkdir(parents=True, exist_ok=True)
    dich = anh_dir / f"{TEN_FILE_PREFIX}{hit_id}{ext}"
    tam = dich.with_suffix(dich.suffix + ".part")
    try:
        with requests.get(url, timeout=TIMEOUT, stream=True) as r:
            if r.status_code != 200:
                raise PixabayError(f"tải ảnh {hit_id} lỗi HTTP {r.status_code}")
            with open(tam, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
        with Image.open(tam) as im:
            im.verify()            # file cụt / không phải ảnh → ném lỗi
        tam.replace(dich)
    except Exception:
        try:
            tam.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    if log:
        log(f"⬇ Pixabay #{hit_id} ({hit.get('user') or '?'}, "
            f"{hit.get('imageWidth')}×{hit.get('imageHeight')}) → {dich.name}")
    return dich


def lay_anh_moi(log=None, anh_dir: Path | None = None) -> Path | None:
    """Một ảnh MỚI (chưa dùng) từ Pixabay, đã tải về anh_dir (mặc định ANH_DIR). None khi
    tắt / không key / lỗi — KHÔNG ném lỗi, để bên gọi rơi về kho Anh/ như cũ.

    Duyệt các trang (≤ 500 kết quả) theo thứ tự ngẫu nhiên, trang nào cũng toàn ảnh đã
    dùng thì sang trang khác; dùng hết cả truy vấn thì xoá sổ và lấy lại từ đầu."""
    log = log or logging.info
    anh_dir = anh_dir or ANH_DIR
    cfg = doc_cau_hinh()
    if not san_sang(cfg):
        return None
    try:
        dau = tim(cfg, 1, log)
        tong = min(int(dau.get("totalHits") or 0), PIXABAY_TOI_DA)
        if tong <= 0 or not dau.get("hits"):
            logging.warning(f"⚠️ Pixabay: “{cfg['q']}” không có ảnh nào.")
            return None
        per_page = _tham_so(cfg, 1)["per_page"]
        so_trang = max(1, math.ceil(tong / per_page))
        # Duyệt trang TUẦN TỰ (không xáo): trang 1 vừa gọi xong nằm sẵn trong cache nên
        # ~30 tập đầu chỉ tốn tải ảnh (~2 s); mỗi trang mới chỉ chậm một lần rồi cache
        # 24 h. Xáo trang thì mỗi tập dễ dính một trang chưa cache (đo: 71 s/ảnh).
        # Ảnh TRONG trang vẫn chọn ngẫu nhiên (chon_hit).
        trang = list(range(1, so_trang + 1))
        da_dung = doc_da_dung()
        for luot in (1, 2):
            for p in trang:
                data = dau if p == 1 else tim(cfg, p, log)
                hits = data.get("hits", [])
                # Trong MỘT trang: ảnh hỏng/tải lỗi thì ghi sổ rồi chọn ảnh khác cùng
                # trang, hết ảnh chưa dùng của trang mới sang trang kế.
                while True:
                    hit = chon_hit(hits, da_dung)
                    if hit is None:
                        break
                    da_dung.add(int(hit["id"]))
                    ghi_da_dung(da_dung)
                    try:
                        return tai_anh(hit, anh_dir, log)
                    except Exception as e:
                        logging.warning(f"⚠️ Pixabay: không tải được ảnh #{hit.get('id')}: {e}")
            if luot == 1:
                log(f"ℹ️ Pixabay: đã dùng hết {len(da_dung)} ảnh của “{cfg['q']}” → dùng lại từ đầu.")
                da_dung = set()
                ghi_da_dung(da_dung)
        return None
    except PixabayError as e:
        logging.warning(f"⚠️ Pixabay: {e}")
        return None
    except Exception as e:
        logging.warning(f"⚠️ Pixabay lỗi lạ: {e}")
        return None


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Tải một ảnh mới từ Pixabay về myvoice/Anh.")
    ap.add_argument("--thu", action="store_true", help="Chỉ thử key, không tải.")
    ap.add_argument("--q", default="", help="Từ khoá tạm (không lưu).")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    c = doc_cau_hinh()
    if a.thu:
        ok, msg = thu_ket_noi(c["api_key"], a.q or c["q"])
        print(("✅ " if ok else "❌ ") + msg)
        sys.exit(0 if ok else 1)
    if a.q:
        luu_cau_hinh(q=a.q)
    p = lay_anh_moi()
    print(p or "Không lấy được ảnh (xem cảnh báo ở trên).")
    sys.exit(0 if p else 1)
