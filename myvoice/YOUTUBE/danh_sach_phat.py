# -*- coding: utf-8 -*-
"""📚 Danh sách phát YouTube theo thể loại (10/12/2026, user duyệt: "hỏi AI trong bước SEO
xem nó thuộc danh sách nào, lúc đăng API thêm tập đó vào danh sách phát; truyện nằm ngoài
thì tạo mới danh sách phát và thêm tập đó vào").

Kênh có các danh sách phát đặt tên "<Thể loại> | Mimi Audio" (7 cái tạo 10/12/2026). Luồng:
  1. Bước SEO (seo_youtube_gemini): đề bài kèm danh sách TÊN THỂ LOẠI đang có trên kênh
     (ten_the_loai_cho_de_bai) → AI in dòng "Danh sách phát: <tên>" (BƯỚC 4); không hợp
     cái nào thì AI tự đề xuất tên thể loại mới cùng phong cách.
  2. seo_docx_parser.parse_seo_docx → khoá "playlist"; đi theo blocks tới upload_episode.
  3. Sau khi video đã lên (dang_tap_youtube.upload_episode): xep_vao_danh_sach(video_id, tên)
     — khớp tên (bỏ đuôi, không dấu, chứa nhau) → có thì thêm, không thì TẠO MỚI (public,
     tên + HAU_TO) rồi thêm. Không bao giờ ném lỗi ra ngoài: video đã đăng, lỗi xếp danh sách
     chỉ là cảnh báo.

Cache danh_sach_phat.json (gitignore): danh sách lần đọc gần nhất, để bước SEO vẫn có tên thể
loại khi API lỗi/không mạng; làm mới mỗi lần đọc API hoặc tạo mới.
Quyền: youtube.force-ssl (đã có trong dang_video_youtube.SCOPES) đủ để đọc/tạo/thêm.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE_FILE = HERE / "danh_sach_phat.json"
HAU_TO = " | Mimi Audio"            # đuôi tên danh sách phát trên kênh
_HAU_TO_RE = re.compile(r"\s*\|\s*mimi\s*audio\s*$", re.IGNORECASE)
MO_TA_MOI = "Tuyển tập truyện audio {ten} — kênh Mimi Audio. Truyện full, nội dung kịch tính, cập nhật mỗi ngày."


# ── Chuẩn hoá / so khớp tên ─────────────────────────────────────────────────────
def bo_hau_to(ten: str) -> str:
    """'Truyện Cổ Đại – Cung Đấu | Mimi Audio' → 'Truyện Cổ Đại – Cung Đấu'."""
    return _HAU_TO_RE.sub("", (ten or "").strip()).strip()


def them_hau_to(ten: str) -> str:
    ten = bo_hau_to(ten)
    return (ten + HAU_TO) if ten else ""


def _khoa(s: str) -> str:
    """Khoá so khớp: bỏ đuôi, bỏ dấu tiếng Việt, thường, chỉ giữ chữ/số, gộp khoảng trắng."""
    s = bo_hau_to(s)
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "D").casefold()
    s = re.sub(r"[^0-9a-z]+", " ", s)
    return " ".join(s.split())


def tim_khop(ten: str, danh_sach: list[dict]) -> dict | None:
    """Danh sách phát khớp `ten` (AI trả về): bằng khoá → tên AI (≥ 2 từ) nằm TRỌN trong tên
    danh sách ("Hào Môn" → "Thiên Kim Thật Giả – Hào Môn") → tên danh sách nằm trong tên AI
    (AI thêm chữ, ≥ 60 % độ dài) → chung ≥ 2/3 số từ. None = không có → sẽ tạo mới."""
    want = _khoa(ten)
    if not want or not danh_sach:
        return None
    for pl in danh_sach:
        if _khoa(pl.get("title", "")) == want:
            return pl
    tot, diem_tot = None, 0.0
    tu_want = set(want.split())
    for pl in danh_sach:
        k = _khoa(pl.get("title", ""))
        if not k:
            continue
        if f" {want} " in f" {k} " and len(tu_want) >= 2:
            diem = len(want) / len(k)
            if diem > diem_tot:
                tot, diem_tot = pl, diem
            continue
        if f" {k} " in f" {want} ":
            diem = len(k) / len(want)
            if diem >= 0.6 and diem > diem_tot:
                tot, diem_tot = pl, diem
            continue
        tu_k = set(k.split())
        chung = len(tu_want & tu_k)
        diem = chung / max(len(tu_want), len(tu_k)) if tu_want and tu_k else 0
        if chung >= 2 and diem >= 2 / 3 and diem > diem_tot:
            tot, diem_tot = pl, diem
    return tot


# ── Cache ───────────────────────────────────────────────────────────────────────
def doc_cache() -> list[dict]:
    try:
        d = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return [x for x in d.get("items", []) if isinstance(x, dict)] if isinstance(d, dict) else []
    except (OSError, ValueError):
        return []


def ghi_cache(items: list[dict]) -> None:
    try:
        CACHE_FILE.write_text(json.dumps({
            "luc": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "items": items,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        logging.warning(f"📚 Không ghi được {CACHE_FILE.name}: {e}")


# ── API ─────────────────────────────────────────────────────────────────────────
def _youtube(log=None):
    import dang_video_youtube as yt
    from googleapiclient.discovery import build
    creds = yt.get_credentials(log or (lambda *_: None), interactive=False)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def doc_api(youtube=None, log=None) -> list[dict]:
    """Mọi danh sách phát của kênh (mine=True) → [{id, title, count, privacy}], ghi cache."""
    youtube = youtube or _youtube(log)
    items, tok = [], None
    while True:
        r = youtube.playlists().list(part="snippet,contentDetails,status", mine=True,
                                     maxResults=50, pageToken=tok).execute()
        for p in r.get("items", []):
            items.append({"id": p["id"], "title": p["snippet"]["title"],
                          "count": int(p.get("contentDetails", {}).get("itemCount", 0)),
                          "privacy": p.get("status", {}).get("privacyStatus", "")})
        tok = r.get("nextPageToken")
        if not tok:
            break
    ghi_cache(items)
    return items


def lay_danh_sach(log=None, youtube=None) -> list[dict]:
    """API trước, lỗi thì cache (có ghi log). Không ném lỗi."""
    log = log or logging.info
    try:
        return doc_api(youtube, log)
    except Exception as e:
        cache = doc_cache()
        log(f"📚 Không đọc được danh sách phát từ API ({str(e)[:120]}) → dùng cache "
            f"{len(cache)} mục.")
        return cache


def ten_the_loai(danh_sach: list[dict] | None = None, log=None) -> list[str]:
    """Tên thể loại (đã bỏ đuôi) để đưa vào đề bài SEO; danh_sach=None → lay_danh_sach()."""
    if danh_sach is None:
        danh_sach = lay_danh_sach(log)
    ra = []
    for pl in danh_sach:
        t = bo_hau_to(pl.get("title", ""))
        if t and t not in ra:
            ra.append(t)
    return ra


def ten_the_loai_cho_de_bai(log=None) -> str:
    """Chuỗi cho đề bài: '"A"; "B"; …' (rỗng khi kênh chưa có / không đọc được)."""
    return "; ".join(f"\"{t}\"" for t in ten_the_loai(log=log))


def tao_moi(youtube, ten: str, log=None) -> dict:
    """Tạo danh sách phát công khai '<ten> | Mimi Audio' → {id, title, count, privacy}."""
    log = log or logging.info
    title = them_hau_to(ten)
    body = {"snippet": {"title": title[:150], "description": MO_TA_MOI.format(ten=bo_hau_to(ten))},
            "status": {"privacyStatus": "public"}}
    r = youtube.playlists().insert(part="snippet,status", body=body).execute()
    pl = {"id": r["id"], "title": r["snippet"]["title"], "count": 0, "privacy": "public"}
    log(f"📚 ĐÃ TẠO danh sách phát mới: “{pl['title']}” (id {pl['id']})")
    cache = [x for x in doc_cache() if x.get("id") != pl["id"]] + [pl]
    ghi_cache(cache)
    return pl


def them_video(youtube, playlist_id: str, video_id: str) -> None:
    youtube.playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": playlist_id,
        "resourceId": {"kind": "youtube#video", "videoId": video_id},
    }}).execute()


def xep_vao_danh_sach(video_id: str, ten: str, log=None, youtube=None,
                      tao_moi_neu_thieu: bool = True) -> dict | None:
    """Thêm video vào danh sách phát tên `ten` (AI chọn ở bước SEO); không có thì tạo mới.
    Trả {"playlist_id", "playlist_title", "created"} hoặc None (tên rỗng / lỗi). KHÔNG ném lỗi."""
    log = log or logging.info
    ten = bo_hau_to(ten)
    if not ten or not video_id:
        return None
    try:
        youtube = youtube or _youtube(log)
        danh_sach = doc_api(youtube, log)
        pl = tim_khop(ten, danh_sach)
        created = False
        if pl is None:
            if not tao_moi_neu_thieu:
                log(f"📚 Không có danh sách phát khớp “{ten}” và không được tạo mới → bỏ qua.")
                return None
            pl = tao_moi(youtube, ten, log)
            created = True
        elif _khoa(pl["title"]) != _khoa(ten):
            log(f"📚 “{ten}” khớp gần đúng danh sách phát “{pl['title']}”.")
        them_video(youtube, pl["id"], video_id)
        log(f"📚 Đã thêm video {video_id} vào danh sách phát “{pl['title']}”.")
        return {"playlist_id": pl["id"], "playlist_title": pl["title"], "created": created}
    except Exception as e:
        log(f"⚠️ Không xếp được video vào danh sách phát “{ten}”: {str(e)[:200]} "
            "(video vẫn đã đăng — thêm tay trên YouTube Studio).")
        return None


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Danh sách phát YouTube của kênh (đọc API, ghi cache).")
    ap.add_argument("--xep", nargs=2, metavar=("VIDEO_ID", "TÊN"), help="Thêm video vào danh sách phát (tạo mới nếu thiếu).")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if a.xep:
        print(xep_vao_danh_sach(a.xep[0], a.xep[1], print))
    else:
        for pl in lay_danh_sach(print):
            print(f"- {pl['title']} | {pl['count']} video | {pl['privacy']} | {pl['id']}")
