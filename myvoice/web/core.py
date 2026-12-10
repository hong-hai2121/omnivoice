"""Cầu nối giữa bản web và code sẵn có trong myvoice/scripts.

Nguyên tắc: KHÔNG chép lại logic nghiệp vụ. Mọi thứ đã có trong
amain_taogiong_gui.py — hằng đường dẫn, cách dò thư mục tập, đọc/ghi cài đặt,
đọc SEO — đều import lại từ đó, nên GUI và web dùng CHUNG một nguồn sự thật:
sửa ở scripts/ là cả hai cùng đổi.

Import module GUI KHÔNG mở cửa sổ nào: khối `App().mainloop()` nằm trong
`if __name__ == "__main__"`, còn phần thân module chỉ định nghĩa hằng + hàm.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from datetime import datetime
from pathlib import Path

# ── Đường dẫn + sys.path (giống cách các script trong scripts/ tự dựng) ──────
WEB_DIR    = Path(__file__).resolve().parent
BASE_DIR   = WEB_DIR.parent                 # myvoice/
REPO_ROOT  = BASE_DIR.parent                # gốc repo (chứa package omnivoice + venv)
SCRIPTS_DIR = BASE_DIR / "scripts"
YOUTUBE_DIR = BASE_DIR / "YOUTUBE"
TRINHDUYET_DIR = BASE_DIR / "TRINHDUYET"      # đăng qua Chrome thật (YouTube Studio + TikTok Studio)
VENV_PYTHON = REPO_ROOT / "venv" / "Scripts" / "python.exe"

for _p in (str(REPO_ROOT), str(SCRIPTS_DIR), str(YOUTUBE_DIR), str(TRINHDUYET_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import amain_taogiong_gui as gui   # noqa: E402  (phải sau khi vá sys.path)
import video_chinhtruoc as vct     # noqa: E402  🎛 chỉnh trước video nguồn theo tập (08/12/2026)

# ── Re-export các hằng dùng nhiều, để phần web không phải gọi gui.X khắp nơi ─
SCRIPT_DIR   = gui.SCRIPT_DIR       # myvoice/kịch_bản
OUTPUT_DIR   = gui.OUTPUT_DIR
VOICE_DIR    = gui.VOICE_DIR
EFFECTS_DIR  = gui.EFFECTS_DIR
MUSIC_DIR    = gui.MUSIC_DIR
MANIFEST_FILE = gui.MANIFEST_FILE
ZH_DOCX_NAME = gui.ZH_DOCX_NAME
EFFECT_NONE  = gui.EFFECT_NONE
NGANG_SOURCE_ALL = gui.NGANG_SOURCE_ALL
SUB_MODE_SRT  = gui.SUB_MODE_SRT
SUB_MODE_BURN = gui.SUB_MODE_BURN
OPTS_DEFAULTS = gui.OPTS_DEFAULTS
PIPE_DEFAULTS = gui.PIPE_DEFAULTS

# Cài đặt CHỈ bản web dùng (chế độ giọng + giọng mẫu đang chọn) — để riêng file
# cho gọn. (save_opt_settings của GUI nay GIỮ lại khoá không nêu khi lưu, nên
# khoá chỉ-web như doc_khung vẫn nằm chung taogiong_options.json được.)
WEB_SETTINGS_FILE = WEB_DIR / "web_settings.json"
# mode mặc định "clone" (OmniVoice nhái giọng mẫu) — cùng OPTS_DEFAULTS của GUI.
# 11/11/2026: "vieneu" = phương án tạo giọng thứ 2 (VieNeu-TTS giọng dựng sẵn, chạy CPU trong
# phần mềm — scripts/taogiong_vieneu.py); vieneu_voice = 1 trong gui.vn.GIONG_DUNG_SAN.
WEB_DEFAULTS = dict(mode="clone", vieneu_voice="Ngọc Huyền", voice="", instruct="", input="", output="",
                    # Tuỳ chọn khối Thumbnail: chế độ đánh số tập cho cả lần chạy
                    # (auto = tự lấy tập kênh còn thiếu | manual = theo số tự nhập),
                    # ảnh nền mặc định, và có làm thêm bản dọc không.
                    epsrc="manual", thumb_photo="", thumb_doc=True,
                    # Link/đường dẫn đã chạy, mới nhất đứng đầu — ô Nguồn hiện
                    # thành nút bấm lại, khỏi phải đi tìm hay gõ lại.
                    src_history=[],
                    # 📘 Dựng xong video thì tự xếp lịch đăng Page Facebook. Để ở
                    # đây (không phải taogiong_pipeline.json) vì đăng Facebook là
                    # chức năng CHỈ bản web có, GUI không biết tới.
                    fb_auto=True,
                    # Bản video đăng lên Page (15/09/2026): "full" = facebook.mp4
                    # trọn tập (nếp cũ) · "ngan" = tiktok.mp4 cắt ngắn giống TikTok.
                    # Áp cho CẢ tự động lẫn nút 📘 đăng tay — script đọc lúc chạy.
                    fb_ban="full",
                    # ⏻/🌙 "xong hết thì tắt máy / cho máy ngủ" của trang web — lựa chọn
                    # lần trước ("" / "shutdown" / "sleep"), power.py ghi/đọc (08/11/2026).
                    power_mode="")

# ── Nguồn: lịch sử + kho file để chọn ───────────────────────────────────────
SRC_HISTORY_MAX = 15        # nhớ bấy nhiêu nguồn gần nhất
SRC_PICK_MAX = 60           # liệt kê tối đa bấy nhiêu file mỗi thư mục

# Hai chỗ file nguồn hay nằm: Downloads của Windows (tải tay về) và downloads_zh
# (mp3 do chính script tải từ link). Nút "Thêm từ máy" bên web đọc đúng hai chỗ này.
DOWNLOAD_DIRS = [
    (Path.home() / "Downloads", "Tải về"),
    (gui.DOWNLOAD_DIR, "mp3 tải từ link"),
]
MEDIA_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma",
              ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".ts", ".m4v"}

STEP_LABELS = [
    ("recognize",   "Nhận diện"),
    ("translate",   "Dịch"),
    ("input",       "input.docx"),
    ("seo",         "SEO"),
    ("thumbnail",   "Thumbnail"),
    ("audio",       "Giọng"),
    ("video_ngang", "Video ngang"),
    ("video_doc",   "Video dọc"),
    ("upload",      "Đăng"),
    ("short",       "Short"),
    ("facebook",    "Facebook"),
]

# Bước KHÔNG tính vào "tập đã xong": đăng YouTube / Short / Facebook là tuỳ chọn
# (mặc định tắt), tính vào sẽ làm mọi tập đã dựng xong từ trước hoá "còn việc".
# Vẫn hiện thành cột riêng trong bảng để nhìn ra tập nào chưa lên Short/Facebook
# (tập 85, 04/09/2026: bảng tick đủ mà Short chưa đăng vì lượt đăng đổ giữa chừng).
DONE_EXCLUDE = {"upload", "short", "facebook", "doc_cho_seo"}
# Tập đã tạo giọng + video ngang khi CHƯA có SEO (03/10/2026): SEO hỏng không còn
# chặn cả tập, nhưng video dọc/TikTok/Short in tiêu đề SEO lên hình (khung dọc) và
# lấy thumbnail dọc làm ảnh bìa → để dành tới khi có SEO. File đánh dấu này (runner
# run_episode ghi/xoá) bảo ⏩ Chạy tiếp chạy lại bước "tts" để dựng nốt phần đó.
DOC_CHO_SEO = "doc_cho_seo.txt"
# Bước ĐĂNG có thể chạy riêng sau khi tập đã dựng xong (nút ⏩ Chạy tiếp
# xếp vào hàng đợi đăng, không đi qua run_episode.py như các bước dựng).
POST_STEPS = ("upload", "short", "facebook")
# ⏩ Chạy tiếp đi HAI LƯỢT (04/10/2026): lượt 1 làm các bước này cho MỌI tập (việc cần
# Gemini/màn hình sáng), xong hết mới tới lượt 2 — thumbnail → giọng + video → đăng.
FRONT_STEPS = ("recognize", "translate", "input", "seo")


# ── Cài đặt ─────────────────────────────────────────────────────────────────
def load_options() -> dict:
    """Cài đặt TTS/video — CHUNG với GUI (taogiong_options.json)."""
    return gui.load_opt_settings()


def save_options(data: dict) -> None:
    gui.save_opt_settings(data)


def load_pipeline() -> dict:
    """Cài đặt quy trình (model nhận diện, tốc độ, auto…) — CHUNG với GUI."""
    return gui.load_pipe_settings()


def save_pipeline(data: dict) -> None:
    gui.save_pipe_settings(data)


def load_web_settings() -> dict:
    try:
        d = json.loads(WEB_SETTINGS_FILE.read_text(encoding="utf-8"))
        return {**WEB_DEFAULTS, **d} if isinstance(d, dict) else dict(WEB_DEFAULTS)
    except Exception:
        return dict(WEB_DEFAULTS)


def save_web_settings(data: dict) -> None:
    merged = {**load_web_settings(), **data}
    WEB_SETTINGS_FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=2),
                                 encoding="utf-8")


# ── Nguồn đã dùng ───────────────────────────────────────────────────────────
def _src_label(src: str) -> str:
    """Nhãn ngắn cho nút bấm lại: link thì lấy tên miền + đuôi, file thì lấy tên."""
    s = src.strip()
    if s.lower().startswith(("http://", "https://")):
        rest = s.split("://", 1)[1]
        # Bỏ ?query và #fragment TRƯỚC khi tách: không thì "?spm=..." thành đoạn
        # cuối và nhãn hoá ra vô nghĩa.
        rest = rest.split("?", 1)[0].split("#", 1)[0]
        host, _, path = rest.partition("/")
        if host.startswith("www."):
            host = host[4:]
        tail = [p for p in path.split("/") if p]
        return f"{host}/{tail[-1]}" if tail else host
    return Path(s).name or s


def source_progress() -> dict[str, dict]:
    """Khoá nguồn (đã chuẩn hoá) → tiến độ của tập làm từ nguồn đó.

    Để đánh dấu link/file nào đã làm rồi ngay trên ô "Gần đây" và bảng chọn file.
    Đọc MỘT file manifest chứ không dò lại từng thư mục tập như episode_rows():
    hàm này chạy mỗi lần vẽ khối Nguồn, mà dò thư mục còn phải mở docx đếm đoạn —
    quá nặng cho một cái nhãn. Runner ghi manifest sau MỖI bước (xem
    run_episode.py) nên bản chụp này đủ tươi.
    """
    out: dict[str, dict] = {}
    for key, entry in gui.load_manifest().items():
        if not isinstance(entry, dict):
            continue
        steps = entry.get("steps")
        # Bỏ bước "đăng" y như episode_rows: đăng YouTube là tuỳ chọn, tính vào
        # thì tập nào dựng xong từ đời nào cũng hoá "còn việc".
        core_steps = {k: bool(v) for k, v in steps.items()
                      if k not in DONE_EXCLUDE} if isinstance(steps, dict) else {}
        done = sum(1 for v in core_steps.values() if v)
        out[gui.norm_source(str(entry.get("source") or key))] = {
            "episode": str(entry.get("episode", "")).strip().zfill(2),
            "done": done, "total": len(core_steps),
            "xong": bool(entry.get("done")) or (bool(core_steps) and done == len(core_steps)),
            # Link đã NẠP (register_sources) mà runner chưa chạy bước nào.
            "cho": is_pending_entry(entry),
        }
    return out


def _danh_dau(key: str, prog: dict[str, dict]) -> dict:
    """Nhãn "đã làm" cho một nguồn: tập mấy, xong chưa, được mấy bước, hay mới nạp
    chờ chạy (`cho`)."""
    p = prog.get(gui.norm_source(key))
    if not p:
        return {"episode": "", "xong": False, "buoc": "", "cho": False}
    return {"episode": p["episode"], "xong": p["xong"], "cho": p.get("cho", False),
            "buoc": f"{p['done']}/{p['total']}" if p["total"] else ""}


def source_history() -> list[dict]:
    """Nguồn đã chạy, mới nhất trước — mỗi mục có `full` (điền vào ô), `label`
    và nhãn đã-làm (`episode`/`xong`/`buoc`) lấy từ manifest."""
    raw = load_web_settings().get("src_history") or []
    prog = source_progress()
    return [{"full": s, "label": _src_label(s), **_danh_dau(s, prog)}
            for s in raw if isinstance(s, str) and s.strip()]


def remember_sources(lines: list[str]) -> None:
    """Đẩy các nguồn vừa chạy lên đầu lịch sử (bỏ trùng, cắt bớt phần cũ)."""
    old = [s for s in (load_web_settings().get("src_history") or []) if isinstance(s, str)]
    merged: list[str] = []
    # lam_sach_nguon: "1. https://…" nhớ thành link trần — bấm lại từ "Gần đây" ra đúng link.
    for s in [*reversed([gui.lam_sach_nguon(l) for l in lines if l.strip()]), *old]:
        if s and s not in merged:
            merged.append(s)
    save_web_settings({"src_history": merged[:SRC_HISTORY_MAX]})


def clear_source_history() -> None:
    save_web_settings({"src_history": []})


# ── Nháp ô Nguồn — MỘT ô cho mọi trang/tab (03/10/2026) ─────────────────────
# Trang Tạo kịch bản, trang Nhận diện và Home đều có ô Nguồn; trước đây mỗi ô một
# nội dung và chuyển trang là mất sạch. Nay trình duyệt gửi nội dung ô về đây mỗi
# lần gõ, trang nào vẽ ra cũng điền sẵn từ đây, tab khác hỏi lại khi được mở lên.
# File riêng, không nằm trong web_settings.json: ghi mỗi lần gõ, gộp chung thì một
# lượt lưu cài đặt chạy song song có thể đè mất.
SRC_DRAFT_FILE = WEB_DIR / "nguon_nhap.json"
_src_draft_lock = threading.Lock()


def load_src_draft() -> dict:
    """{"text": nội dung ô Nguồn, "ver": số phiên bản tăng dần mỗi lần ghi}."""
    try:
        d = json.loads(SRC_DRAFT_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return {"text": str(d.get("text") or ""), "ver": int(d.get("ver") or 0)}
    except Exception:
        pass
    return {"text": "", "ver": 0}


def save_src_draft(text: str) -> dict:
    """Ghi nội dung ô Nguồn (ghi qua file tạm rồi thay, đọc dở không bao giờ thấy
    file cụt). → bản vừa ghi, kèm số phiên bản mới."""
    with _src_draft_lock:
        d = {"text": str(text or ""), "ver": load_src_draft()["ver"] + 1}
        tmp = SRC_DRAFT_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SRC_DRAFT_FILE)
        return d


def drop_from_src_draft(done: list[str]) -> None:
    """Bỏ khỏi ô Nguồn các dòng vừa xếp hàng chạy — để bấm ▶ lần nữa không chạy
    trùng. Chỉ bỏ ĐÚNG các dòng đó, dòng khác (vd vừa dán thêm ở tab khác) giữ nguyên."""
    xong = {s.strip() for s in done if s.strip()}
    if not xong:
        return
    lines = load_src_draft()["text"].splitlines()
    con = [l for l in lines if l.strip() and l.strip() not in xong]
    save_src_draft("\n".join(con) + ("\n" if con else ""))


# ── Nạp link vào bảng tập (17/10/2026) ───────────────────────────────────────
# Nút ⏩ (cả nút ở ô Nguồn lẫn nút ở khối "Chạy cho những tập đã tick") nhận link/file
# đang nằm trong ô Nguồn: mỗi nguồn được GHI NGAY vào manifest (batch_manifest.json)
# với số tập đã cấp + cờ "pending" = đã nạp, chưa chạy bước nào. Nhờ vậy:
#   • bảng tập hiện tập đó ngay (dòng ⏳ đã nạp), ⏩ xem nó như một tập thiếu đủ
#     mọi bước và xếp chạy y như tập đang dở — không cần nhánh riêng cho link mới;
#   • hàng đợi chỉ nằm trong RAM: tắt server/máy giữa chừng thì link đã nạp vẫn
#     còn trong manifest, mở lại bấm ⏩ là chạy tiếp — không mất link;
#   • số tập giữ nguyên qua các lần bấm (plan_episodes/_allocate_episode đều tra
#     manifest), dán lại link cũ cũng về đúng tập đó.
# Runner ghi manifest sau mỗi bước (App._manifest_update) và XOÁ cờ pending khi đó;
# thư mục tập có rồi thì dòng thật thay dòng ⏳. Tập 🗑 xoá thư mục (manifest giữ
# để không cấp lại số) KHÔNG mang cờ này nên không bị ⏩ làm lại từ đầu.
def is_pending_entry(entry: dict) -> bool:
    """Mục manifest là link ĐÃ NẠP, chưa chạy: có cờ pending và chưa có thư mục."""
    return (isinstance(entry, dict) and bool(entry.get("pending"))
            and not entry.get("folder")
            and str(entry.get("episode", "")).strip().isdecimal())


def pending_entries() -> dict[str, dict]:
    """Khoá manifest → mục của các link đã nạp chưa chạy (bỏ mục đã có thư mục tập)."""
    have = {gui.episode_of(p.name) for p in gui.episode_dirs()}
    return {k: e for k, e in gui.load_manifest().items()
            if is_pending_entry(e) and str(e["episode"]).strip().zfill(2) not in have}


def register_sources(lines: list[str], plan: list[str] | None = None
                     ) -> list[tuple[str, str, bool]]:
    """Nạp các nguồn vào manifest → [(nguồn, số tập, mới nạp?)].

    plan: số tập định sẵn cho từng nguồn (plan_episodes — cùng độ dài lines, "" =
    tự cấp). Nguồn đã có trong manifest thì giữ nguyên tập cũ — bấm lại không cấp
    số mới, không tạo tập trùng: còn thư mục tập → (mới nạp? = False, chạy tiếp tập
    đó); thư mục đã 🗑 xoá → nạp LẠI dưới đúng số cũ (mới nạp? = True) — y như 🎙
    vốn dựng lại tập cũ theo manifest; dán lại link là người dùng muốn làm lại."""
    import datetime as _dt
    plan = list(plan or [])
    m = gui.load_manifest()
    skip = gui.load_skip_episodes()
    live = {gui.episode_of(p.name) for p in gui.episode_dirs()}
    # Số đang giữ chỗ: thư mục tập có thật + mục đã nạp chờ chạy (cùng quy tắc với
    # plan_episodes). Mục cũ không pending, không thư mục (tập đã 🗑) KHÔNG chặn —
    # làm bù vẫn cấp lại được số kênh còn thiếu cho truyện khác, như runner xưa nay.
    taken = {str(v.get("episode", "")).strip().zfill(2) for v in m.values()
             if is_pending_entry(v)} | live
    cursor = gui.next_episode_number(last_used_episode(), skip)
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out: dict[int, tuple[str, str, bool]] = {}
    changed = False
    moi: list[tuple[int, str, str]] = []        # (vị trí, nguồn, khoá) chưa có trong manifest
    # LƯỢT 1 — nguồn đã có trong manifest: giữ ĐÚNG số cũ và giữ chỗ số đó trước,
    # để lượt 2 không cấp trùng cho link mới (một link trùng số sẽ bị che mất).
    for i, src in enumerate(lines):
        src = src.strip()
        if not src:
            continue
        key = gui.norm_source(src)
        entry = m.get(key)
        if entry is None:
            # Manifest cũ khoá theo chuỗi thô (trước norm_source) — cùng cách dò với
            # App._allocate_episode để file gõ khác kiểu vẫn về đúng tập cũ.
            for old_key in list(m):
                if old_key != key and gui.norm_source(old_key) == key:
                    entry = m[key] = m.pop(old_key)
                    changed = True
                    break
        if entry is not None and str(entry.get("episode", "")).strip().isdecimal():
            ep = str(entry["episode"]).strip().zfill(2)
            taken.add(ep)
            if ep in live:
                out[i] = (src, ep, False)
                continue
            if not is_pending_entry(entry):
                # Thư mục tập không còn (🗑) → nạp lại dưới số cũ: bỏ tiến độ cũ
                # (file đã mất), về trạng thái "đã nạp, chờ chạy".
                entry.update({"folder": "", "steps": {}, "pending": True, "updated": now})
                entry.pop("done", None)
                changed = True
            out[i] = (src, ep, True)
            continue
        moi.append((i, src, key))
    # LƯỢT 2 — nguồn mới: số theo plan nếu chưa ai giữ, không thì cấp số kế tiếp.
    da_cap: dict[str, str] = {}
    for i, src, key in moi:
        if key in da_cap:          # cùng một link dán hai kiểu ("1. link" và "link") → một tập
            out[i] = (src, da_cap[key], True)
            continue
        ep = str(plan[i]).strip().zfill(2) if i < len(plan) and str(plan[i]).strip() else ""
        if ep in taken:
            ep = ""
        while not ep:
            cand = str(cursor).zfill(2)
            cursor = gui.next_episode_number(cursor, skip)
            if cand not in taken:
                ep = cand
        taken.add(ep)
        da_cap[key] = ep
        m[key] = {"source": key, "episode": ep, "folder": "", "steps": {},
                  "pending": True, "updated": now}
        changed = True
        out[i] = (src, ep, True)
    if changed:
        gui.save_manifest(m)
    return [out[i] for i in sorted(out)]


def drop_pending(episode: str = "") -> int:
    """Bỏ mục đã nạp chưa chạy khỏi manifest: một tập (`episode`) hoặc tất cả ("").
    → số mục đã bỏ. Chỉ đụng mục pending chưa có thư mục; tập thật không bị đụng."""
    want = str(episode or "").strip().zfill(2) if str(episode or "").strip() else ""
    m = gui.load_manifest()
    keys = [k for k, e in pending_entries().items()
            if not want or str(e["episode"]).strip().zfill(2) == want]
    for k in keys:
        m.pop(k, None)
    if keys:
        gui.save_manifest(m)
    return len(keys)


def list_download_files() -> list[dict]:
    """File audio/video trong các thư mục tải về — mới nhất trước, theo từng nhóm.

    Chỉ đọc tên + cỡ + ngày sửa; server chạy ở 127.0.0.1 nên đọc thẳng đĩa máy
    này là đúng chỗ người dùng vừa tải file về. Kèm nhãn đã-làm (xem
    source_progress) để khỏi chọn nhầm file đã chạy rồi.
    """
    prog = source_progress()          # để đánh dấu file nào đã làm rồi
    groups = []
    for folder, label in DOWNLOAD_DIRS:
        try:
            items = [p for p in folder.iterdir()
                     if p.is_file() and p.suffix.lower() in MEDIA_EXTS]
        except Exception:
            continue                      # thư mục không có/không đọc được → bỏ qua
        items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        files = []
        for p in items[:SRC_PICK_MAX]:
            st = p.stat()
            files.append({"name": p.name, "path": str(p),
                          "size": _human_size(st.st_size),
                          "when": _human_when(st.st_mtime),
                          **_danh_dau(str(p), prog)})
        groups.append({"label": label, "folder": str(folder),
                       "files": files, "more": max(0, len(items) - SRC_PICK_MAX)})
    return groups


def _human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


def _human_when(ts: float) -> str:
    import time
    d = time.time() - ts
    if d < 3600:
        return f"{d / 60:.0f} phút trước"
    if d < 86400:
        return f"{d / 3600:.0f} giờ trước"
    if d < 86400 * 7:
        return f"{d / 86400:.0f} ngày trước"
    return time.strftime("%d/%m/%Y", time.localtime(ts))


# ── Danh sách lựa chọn cho các form ─────────────────────────────────────────
def list_voices() -> list[dict]:
    """Giọng mẫu kèm cờ yêu thích — ★ lên đầu, đúng thứ tự combobox bên GUI."""
    favs = gui.load_favorites()
    names = [gui.strip_star(v) for v in gui.list_voice_files()]
    rows = [{"name": n, "fav": n in favs} for n in names]
    rows.sort(key=lambda r: (not r["fav"], r["name"].lower()))
    return rows


def list_voice_names() -> list[str]:
    return [r["name"] for r in list_voices()]


def giong_vieneu_hop_le(ten) -> str:
    """Tên giọng dựng sẵn VieNeu hợp lệ: không có / lạ → mặc định (Ngọc Huyền)."""
    return gui.vn.giong_hop_le(ten)


def toggle_voice_favorite(name: str) -> bool:
    """Bật/tắt ★ cho một giọng — chung file voice_favorites.json với GUI."""
    favs = gui.load_favorites()
    name = gui.strip_star(name)
    if name in favs:
        favs.discard(name)
        on = False
    else:
        favs.add(name)
        on = True
    gui.save_favorites(favs)
    return on


def list_effects() -> list[dict]:
    favs = gui.load_effect_favorites()
    names = [gui.strip_star(e) for e in gui.list_effect_files()]
    rows = [{"name": n, "fav": n in favs} for n in names]
    rows.sort(key=lambda r: (not r["fav"], r["name"].lower()))
    return rows


def list_effect_names() -> list[str]:
    return [r["name"] for r in list_effects()]


def toggle_effect_favorite(name: str) -> bool:
    favs = gui.load_effect_favorites()
    name = gui.strip_star(name)
    if name in favs:
        favs.discard(name)
        on = False
    else:
        favs.add(name)
        on = True
    gui.save_effect_favorites(favs)
    return on


# ── Tập bỏ qua · câu mở đầu · số tập thumbnail (đều dùng chung file với GUI) ──
def load_skip_episodes() -> list[int]:
    return sorted(gui.load_skip_episodes())


def save_skip_episodes(text: str) -> list[int]:
    """Nhận chuỗi người dùng gõ ("7, 12 15") → lưu danh sách số tập bỏ qua."""
    nums = {int(n) for n in re.findall(r"\d+", text or "") if int(n) > 0}
    gui.save_skip_episodes(nums)
    return sorted(nums)


def load_prefix() -> str:
    """Câu hướng dẫn dịch gửi Gemini — CHỈ ĐỌC (cố định trong dich_gemini.TRANSLATE_PREFIX,
    copy_prefix.txt + route lưu đã bỏ 07/09/2026)."""
    return gui.load_prefix()


def thumbnail_episode() -> int:
    return gui.load_episode_number()


def save_thumbnail_episode(n: int) -> None:
    gui.save_episode_number(int(n))


def list_photos() -> list[str]:
    """Ảnh mèo dùng cho thumbnail (myvoice/Anh)."""
    try:
        import dien_tieu_de_thumbnail as renderer
        return sorted(p.name for p in renderer.list_photo_files(renderer.CAT_IMAGE_DIR))
    except Exception:
        return []


def pixabay_cau_hinh() -> dict:
    """Ô Pixabay trong khối Thumbnail (09/12/2026): {bat, api_key, q, key_an, san_sang}.
    Key nằm ở YOUTUBE/pixabay.json (gitignore), không ở web_settings.json."""
    try:
        import anh_pixabay
        cfg = anh_pixabay.doc_cau_hinh()
        return {"bat": cfg["bat"], "api_key": cfg["api_key"], "q": cfg["q"],
                "key_an": anh_pixabay.key_an(cfg["api_key"]),
                "san_sang": anh_pixabay.san_sang(cfg)}
    except Exception:
        return {"bat": False, "api_key": "", "q": "cat", "key_an": "(trống)", "san_sang": False}


def pixabay_luu(bat: bool, api_key: str, q: str) -> dict:
    """Lưu 3 ô của form vào pixabay.json. Ô key để trống = GIỮ key cũ (form không in
    key ra trang), muốn xoá key thì gõ dấu '-'."""
    import anh_pixabay
    api_key = (api_key or "").strip()
    thay = {"bat": bool(bat), "q": (q or "").strip() or "cat"}
    if api_key == "-":
        thay["api_key"] = ""
    elif api_key:
        thay["api_key"] = api_key
    return anh_pixabay.luu_cau_hinh(**thay)


def pixabay_thu(api_key: str, q: str) -> tuple[bool, str]:
    """Nút 🔌 Thử key: ô key trống thì thử key đang lưu."""
    import anh_pixabay
    api_key = (api_key or "").strip()
    if not api_key or api_key == "-":
        api_key = anh_pixabay.doc_cau_hinh()["api_key"]
    return anh_pixabay.thu_ket_noi(api_key, q)


def bocuc_cau_hinh() -> dict:
    """Ô 🤖 Hỏi AI bố cục tiêu đề (09/12/2026, YOUTUBE/tieu_de_bocuc.py): {bat, ngan_sach}."""
    try:
        import tieu_de_bocuc
        m, n, n_to = tieu_de_bocuc.ngan_sach()
        return {"bat": tieu_de_bocuc.dang_bat(), "chon_mau": tieu_de_bocuc.dang_chon_mau(),
                "m": m, "n": n, "n_to": n_to, "bang": tieu_de_bocuc.bang_ngan_sach(),
                "mau": [ten for ten, _cx in tieu_de_bocuc.mau_ai().values()]}
    except Exception:
        return {"bat": True, "chon_mau": True, "m": 4, "n": 18, "n_to": 14,
                "bang": "2 dòng: ≤10 ký tự/dòng · 3 dòng: ≤14 · 4 dòng: ≤18", "mau": []}


def bocuc_luu(bat: bool, chon_mau: bool | None = None) -> dict:
    """Lưu ô 🤖 bố cục + ô 🎨 AI chọn màu chữ (10/12/2026); chon_mau=None → giữ giá trị cũ."""
    import tieu_de_bocuc
    thay = {"bat": bool(bat)}
    if chon_mau is not None:
        thay["chon_mau"] = bool(chon_mau)
    return tieu_de_bocuc.luu_cau_hinh(**thay)


def bocuc_thu(title: str) -> tuple[bool, str]:
    """Nút 🤖 Thử: hỏi AI thật với tiêu đề đang gõ, trả tiêu đề đánh dấu (dòng cách
    bằng ' // ') để dán lại vào ô tiêu đề; không tạo ảnh, không ghi cache."""
    import tieu_de_bocuc
    title = (title or "").strip()
    if not title:
        return False, "Chưa có tiêu đề."
    clean, _f, _d, _b = __import__("dien_tieu_de_thumbnail").parse_title_markup(title)
    markup, plan = tieu_de_bocuc.hoi_ai(clean, log=lambda m: None)
    if not markup:
        return False, "AI không cho bố cục dùng được (xem nhật ký)."
    return True, markup.replace("\n", " // ")


def list_ngang_sources() -> list[str]:
    return gui.list_ngang_sources()


def dem_ngang_sources() -> dict:
    """{tên thư mục con videongang/: (số clip CHƯA lấy, tổng số clip)} — ghép random nhớ
    clip đã lấy qua các lần dựng (18/11/2026, xem gui.dem_ngang_sources)."""
    return gui.dem_ngang_sources()


def dat_lai_ngang_da_lay(value) -> int:
    """↺ Xoá dấu "đã lấy" của nguồn ngang đã chọn ([] = cả kho) → số dấu đã xoá."""
    return gui.dat_lai_ngang_da_lay(value)


def ngang_source_list(value) -> list[str]:
    """Ô "Nguồn clip ngang" → list tên thư mục con đã tick ([] = cả kho); nhận cả
    chuỗi 1 tên cũ lẫn list (xem gui.ngang_source_list)."""
    return gui.ngang_source_list(value)


def list_music() -> list[str]:
    return gui.list_music_files()


# ── Trạng thái từng tập ─────────────────────────────────────────────────────
def seo_docx_valid(seo_docx) -> bool:
    """SEO đã có tiêu đề đọc được chưa (bản port của App._seo_docx_valid)."""
    try:
        seo_docx = Path(seo_docx)
        if not seo_docx.exists():
            return False
        from seo_docx_parser import parse_seo_docx
        return bool((parse_seo_docx(str(seo_docx)).get("title") or "").strip())
    except Exception:
        return False


def default_input_path(saved: str = "") -> str:
    """Ô 'Văn bản nguồn' trang Giọng nói: đường dẫn đã lưu (file .txt cũ không còn mà
    .docx có → đổi sang .docx), mặc định kịch_bản/input.docx."""
    import dich_input_docx as inputdocx
    if saved:
        p = Path(saved)
        # Đường dẫn mặc định cũ (…/input.txt) mà đã có input.docx cạnh đó → sang docx;
        # tên khác do người dùng tự đặt thì giữ nguyên.
        if p.name == inputdocx.LEGACY_INPUT_NAME and p.with_name(inputdocx.INPUT_NAME).is_file():
            return str(p.with_name(inputdocx.INPUT_NAME))
        return str(inputdocx.resolve_input(saved))
    return str(inputdocx.input_for(SCRIPT_DIR))


def translation_pairs(folder) -> tuple[list, list]:
    """(đoạn tiếng Trung, bản dịch hiện có) của 1 tập — đọc MỘT lần rồi dùng cho
    cả trạng thái bước "Dịch" (folder_steps) lẫn danh sách đoạn trống (blank_chunks).

    Chưa có bản nhận diện → ([], []); có nhận diện mà chưa có gemini_result.docx →
    (chunks, [None]*n). Đọc lỗi → ([], []) để bên gọi coi như không rõ."""
    folder = Path(folder)
    zh = gui.find_zh_docx(folder)
    gem = folder / "gemini_result.docx"
    try:
        chunks = gui.read_zh_docx_chunks(zh) if zh else []
        if not chunks:
            return [], []
        if not gem.exists():
            return chunks, [None] * len(chunks)
        import dich_gemini as g
        return chunks, g.read_results_docx(gem, len(chunks))
    except Exception:
        return [], []


def blank_chunks(folder, pairs: tuple[list, list] | None = None) -> list[int]:
    """Số thứ tự các đoạn còn TRỐNG ("(trống)"/"(chưa dịch)"/thiếu) trong
    gemini_result.docx của 1 tập — nguồn cho nút 🔁 Dịch lại đoạn (Trống) và nhãn
    "n trống" ở cột Dịch. Chưa dịch lần nào (không có docx) → [] (việc của bước ②)."""
    folder = Path(folder)
    if not (folder / "gemini_result.docx").exists():
        return []
    chunks, prior = pairs if pairs is not None else translation_pairs(folder)
    if not chunks:
        return []
    import dich_gemini as g
    return g.blank_chunks(prior)


def red_chunks(folder, pairs: tuple[list, list] | None = None) -> list[int]:
    """Số thứ tự các đoạn đang TÔ ĐỎ trong gemini_result.docx của 1 tập (dịch được nhờ
    câu nhắc sau khi Gemini từ chối, hoặc nhờ lượt 2 chat mới — cần người kiểm) →
    nhãn "n đỏ" ở cột Dịch. Không có docx / không đọc được → []."""
    folder = Path(folder)
    gem = folder / "gemini_result.docx"
    if not gem.exists():
        return []
    chunks, _prior = pairs if pairs is not None else translation_pairs(folder)
    if not chunks:
        return []
    try:
        import dich_gemini as g
        return sorted(g.read_red_marks(gem, len(chunks)))
    except Exception:
        return []


# ── Popup ✍️ dịch tay đoạn (trống) — bấm nhãn "n trống" ở cột Dịch ─────────────
# Yêu cầu 06/09/2026: bấm vào nhãn "n trống" mở popup, trái là nguồn tiếng Trung
# (📋 Copy), phải là ô dán bản dịch (📥 Dán) + 💾 Lưu → ghi thẳng đoạn đó vào
# gemini_result.docx, coi như đã dịch tay xong. Route: /api/doan-trong (server.py).
def blank_detail(folder) -> dict:
    """Các đoạn còn TRỐNG của 1 tập kèm nguồn tiếng Trung.
    → {"total": số đoạn, "doan": [{"j", "zh", "dau"}], "loi": chuỗi nếu không làm được}
    "dau" = chuỗi đang nằm trong docx ("(trống)" / "(chưa dịch)" / "" nếu thiếu hẳn)."""
    folder = Path(folder)
    chunks, prior = translation_pairs(folder)
    if not chunks:
        return {"total": 0, "doan": [],
                "loi": "Chưa có bản nhận diện tiếng Trung (tiengTrung.docx) — không có gì để dịch."}
    if not (folder / "gemini_result.docx").exists():
        return {"total": len(chunks), "doan": [],
                "loi": "Tập này chưa dịch lần nào (chưa có gemini_result.docx) — dùng bước ② Dịch."}
    import dich_gemini as g
    doan = [{"j": j, "zh": chunks[j - 1], "dau": (prior[j - 1] or "").strip()}
            for j in g.blank_chunks(prior)]
    return {"total": len(chunks), "doan": doan}


def _backup_gemini_docx(gem: Path) -> Path | None:
    """Sao lưu gemini_result.docx cạnh file gốc (gemini_result.saoluu_<giờ>.docx) —
    cùng quy ước với dich_lai_trong.py, để lùi lại được. Lỗi → None (vẫn ghi tiếp)."""
    if not gem.exists():
        return None
    import shutil
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    dst = gem.with_name(f"gemini_result.saoluu_{stamp}.docx")
    n = 1
    while dst.exists():                 # hai lần lưu trong cùng một giây → không đè bản trước
        n += 1
        dst = gem.with_name(f"gemini_result.saoluu_{stamp}_{n}.docx")
    try:
        shutil.copy2(gem, dst)
        return dst
    except OSError:
        return None


def save_manual_translation(folder, j: int, text: str) -> dict:
    """Ghi bản dịch TAY cho đoạn j (1-based) vào gemini_result.docx của 1 tập.

    Chỉ ghi đè đúng đoạn j; các đoạn khác giữ nguyên, kể cả màu đỏ (save_results_docx
    đọc lại màu cũ). File cũ được sao lưu cạnh đó trước khi ghi. Bản dịch dở (ngắn bất
    thường / còn nhiều chữ Hán / giống câu từ chối của Gemini) VẪN ghi nhưng trả
    "canh_bao" để hiện cho người dùng — dịch tay là quyết định của họ.
    → {"ok", "loi"?, "doan", "ky_tu", "canh_bao": [...], "trong": [đoạn còn trống],
       "sao_luu": tên file sao lưu hoặc ""}"""
    import dich_gemini as g
    folder = Path(folder)
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    # Ký tự điều khiển (trừ xuống dòng / tab) làm python-docx văng lỗi khi ghi.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text).strip()
    if not text or g.is_blank_result(text):
        return {"ok": False, "loi": "Ô bản dịch đang trống — dán nội dung rồi mới 💾 Lưu."}
    if len(text) > 200_000:
        return {"ok": False, "loi": "Bản dịch dài bất thường (>200.000 ký tự) — dán nhầm cả file?"}
    chunks, prior = translation_pairs(folder)
    if not chunks:
        return {"ok": False, "loi": "Chưa có bản nhận diện tiếng Trung (tiengTrung.docx)."}
    gem = folder / "gemini_result.docx"
    if not gem.exists():
        return {"ok": False, "loi": "Chưa có gemini_result.docx — dùng bước ② Dịch trước."}
    try:
        j = int(j)
    except (TypeError, ValueError):
        j = 0
    if not 1 <= j <= len(chunks):
        return {"ok": False, "loi": f"Số đoạn {j} ngoài phạm vi 1..{len(chunks)}."}

    canh_bao = []
    # Dán kèm câu dẫn nhập ("Bản dịch tiếng Việt mạch truyện:"…) → bỏ trước khi ghi,
    # cùng bộ với lúc nhận trả lời Gemini (save_results_docx cũng tự bỏ; làm ở đây
    # để so khớp đọc lại đúng và báo cho người dùng).
    sach = g.strip_lead_lines(text)
    if sach != text:
        if not sach or g.is_blank_result(sach):
            return {"ok": False, "loi": "Ô bản dịch chỉ có câu dẫn nhập của Gemini, không "
                                        "có nội dung — dán lại phần dịch."}
        canh_bao.append("đã bỏ câu dẫn nhập Gemini chèn ở đầu (\"Bản dịch…:\")")
        text = sach
    if g.is_refusal(text):
        canh_bao.append("giống câu TỪ CHỐI của Gemini chứ không phải bản dịch")
    if g.short_red_note(chunks[j - 1], text):    # cùng ngưỡng tô đỏ của bước dịch
        canh_bao.append(g.short_red_note(chunks[j - 1], text))
    if not g.is_translation_done(text):
        canh_bao.append("còn nhiều chữ Hán")

    results = list(prior)
    results[j - 1] = text
    backup = _backup_gemini_docx(gem)
    g.save_results_docx(chunks, results, gem)
    after = g.read_results_docx(gem, len(chunks))
    if " ".join((after[j - 1] or "").split()) != " ".join(text.split()):
        return {"ok": False, "loi": "Ghi xong đọc lại không khớp — kiểm gemini_result.docx"
                                    + (f" (đã sao lưu {backup.name})" if backup else "")}
    return {"ok": True, "doan": j, "ky_tu": len(text), "canh_bao": canh_bao,
            "trong": g.blank_chunks(after), "sao_luu": backup.name if backup else ""}


# ── Popup 🔴 xem đoạn TÔ ĐỎ — bấm nhãn "n đỏ" ở cột Dịch ─────────────────────────
# Yêu cầu 07/09/2026: đoạn dịch được nhờ câu nhắc sau khi Gemini từ chối, hoặc nhờ
# lượt 2 chat mới, được TÔ ĐỎ trong gemini_result.docx để người dùng kiểm. Nhãn
# "n đỏ" mở popup: trái tiếng Trung, phải tiếng Việt (sửa được). ✔ Đã kiểm → bỏ màu
# đỏ (giữ nội dung); 💾 Lưu bản sửa → ghi nội dung mới + bỏ đỏ. Route: /api/doan-do.
def red_detail(folder, tatca: bool = False) -> dict:
    """Các đoạn đang TÔ ĐỎ của 1 tập kèm nguồn tiếng Trung và bản dịch.
    → {"total": số đoạn, "doan": [{"j", "zh", "vi", "xong", "trong"}], "loi": chuỗi nếu
    không làm được}. "xong" = không (còn) đỏ → popup chỉ cho xem; "trong" = đoạn đang
    "(trống)"/"(chưa dịch)".

    tatca=True (15/09/2026): trả về MỌI đoạn của tập, không chỉ đoạn đỏ — cho nút ✅ ở
    cột Dịch: người dùng bấm vào dấu tick để xem đầy đủ các đoạn Trung/Việt cạnh nhau
    sau khi đã lấp trống và kiểm đỏ xong. Đoạn đỏ (nếu còn) vẫn ✔ được ngay trong popup."""
    folder = Path(folder)
    chunks, prior = translation_pairs(folder)
    if not chunks:
        return {"total": 0, "doan": [],
                "loi": "Chưa có bản nhận diện tiếng Trung (tiengTrung.docx)."}
    gem = folder / "gemini_result.docx"
    if not gem.exists():
        return {"total": len(chunks), "doan": [],
                "loi": "Tập này chưa dịch lần nào (chưa có gemini_result.docx)."}
    import dich_gemini as g
    red = g.read_red_marks(gem, len(chunks))
    which = range(1, len(chunks) + 1) if tatca else sorted(red)
    doan = []
    for j in which:
        vi = (prior[j - 1] or red.get(j) or "").strip()
        trong = g.blank_kind(vi) is not None or not vi
        doan.append({"j": j, "zh": chunks[j - 1], "vi": vi if vi else g.BLANK_SENT,
                     "xong": j not in red, "trong": trong})
    return {"total": len(chunks), "doan": doan, "tatca": bool(tatca)}


def review_red_segment(folder, j: int, text: str | None = None) -> dict:
    """Người dùng đã KIỂM đoạn j (1-based) đang tô đỏ: bỏ màu đỏ; nếu `text` khác bản
    đang có thì ghi bản sửa thay vào (chỉ ghi đè đúng đoạn j, đoạn khác giữ nguyên kể
    cả màu đỏ). File cũ được sao lưu cạnh đó trước khi ghi. Bản sửa dở (ngắn bất
    thường / còn nhiều chữ Hán / giống câu từ chối) VẪN ghi nhưng trả "canh_bao".
    → {"ok", "loi"?, "doan", "sua": có đổi nội dung không, "ky_tu", "canh_bao": [...],
       "do": [đoạn còn đỏ], "trong": [đoạn còn trống], "sao_luu": tên file hoặc ""}"""
    import dich_gemini as g
    folder = Path(folder)
    chunks, prior = translation_pairs(folder)
    if not chunks:
        return {"ok": False, "loi": "Chưa có bản nhận diện tiếng Trung (tiengTrung.docx)."}
    gem = folder / "gemini_result.docx"
    if not gem.exists():
        return {"ok": False, "loi": "Chưa có gemini_result.docx — dùng bước ② Dịch trước."}
    try:
        j = int(j)
    except (TypeError, ValueError):
        j = 0
    if not 1 <= j <= len(chunks):
        return {"ok": False, "loi": f"Số đoạn {j} ngoài phạm vi 1..{len(chunks)}."}

    cu = (prior[j - 1] or "").strip()
    moi = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    moi = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", moi).strip()
    # save_results_docx tự bỏ câu dẫn nhập Gemini khi ghi → so "cũ/mới" và đọc lại
    # đều trên bản đã bỏ, kẻo docx cũ còn câu đó bị báo "đọc lại không khớp".
    cu = g.strip_lead_lines(cu)
    moi = g.strip_lead_lines(moi)
    sua = bool(moi) and " ".join(moi.split()) != " ".join(cu.split())
    if sua and g.is_blank_result(moi):
        return {"ok": False, "loi": "Ô bản dịch đang trống — muốn bỏ nội dung thì dùng "
                                    "nhãn \"n trống\" ✍️ sau, không xoá ở đây."}
    if sua and len(moi) > 200_000:
        return {"ok": False, "loi": "Bản sửa dài bất thường (>200.000 ký tự) — dán nhầm cả file?"}

    canh_bao = []
    if sua:
        if g.is_refusal(moi):
            canh_bao.append("giống câu TỪ CHỐI của Gemini chứ không phải bản dịch")
        if g.short_red_note(chunks[j - 1], moi):
            canh_bao.append(g.short_red_note(chunks[j - 1], moi))
        if not g.is_translation_done(moi):
            canh_bao.append("còn nhiều chữ Hán")

    results = list(prior)
    if sua:
        results[j - 1] = moi
    backup = _backup_gemini_docx(gem)
    g.save_results_docx(chunks, results, gem, unred={j})
    after = g.read_results_docx(gem, len(chunks))
    mong = moi if sua else cu
    if " ".join((after[j - 1] or "").split()) != " ".join(mong.split()):
        return {"ok": False, "loi": "Ghi xong đọc lại không khớp — kiểm gemini_result.docx"
                                    + (f" (đã sao lưu {backup.name})" if backup else "")}
    con_do = sorted(g.read_red_marks(gem, len(chunks)))
    return {"ok": True, "doan": j, "sua": sua, "ky_tu": len(mong), "canh_bao": canh_bao,
            "do": con_do, "trong": g.blank_chunks(after),
            "sao_luu": backup.name if backup else ""}


def folder_steps(folder, episode: str, pairs: tuple[list, list] | None = None,
                 source: str = "") -> dict:
    """Các bước ĐÃ XONG của 1 tập, suy từ file thực tế — bản port của
    App._folder_steps (cùng quy ước tên file, để web và GUI báo giống nhau).

    pairs: kết quả translation_pairs(folder) nếu bên gọi đã đọc rồi (episode_rows
    đọc một lần cho cả cột Dịch và nhãn đoạn trống).
    source: nguồn (link/file) của tập theo manifest — để cột Facebook nhận ra mục
    sổ cũ cùng số nhưng của truyện khác (xem _facebook_posted)."""
    folder = Path(folder)
    zh = gui.find_zh_docx(folder)
    gem = folder / "gemini_result.docx"
    # input.docx (05/09/2026), hoặc input.txt của tập cũ — cùng quy ước với GUI.
    import dich_input_docx as inputdocx
    inp = inputdocx.find_input(folder)

    translate_done = False
    if gem.exists():
        try:
            import dich_gemini as g
            chunks, prior = pairs if pairs is not None else translation_pairs(folder)
            if chunks:
                # Cùng bộ chốt với GUI (blocking_chunks): đoạn từ chối / dịch cụt cũng
                # là chưa xong → ⏩ Chạy tiếp gửi lại đoạn đó (một lần); đoạn
                # "(trống)" đã gửi thì để nút 🔁 lấp; đoạn TÔ ĐỎ chưa kiểm (08/09/2026)
                # cũng là chưa xong → ⏩ dừng ở bước dịch cho tới khi ✔ bỏ đỏ.
                # "Dịch lặp" không tính.
                translate_done = not g.blocking_chunks(
                    chunks, prior, g.read_red_marks(gem, len(chunks)))
            else:
                translate_done = True   # không rõ số đoạn → coi gem tồn tại là xong
        except Exception:
            translate_done = True

    return {
        "recognize": bool(zh),
        "translate": translate_done,
        "input": inp is not None,
        "seo": seo_docx_valid(folder / "seoYoutube.docx"),
        "thumbnail": (folder / f"thumbnail{episode}.png").exists(),
        "audio": (folder / "output.wav").exists(),
        # 09/11/2026: "có" = file DÙNG ĐƯỢC (video_hop_le), không chỉ tồn tại — file cụt
        # của lượt dựng bị ngắt từng bị coi là xong → ⏩ bỏ qua dựng mà đem đăng.
        "video_ngang": video_hop_le(folder / "YOUTUBE.mp4")
                        or any(video_hop_le(p) for p in folder.glob("*_videodone.mp4")),
        # '[Full] … .mp4' (trước 20/09/2026: 'facebook <ngày giờ>.mp4') là tên sau
        # khi đăng YouTube (xem rename_doc) — thiếu nhánh này là tập đã đăng lại
        # hiện "chưa có video dọc".
        "video_doc": _doc_video_exists(folder),
        # Bản TikTok (tiktok.mp4, hoặc tên SEO sau khi đăng YouTube) — không thành
        # cột trong bảng (STEP_LABELS), chỉ để missing_steps biết tập có gì để đăng
        # Page khi ô radio chọn "bản cắt ngắn" (fb_ban = ngan).
        "video_tiktok": _tiktok_video_exists(folder),
        # File Short khác với cột "short" (biên nhận ĐÃ ĐĂNG Short).
        "video_short": video_hop_le(folder / "short.mp4"),
        # Đã đăng YouTube chưa — suy từ bản ghi mà dang_tap_youtube để lại.
        "upload": (folder / "youtube_upload.json").exists(),
        # Short: cùng bản ghi đó, chỉ khi có short_video_id (upload_short thành công;
        # lượt đăng đổ sau video chính thì bản ghi có mà Short trống).
        "short": _short_posted(folder),
        # Facebook: CÙNG nguồn sự thật với script FB (pending_episodes): sổ local
        # da_dang.json (kể cả mục ghi khi quét Page) HOẶC biên nhận facebook_upload.json
        # còn hiệu lực. Chỉ nhìn biên nhận thì tập đăng trước khi có biên nhận / tập
        # đăng lại sau khi dựng lại (85, 04/09/2026) hiện "—" trong khi script bảo
        # "đã đăng, không xếp" — hai nơi nói hai đằng.
        "facebook": _facebook_posted(folder, episode, source),
        # Không phải một bước (nằm trong DONE_EXCLUDE): True = video dọc/TikTok/Short
        # còn chờ SEO (xem DOC_CHO_SEO) → missing_steps thêm "tts".
        "doc_cho_seo": (folder / DOC_CHO_SEO).exists(),
    }


def video_hop_le(path) -> bool:
    """Video của tập DÙNG ĐƯỢC chưa (xem video_khung.video_hop_le): file cụt do ffmpeg bị
    ngắt (máy sập / card TDR / Dừng hàng đợi) KHÔNG tính là đã có → ⏩ dựng lại chứ không đem
    đăng. Có cache theo size + mtime nên bảng tập không chậm; chỉ file hỏng là probe lại."""
    try:
        import video_khung                      # scripts/ đã nằm trong sys.path
        return video_khung.video_hop_le(path)
    except Exception:
        return Path(path).is_file()


def doc_video_fallback(folder: Path) -> Path | None:
    """Video dọc ĐẦY ĐỦ của tập theo mẫu tên — đường lui khi không nạp được script
    Facebook. Cùng thứ tự với find_video_full của nó."""
    folder = Path(folder)
    if (folder / "facebook.mp4").exists():
        return folder / "facebook.mp4"
    # '[Full] …' = tên sau khi đăng YouTube. Không glob thẳng mẫu đó được vì trong
    # mẫu glob '[...]' là LỚP KÝ TỰ → so bằng startswith.
    hits = sorted(p for p in folder.glob("*.mp4")
                  if p.name.lower().startswith("[full] "))
    if hits:
        return hits[0]
    for pattern in ("facebook *.mp4", "*_doc.mp4"):
        hits = sorted(folder.glob(pattern))
        if hits:
            return hits[0]
    return None


def _doc_video_path(folder: Path) -> Path | None:
    """Đường dẫn video dọc đầy đủ của tập — cùng phép tìm với script Facebook
    (find_video_full: facebook.mp4 → tên ghi ở youtube_upload.json → mẫu tên)."""
    try:
        return facebook_module().find_video_full(Path(folder))
    except Exception:
        return doc_video_fallback(folder)


def _doc_video_exists(folder: Path) -> bool:
    """Tập có video dọc đầy đủ DÙNG ĐƯỢC để đăng Page không (file cụt không tính)."""
    p = _doc_video_path(folder)
    return p is not None and video_hop_le(p)


def _tiktok_video_exists(folder: Path) -> bool:
    """Tập có bản TikTok DÙNG ĐƯỢC để đăng Page không — cùng phép tìm với script Facebook
    (find_video_ngan: tiktok.mp4 → tên ghi ở youtube_upload.json → mẫu tên)."""
    try:
        p = facebook_module().find_video_ngan(Path(folder))
    except Exception:
        p = Path(folder) / "tiktok.mp4"
    return p is not None and video_hop_le(p)


def _short_posted(folder: Path) -> bool:
    try:
        rec = json.loads((folder / "youtube_upload.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(isinstance(rec, dict) and rec.get("short_video_id"))


def other_sources_of(episode: str, source: str, before: str = "") -> list[str]:
    """Nguồn KHÁC từng mang số tập này theo manifest — số tập được cấp lại cho
    truyện khác (95–97: truyện 31/08 lên Page rồi bị xoá thư mục, 07/09/2026 làm bù
    cấp lại cho ba link mới). Dùng cho mục sổ Facebook cũ không ghi bản dựng
    (dang_video_facebook.ledger_covers).

    before (ISO, mốc đăng bài): chỉ lấy mục cập nhật lần cuối KHÔNG MUỘN hơn mốc đó —
    truyện xuất hiện sau lúc đăng thì không thể là bài đã đăng. Không rõ nguồn hiện
    tại → [] (không đủ cơ sở kết luận, bên gọi coi là đã đăng cho khỏi đăng trùng)."""
    if not source:
        return []
    cur = gui.norm_source(source)
    want = str(episode).strip().lstrip("0") or "0"
    moc = str(before or "").replace(" ", "T")[:19]
    out = []
    for key, entry in gui.load_manifest().items():
        if (str(entry.get("episode", "")).strip().lstrip("0") or "0") != want:
            continue
        src = entry.get("source", key)
        if gui.norm_source(src) == cur:
            continue
        upd = str(entry.get("updated") or "").replace(" ", "T")[:19]
        if moc and upd and upd > moc:
            continue
        out.append(src)
    return out


def _facebook_posted(folder: Path, episode: str, source: str = "") -> bool:
    """Tập trong thư mục này đã lên Page chưa — cùng phép xét với script FB
    (ledger_covers): biên nhận trong thư mục, hoặc mục sổ da_dang.json thuộc ĐÚNG
    bản dựng này (số tập cấp lại cho truyện khác thì mục sổ cũ không tính)."""
    try:
        fb = facebook_module()
        key = str(int(str(episode).strip() or "0"))
        info = (fb.load_ledger().get("eps") or {}).get(key)
        return fb.ledger_covers(info, folder, source,
                                other_sources_of(episode, source, fb.post_time(info)))
    except Exception:
        return (folder / "facebook_upload.json").exists()


def tts_output_steps(options: dict | None = None) -> list[str]:
    """Các đầu ra cần có theo đúng những tuỳ chọn dựng đang bật."""
    opts = {**OPTS_DEFAULTS, **(load_options() if options is None else options)}
    keys = ["audio"]
    for option, key in (("make_video", "video_ngang"),
                        ("make_video_doc", "video_doc"),
                        ("make_tiktok", "video_tiktok")):
        if opts.get(option):
            keys.append(key)
    # run_tts chỉ cắt Short bên trong bước dựng TikTok.
    if opts.get("make_tiktok") and opts.get("make_short"):
        keys.append("video_short")
    return keys


def missing_steps(steps: dict, fb_ban: str | None = None, *,
                  options: dict | None = None, upload: bool = False) -> list[str]:
    """Các bước runner CÒN THIẾU của 1 tập, đúng thứ tự chạy — cho nút ⏩ Chạy tiếp
    (bản web của '▶ Chạy tiếp tập đang chọn' bên GUI). Nhận dict của folder_steps.

    "tts" gộp giọng + các bản video đang bật — _batch_run_tts tự dùng lại phần đã
    có, chỉ render phần thiếu. upload=True: tiếp tục cả lượt đăng chính còn dở.
    """
    out = [k for k in ("recognize", "translate", "input", "seo", "thumbnail")
           if not steps.get(k)]
    # doc_cho_seo: giọng + video ngang dựng lúc chưa có SEO → chạy lại "tts" để dựng
    # nốt video dọc/TikTok/Short (phần đã có được dùng lại) rồi mới tự đăng.
    if any(not steps.get(k) for k in tts_output_steps(options)) or steps.get("doc_cho_seo"):
        out.append("tts")
    # Chỉ khi KHÔNG còn bước dựng nào: việc đăng lẻ còn thiếu. Còn bước dựng thì
    # chuỗi dựng tự nối việc đăng (queue_after_build) nên không liệt vào đây.
    #   short    — video chính đã lên YouTube mà bản ghi chưa có Short (lượt đăng
    #              đổ giữa chừng như tập 85, hoặc Short rớt vì quota như tập 94);
    #   facebook — có video của BẢN đang chọn (facebook.mp4, hoặc tiktok.mp4 khi ô
    #              radio chọn bản cắt ngắn) mà chưa có biên nhận Page. Bên gọi lặp
    #              nhiều tập thì truyền fb_ban đọc một lần, khỏi đọc file mỗi vòng.
    # Tập chưa đăng video chính thì Short đi kèm lượt đăng chính, không tách.
    if not out:
        if upload and steps.get("video_ngang") and not steps.get("upload"):
            out.append("upload")
        elif steps.get("upload") and steps.get("video_short") and not steps.get("short"):
            out.append("short")
        ban = fb_ban if fb_ban is not None else facebook_ban()
        has_fb_video = steps.get("video_tiktok") if ban == "ngan" else steps.get("video_doc")
        if has_fb_video and not steps.get("facebook"):
            out.append("facebook")
    return out


def episode_rows() -> list[dict]:
    """Mọi tập trong kịch_bản/ kèm trạng thái từng bước + nguồn (từ manifest)."""
    manifest = gui.load_manifest()
    by_episode = {}
    for key, entry in manifest.items():
        ep = str(entry.get("episode", "")).strip()
        if ep.isdecimal():
            by_episode[ep.zfill(2)] = {"source": entry.get("source", key),
                                       "updated": entry.get("updated", "")}

    build_keys = ["recognize", "translate", "input", "seo", "thumbnail", *tts_output_steps()]
    # 🎛 Chỉnh trước riêng tập (08/12/2026): tập nào đã có bản ghi → nút 🎛 ở bảng đánh dấu.
    ct_rieng = vct.tat_ca()
    rows = []
    for folder in gui.episode_dirs():
        ep = gui.episode_of(folder.name)
        info = by_episode.get(ep, {})
        pairs = translation_pairs(folder)
        steps = folder_steps(folder, ep, pairs, info.get("source", ""))
        core_steps = {k: bool(steps.get(k)) for k in build_keys}
        if steps.get("doc_cho_seo"):
            core_steps["doc_cho_seo"] = False
        rows.append({
            "episode": ep,
            "name": folder.name,
            "folder": str(folder),
            "title": folder.name.split(" - ", 1)[1] if " - " in folder.name else "",
            "source": info.get("source", ""),
            "updated": info.get("updated", ""),
            # 🎛 video nguồn ĐÃ CÓ trên máy (Downloads/<mã BV>.mp4 hoặc file video chọn từ máy)
            # → nút 🎛 Chỉnh trước ở bảng mở được; "" = chưa tải / nguồn chỉ có tiếng.
            "nguon_video": nguon_video_str(info.get("source", "")),
            "ct_rieng": ep in ct_rieng,
            "steps": steps,
            # Đoạn còn "(trống)" trong gemini_result.docx → nhãn "n trống" ở cột Dịch
            # và danh sách tập cho nút 🔁 Dịch lại đoạn (Trống).
            "trong": blank_chunks(folder, pairs),
            # Đoạn TÔ ĐỎ (dịch được nhờ câu nhắc / chat mới, cần kiểm) → nhãn "n đỏ"
            # ở cột Dịch, bấm mở popup xem Trung/Việt cạnh nhau (app.js).
            "do": red_chunks(folder, pairs),
            # Đã có gemini_result.docx → dấu ✅ / — ở cột Dịch là nút xem đầy đủ các
            # đoạn Trung/Việt (popup dùng chung với "n đỏ", app.js .badge-xem).
            "co_dich": (folder / "gemini_result.docx").exists(),
            "done_count": sum(1 for v in core_steps.values() if v),
            "total_steps": len(core_steps),
            "cho": False,
        })
    # Link đã NẠP (⏩ / nút ⏩ ở ô Nguồn) mà runner chưa chạy bước nào → dòng ⏳ với
    # mọi bước còn thiếu, để ⏩ xếp chạy như tập đang dở và người dùng thấy link
    # không bị mất khi tắt server. Thư mục có rồi thì dòng thật ở trên thay thế.
    have = {r["episode"] for r in rows}
    no_steps = {k: False for k in ("recognize", "translate", "input", "seo", "thumbnail",
                                   "audio", "video_ngang", "video_doc", "video_tiktok",
                                   "video_short", "upload", "short", "facebook",
                                   "doc_cho_seo")}
    for key, entry in manifest.items():
        if not is_pending_entry(entry):
            continue
        ep = str(entry["episode"]).strip().zfill(2)
        if ep in have:
            continue
        have.add(ep)
        rows.append({
            "episode": ep, "name": "", "folder": "", "title": "",
            "source": entry.get("source", key), "updated": entry.get("updated", ""),
            # ⏬ Tải hết trước: video đã về máy dù tập chưa có thư mục → 🎛 vẫn mở được.
            "nguon_video": nguon_video_str(entry.get("source", key)),
            "ct_rieng": ep in ct_rieng,
            "steps": dict(no_steps), "trong": [], "do": [], "co_dich": False,
            "done_count": 0, "total_steps": len(build_keys), "cho": True,
        })
    rows.sort(key=lambda r: int(r["episode"]), reverse=True)
    return rows


def nguon_video_str(source: str) -> str:
    """Nguồn của tập → đường dẫn video ĐÃ CÓ trên máy ("" = chưa có / chỉ có tiếng).
    Không tải gì; chỉ kiểm file (gui.nguon_video_path)."""
    if not (source or "").strip():
        return ""
    try:
        p, _ly_do = gui.nguon_video_path(source)
    except Exception:
        return ""
    return str(p) if p else ""


def nguon_video_cua_so_tap(episode: str) -> tuple[Path | None, str]:
    """Số tập → (video nguồn đã tải, "") hay (None, lý do) — tra manifest theo số tập (kể cả
    link mới nạp ⏬ chưa có thư mục). Cho khung 🎛 Chỉnh trước."""
    ep = vct.chuan_ep(episode)
    if not ep:
        return None, f"số tập không hợp lệ: {episode!r}"
    ly_do = f"tập {ep} không có trong bảng (manifest)"
    hits = []
    for key, entry in gui.load_manifest().items():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("episode", "")).strip().zfill(2) != ep:
            continue
        # Mục có thư mục (đã chạy) xếp trước mục chỉ mới nạp link.
        hits.insert(0 if entry.get("folder") else len(hits), entry.get("source") or key)
    for src in hits:
        p, ly_do = gui.nguon_video_path(src)
        if p:
            return p, ""
    return None, ly_do


def episode_folder(episode: str) -> Path | None:
    return gui.find_episode_dir(episode)


def last_used_episode() -> int:
    """Số tập LỚN NHẤT đã dùng: manifest + thư mục tập + số thumbnail đã lưu."""
    used = {int(v["episode"]) for v in gui.load_manifest().values()
            if str(v.get("episode", "")).isdecimal()}
    for p in gui.episode_dirs():
        used.add(int(gui.episode_of(p.name)))
    used.add(gui.load_episode_number())
    return max(used) if used else 0


def next_episode() -> str:
    """Số tập sẽ cấp cho nguồn MỚI (dùng đúng quy tắc của GUI, kể cả tập bỏ qua)."""
    return str(gui.next_episode_number(last_used_episode())).zfill(2)


def latest_channel_episode() -> int:
    """Số tập LỚN NHẤT đang có trên kênh (theo cache). Không đọc được → 0."""
    try:
        import dang_video_youtube as yt
        data = yt.load_video_cache()
        entry = data["channels"].get(data.get("current"))
        nums = yt.episode_numbers(entry["videos"]) if entry else set()
        return max(nums) if nums else 0
    except Exception:
        return 0


def plan_episodes(sources: list[str], start_ep: str = "",
                  mode: str = "manual") -> list[str]:
    """Số tập cấp cho từng nguồn khi chạy hàng loạt (danh sách CÙNG ĐỘ DÀI sources).

    Ô rỗng ở một vị trí = không chỉ định, để runner tự cấp như thường lệ.

    mode="auto"  — TỰ LÀM BÙ: không cần chọn gì, link 1 lấy số kênh còn thiếu BÉ
                   NHẤT, các link sau tăng dần theo danh sách; hết danh sách thì
                   tiếp tục từ (tập mới nhất kênh đã có + 1).
    mode="manual" — theo số tự nhập: link 1 mang `start_ep`, các link sau vét tiếp
                   danh sách còn thiếu kể từ đó rồi mới cấp số mới. start_ep rỗng
                   → không chỉ định gì (giữ nguyên nếp cũ).

    Hai chỗ luôn nhảy qua: số đã có thư mục trong kịch_bản (tập dựng rồi mà chưa đăng
    — cấp lại sẽ đụng thư mục cũ) và số nằm trong danh sách "tập bỏ qua".

    Nguồn ĐÃ có trong manifest thì để rỗng: runner nhận lại đúng tập cũ (chạy tiếp),
    và nó KHÔNG được tiêu mất một số làm bù vốn dành cho tập mới.
    """
    n = len(sources)
    todo = missing_episodes()["todo"]
    skip = gui.load_skip_episodes()

    if mode == "auto":
        pool = list(todo)                       # bé nhất trước
        # Hết tập còn thiếu → nối tiếp sau tập MỚI NHẤT KÊNH ĐÃ CÓ (không dùng bộ
        # đếm thumbnail ở máy — số đó có thể vống lên vì vài lần tạo ảnh thử).
        cursor = gui.next_episode_number(latest_channel_episode(), skip)
    else:
        start = str(start_ep or "").strip()
        if not start.isdecimal():
            return [""] * n
        start = start.zfill(2)
        # Gõ/bấm số nào thì bắt đầu từ ĐÚNG chỗ đó trong danh sách; số không nằm
        # trong danh sách thì chỉ dùng riêng nó rồi chuyển sang cấp số mới.
        pool = todo[todo.index(start):] if start in todo else [start]
        cursor = gui.next_episode_number(last_used_episode(), skip)

    manifest = gui.load_manifest()
    known = {gui.norm_source(k): e for k, e in manifest.items()}
    taken = {gui.episode_of(p.name) for p in gui.episode_dirs()}
    # Số đang GIỮ CHỖ trong manifest cũng không cấp cho link mới (17/10/2026):
    # mục đã nạp chờ chạy (pending), và mục của chính các nguồn trong mẻ này —
    # nguồn đã có tập thì chạy lại ĐÚNG số cũ, cấp số đó cho link khác là hai link
    # trùng số, một link bị che mất (BV12VJr6VEzU giữ 119, link 1 cũng được 119).
    trong_me = {gui.norm_source(s) for s in sources}
    for k, e in manifest.items():
        ep_cu = str(e.get("episode", "")).strip()
        if ep_cu.isdecimal() and (is_pending_entry(e) or gui.norm_source(k) in trong_me):
            taken.add(ep_cu.zfill(2))

    out: list[str] = []
    for src in sources:
        if gui.norm_source(src) in known:
            out.append("")
            continue
        ep = ""
        while pool and not ep:              # ưu tiên vét danh sách làm bù
            cand = pool.pop(0)
            if cand not in taken:
                ep = cand
        while not ep:                       # hết danh sách → cấp số mới
            cand = str(cursor).zfill(2)
            cursor = gui.next_episode_number(cursor, skip)
            if cand not in taken:
                ep = cand
        taken.add(ep)                       # tránh 2 link trong cùng mẻ trùng số
        out.append(ep)
    return out


# ── Đăng Facebook (Page MimiAudio) ──────────────────────────────────────────
FACEBOOK_DIR = BASE_DIR / "FACEBOOK"


def facebook_auto() -> bool:
    """Ô "📘 Dựng xong thì tự lên lịch Facebook" có đang bật không.

    Đọc lại mỗi lần hỏi (không nhớ vào biến) để đổi ô giữa mẻ đang chạy là tập
    kế tiếp theo ngay, khỏi phải dừng cả mẻ."""
    return bool(load_web_settings().get("fb_auto", True))


def facebook_ban() -> str:
    """Bản video đăng lên Page: "full" (facebook.mp4) hay "ngan" (tiktok.mp4 cắt
    ngắn giống TikTok) — ô radio trong khối 📘 Đăng Facebook.

    Cũng đọc lại mỗi lần hỏi như facebook_auto: script Facebook hỏi lúc CHẠY nên
    đổi ô trong lúc việc còn nằm chờ trong hàng đợi là lượt đó theo bản mới. Giá
    trị lạ quy về "full" để tập cũ/không có cài đặt vẫn đăng như trước nay."""
    val = str(load_web_settings().get("fb_ban", "full") or "").strip().lower()
    return "ngan" if val == "ngan" else "full"


_FB_MOD = None


def facebook_module():
    """Module dang_video_facebook nạp một lần rồi giữ lại.

    Trang web xem trước giờ đăng bằng CHÍNH các hàm của script (plan_slots /
    known_busy) — hai bên tính khác nhau thì bảng trên màn hình nói một đằng,
    Facebook nhận một nẻo. Nạp theo đường dẫn (không import gói) vì chính script
    đó lại import module này; nạp lại mỗi lần gọi thì mỗi lần mở trang lại chạy
    thân module một lượt nên nhớ luôn vào biến.
    """
    global _FB_MOD
    if _FB_MOD is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_fb_sched", FACEBOOK_DIR / "dang_video_facebook.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)                    # type: ignore[union-attr]
        _FB_MOD = mod
    return _FB_MOD


def facebook_pending() -> dict:
    """Danh sách tập CHƯA đăng Page + lịch đang chờ, cho khối “Đăng Facebook”.

    KHÔNG gọi Graph API ở đây — mở trang mà đi gọi mạng thì trang chậm theo đường
    truyền (cùng lý do với tên kênh YouTube ở _upload_ctx). Mọi thứ đọc từ hai
    file do chính script ghi ra: sổ đã đăng (da_dang.json) và bản chụp Page gần
    nhất (page_cache.json); chưa quét lần nào thì `scanned` = False và trang sẽ
    mời bấm nút 🔄.
    """
    # SỔ ĐÃ ĐĂNG ghi ở local (FACEBOOK/da_dang.json) — script cập nhật mỗi lần
    # đăng xong; nút 🔄 dùng khi cần đối chiếu lại với Page (có bài đăng tay,
    # hoặc vừa xoá bớt bài đã lên lịch).
    try:
        led = json.loads((FACEBOOK_DIR / "da_dang.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        led = {}
    eps = led.get("eps") if isinstance(led.get("eps"), dict) else {}
    seen = {int(n) for n in eps}
    try:
        cache = json.loads((FACEBOOK_DIR / "page_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    # Mọi luật về lịch (biên nhận còn hiệu lực không · khung nào bận · giờ dự
    # kiến) đều gọi thẳng hàm của script, không chép lại — xem chú thích đầu file.
    try:
        fb = facebook_module()
    except Exception:
        fb = None
    # Bản đăng (full / ngan) — cùng phép chọn video + tiêu đề với script (find_video
    # / title_for của nó), để bảng xem trước hiện ĐÚNG file và tiêu đề sẽ lên Page.
    ban = facebook_ban()

    rows, missing = [], []
    for r in sorted(episode_rows(), key=lambda r: int(r["episode"])):
        folder = episode_folder(r["episode"])
        if folder is None:
            continue
        # Biên nhận facebook_upload.json bị đánh dấu removed_from_page (bài đã bị
        # xoá khỏi Page, nút 🔄 phát hiện) thì tập đó lại là hàng chờ. Mục sổ chỉ
        # tính khi thuộc ĐÚNG bản dựng này (ledger_covers — cùng phép xét với script
        # và cột Facebook của bảng): số tập cấp lại cho truyện khác thì tập mới vẫn
        # là hàng chờ, kèm dòng nhắc Page còn bài cũ cùng số.
        info = eps.get(str(int(r["episode"])))
        if fb:
            if fb.ledger_covers(info, folder, r["source"],
                                other_sources_of(r["episode"], r["source"], fb.post_time(info))):
                continue
        elif int(r["episode"]) in seen or (folder / "facebook_upload.json").exists():
            continue
        luu_y = fb.old_post_note(info) if fb and isinstance(info, dict) else ""
        video = None
        if fb:
            video = fb.find_video(folder, ban)
        elif ban == "ngan":
            if (folder / "tiktok.mp4").exists():
                video = folder / "tiktok.mp4"
        else:
            video = doc_video_fallback(folder)
        if video is None:
            missing.append(r["episode"])       # có tập nhưng chưa dựng video bản này
            continue
        seo = seo_blocks(folder, r["episode"])
        rows.append({"episode": r["episode"], "video": video.name,
                     # Tiêu đề ĐÚNG như bài sẽ đăng: tiêu đề YouTube + hashtag
                     # của mô tả, gộp một dòng (compose_facebook_title); bản cắt
                     # ngắn thêm "Full ở" đằng trước như TikTok (title_for).
                     "title": (fb.title_for(seo, r["episode"], ban) if fb
                               else (seo or {}).get("title_facebook")
                               or (seo or {}).get("title", "")),
                     "size_mb": video.stat().st_size // 1_000_000,
                     "luu_y": luu_y,         # Page còn bài cũ cùng số (truyện khác)
                     "when": ""})            # điền ngay bên dưới

    # Giờ dự kiến của từng tập — tính bằng ĐÚNG hàm mà lúc chạy thật sẽ dùng
    # (plan_slots của script): lấp vào các khung 9h/19h còn trống theo lịch đọc
    # được lần bấm 🔄 gần nhất. Chưa đọc lịch lần nào thì known_busy trả None và
    # plan_slots lùi về nếp cũ (nối sau mốc xa nhất).
    sched, filled = [], False
    try:
        busy = fb.known_busy(led, cache)
        for row, when in zip(rows, fb.plan_slots(len(rows), fb.known_anchor(led), busy)):
            row["when"] = when.strftime("%d/%m %H:%M")
        filled = busy is not None
        # Lịch ĐANG CHỜ trên Page để hiện ngay trong khối: người xem biết ngày nào
        # đã có bài, ngày nào còn trống — chính là chỗ các tập trên sẽ được xếp vào.
        now, rows_sched = datetime.now(), []
        for s in (cache.get("slots") or []):
            try:
                t = datetime.fromisoformat(str(s.get("when")))
            except (TypeError, ValueError):
                continue
            if t > now:
                rows_sched.append((t, s.get("ep") or ""))
        # Sắp theo MỐC THẬT rồi mới đổi ra chữ: sắp theo chuỗi "%d/%m" thì sang
        # tháng mới là 01/09 đứng trước 30/08.
        sched = [{"when": t.strftime("%d/%m %H:%M"), "ep": ep}
                 for t, ep in sorted(rows_sched)]
    except Exception:
        pass                                  # không xem trước được thì để trống

    # Mốc TẠM NGƯNG khi script chạm 75% hạn mức Graph API — hiện lên khối để
    # người bấm biết vì sao nút đang đứng yên (script tự từ chối chạy tới giờ đó).
    cooldown = ""
    try:
        cd = json.loads((FACEBOOK_DIR / "cooldown.json").read_text(encoding="utf-8"))
        until = datetime.fromisoformat(cd["until"])
        if until > datetime.now():
            cooldown = until.strftime("%H:%M")
    except (OSError, ValueError, KeyError):
        pass

    return {"rows": rows, "missing": missing, "scanned": bool(eps),
            "fetched": str(led.get("synced", "")), "on_page": len(seen),
            "cooldown": cooldown, "auto": facebook_auto(),
            # Bản đang chọn: khối vẽ ô radio + đổi lời chú (video nào, thiếu gì).
            "ban": ban,
            # Lịch đang chờ + lúc đọc được nó: khối trên trang hiện thành bảng
            # riêng, và biết `filled` để nói giờ dự kiến là lấp chỗ trống hay chỉ
            # nối đuôi (chưa bấm 🔄 lần nào).
            "sched": sched, "filled": filled,
            "slots_at": str(cache.get("slots_at", ""))}


# ── Nội dung SEO để copy khi đăng video ─────────────────────────────────────
def seo_blocks(folder, episode: str) -> dict | None:
    """Tiêu đề / tiêu đề TikTok / mô tả / thẻ tag — dùng ĐÚNG các hàm compose của
    thumbnail_gui.py (bản port của App._seo_copy_blocks) nên khớp tuyệt đối với
    3 nút Copy bên GUI."""
    seo_docx = Path(folder) / "seoYoutube.docx"
    if not seo_docx.exists():
        return None
    try:
        from seo_docx_parser import parse_seo_docx
        import thumbnail_gui as tg

        seo = parse_seo_docx(str(seo_docx))
        ep = episode if str(episode).strip().isdecimal() else ""
        title = tg.compose_youtube_title(seo.get("title", ""), ep)
        title_tiktok = tg.compose_tiktok_title(seo.get("title", ""), ep)
        desc = tg.add_episode_to_description(seo.get("description", ""), ep)
        desc = tg.add_episode_hashtag_top(desc, ep)
        desc = tg.add_full_hashtags(desc)
        tags = tg.cap_tags(seo.get("tags", []), ep, seo.get("title", ""))
        # Tiêu đề bài Facebook: tiêu đề YouTube + hashtag của mô tả, gộp một dòng.
        title_fb = tg.compose_facebook_title(seo.get("title", ""), ep, desc)
        return {"title": title or "", "title_tiktok": title_tiktok or "",
                "title_facebook": title_fb or "",
                "desc": desc or "", "tags": tags or "",
                # 📚 danh sách phát AI chọn ở BƯỚC 4 (10/12/2026) → upload_episode xếp vào
                "playlist": (seo.get("playlist") or "").strip()}
    except Exception:
        return None


# ── Cài đặt TTS gửi cho runner ──────────────────────────────────────────────
def _f(value, default: float, lo: float, hi: float) -> float:
    try:
        v = float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return default
    return max(lo, min(v, hi))


def _i(value, default: int, lo: int, hi: int) -> int:
    try:
        v = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default
    return max(lo, min(v, hi))


def tts_settings() -> tuple[dict | None, str]:
    """Gói cài đặt cho runner tạo giọng — bản đọc-từ-JSON của
    App._collect_tts_settings (GUI đọc tk.Var, web đọc file cài đặt).

    Trả về (settings, lỗi). settings=None nghĩa là cấu hình còn thiếu.
    """
    opts = load_options()
    web = load_web_settings()

    mode = web.get("mode", "clone")
    if mode not in gui.MODES:          # giá trị lạ → clone
        mode = "clone"
    if mode == gui.MODE_VIENEU:
        # 11/11/2026: giọng dựng sẵn VieNeu chạy CPU trong tiến trình (gui.nap_engine); tên
        # giọng là voice_param. Thiếu kho / thiếu gói → báo rõ cần gì, không âm thầm đổi clone.
        tt = gui.vn.trang_thai()
        if not tt["san_sang"]:
            return None, f"Chế độ 🗣 VieNeu chưa dùng được: {tt['mo_ta']} — hoặc chọn chế độ 🎙 Clone."
        voice_param = giong_vieneu_hop_le(web.get("vieneu_voice"))
    elif mode == "clone":
        voice = (web.get("voice") or "").strip()
        available = list_voice_names()
        if voice not in available:
            voice = available[0] if available else ""
        if not voice:
            return None, f"Chưa có giọng mẫu nào trong {VOICE_DIR}"
        voice_param = str(VOICE_DIR / voice)
    elif mode == "design":
        voice_param = (web.get("instruct") or "").strip()
        if not voice_param:
            return None, "Chế độ Thiết kế cần mô tả giọng đọc."
    else:
        voice_param = None

    effect_name = (opts.get("effect") or "").strip()
    effect_path = None
    if effect_name and effect_name != EFFECT_NONE:
        p = EFFECTS_DIR / gui.strip_star(effect_name)
        effect_path = str(p) if p.exists() else None

    return dict(
        mode=mode, voice_param=voice_param,
        chunk=_i(opts.get("chunk"), 160, 40, 2000),
        # Tông giọng (bán cung) áp lên output.wav sau khi ghép — mặc định +1.
        pitch=_f(opts.get("pitch"), gui.OPTS_DEFAULTS["pitch"], gui.PITCH_MIN, gui.PITCH_MAX),
        # Bộ lọc giọng kiểu CapCut (tiếng vang trường độ / cường độ, thiếu niên), 0–100.
        fx=gui.hu.fx_from(opts),
        make_video=bool(opts.get("make_video")), effect=effect_path,
        make_video_doc=bool(opts.get("make_video_doc")),
        doc_speed=_f(opts.get("doc_speed"), 1.0, 0.5, 2.0),
        doc_percent=_i(opts.get("doc_percent"), 100, 1, 100),
        ngang_speed=_f(opts.get("ngang_speed"), 1.0, 0.5, 2.0),
        # list tên thư mục con videongang/ đã tick (gộp clip, xáo chung); [] = cả kho
        ngang_source=gui.ngang_source_list(opts.get("ngang_source")),
        # 🎞 Video ngang lấy VIDEO TẢI XUỐNG của tập làm nguồn hình (24/10/2026): tắt
        # tiếng gốc lúc dựng, phóng to % rồi cắt giữa; tắt = ghép clip videongang/.
        ngang_tu_nguon=bool(opts.get("ngang_tu_nguon")),
        ngang_nguon_zoom=_i(opts.get("ngang_nguon_zoom"), 120, 100, 200),
        ngang_nguon_lat=bool(opts.get("ngang_nguon_lat")),   # ↔ lật ngang video nguồn (07/12/2026)
        # 🎬 Intro kênh ghép đầu video ngang (09/12/2026, myvoice/intro/*.mp4 mới nhất); mặc định bật.
        ngang_intro=bool(opts.get("ngang_intro", True)),
        # ✂ Che chữ Trung cháy sẵn (08/11/2026): bật = cắt mép + dải đen / dải dọc 852;
        # mặc định TẮT = giữ nguyên khung hình gốc 1:1.
        che_chu_trung=bool(opts.get("che_chu_trung", False)),
        doc_from_ngang=bool(opts.get("doc_from_ngang")),
        doc_from_subfolder=bool(opts.get("doc_from_subfolder")),
        doc_no_effect=bool(opts.get("doc_no_effect")),
        # Bản dọc từ video gốc + khung dọc tạo sẵn (scripts/video_doc_khung.py).
        doc_khung=bool(opts.get("doc_khung", True)),
        make_tiktok=bool(opts.get("make_tiktok")),
        # YouTube Short ≤2:50 cắt từ chính video TikTok, đăng tự động sau bản chính
        # 1 giờ (xem scripts/video_short.py + YOUTUBE/dang_tap_youtube.upload_short).
        make_short=bool(opts.get("make_short")),
        # 🔊 Âm lượng cơ bản (dB) cộng thẳng lên output.wav ở bước cuối — 0 = giữ nguyên (06/11/2026).
        am_luong=gui.hu.parse_amluong(opts.get("am_luong_db"), gui.OPTS_DEFAULTS["am_luong_db"]),
        tiktok_speed=_f(opts.get("tiktok_speed"), 1.0, 0.5, 2.0),
        tiktok_percent=_i(opts.get("tiktok_percent"), 50, 1, 100),
        tiktok_no_effect=bool(opts.get("tiktok_no_effect")),
        # Chữ 'Mimi audio Số N' nung lên TikTok — mặc định TẮT từ 08/09/2026 (bản dọc
        # khung đã có thẻ Mimi audio + hashtag, TikTok lấy hình từ đó nên chữ bị chồng).
        tiktok_caption=bool(opts.get("tiktok_caption", False)),
        tiktok_caption_pos=_i(opts.get("tiktok_caption_pos"), 40, 0, 100),
        # 🎼 MỘT ô cho mọi video dọc của tập (facebook.mp4 + tiktok.mp4): một bài ngẫu
        # nhiên mỗi tập, lặp tới hết video (27/11/2026).
        tiktok_music=bool(opts.get("tiktok_music")),
        tiktok_music_db=_i(opts.get("tiktok_music_db"), -12, -40, 0),
        make_sub=bool(opts.get("make_sub")),
        # Phụ đề video DỌC (facebook.mp4) — cùng kiểu/model/số ký tự với video
        # ngang, khung 1080x1920 tự rút dòng ngắn lại (xem make_youtube_sub).
        make_sub_doc=bool(opts.get("make_sub_doc")),
        sub_mode=opts.get("sub_mode") or SUB_MODE_SRT,
        sub_model=opts.get("sub_model") or "large-v3-turbo",
        sub_max_chars=_i(opts.get("sub_max_chars"), 50, 10, 200),
        # Kiểu TRÌNH BÀY khi vẽ cứng (kho scripts/kieusub_mau, dùng chung myvideo)
        # + font đè lên font của kiểu (rỗng = theo kiểu).
        sub_kieu=opts.get("sub_kieu") or "hopbo",
        sub_font=opts.get("sub_font") or "",
        sub_mau=opts.get("sub_mau") or "",
        # Màu VIỀN quanh chữ (rỗng = viền gốc của kiểu).
        sub_mau_vien=opts.get("sub_mau_vien") or "",
        sub_vitri=str(opts.get("sub_vitri") or ""),
        # Cỡ chữ = % so với cỡ gốc của kiểu (rỗng/100 = giữ nguyên); số dòng mỗi
        # lần hiện chữ (2 = gom hai dòng như ảnh mẫu của kho kiểu).
        sub_cochu=str(opts.get("sub_cochu") or ""),
        # Bề ngang dòng chữ: % so với bề ngang chuẩn (rỗng/100 = như cũ) —
        # hẹp lại thì xuống dòng sớm, chữ gom về giữa (kieusub.ap_bengang).
        sub_bengang=str(opts.get("sub_bengang") or ""),
        sub_dong=_i(opts.get("sub_dong"), 2, 1, 2),
    ), ""


# ── Đăng YouTube ────────────────────────────────────────────────────────────
def upload_slots_text(default: str = "08:00 & 12:00 & 18:00") -> str:
    """Các khung giờ đăng đang cài (ô ⏰ khối Đăng YouTube → dang_tudong.json), "08:00 & 12:00 & 18:00"."""
    try:
        import dang_video_youtube as yt
        return " & ".join(f"{h:02d}:{m:02d}" for h, m in yt.upload_slots())
    except Exception:
        return default


def khung_gio_text(khung) -> list[str]:
    """Chuỗi người gõ ở ô ⏰ ("8h, 12:00 18:00") → ["08:00", "12:00", "18:00"] để lưu."""
    try:
        import dang_tap_youtube as up
        return up.khung_gio_text(khung)
    except Exception:
        return ["08:00", "12:00", "18:00"]


def _yt_module() -> tuple[object | None, str]:
    """Nạp phần đăng YouTube + kiểm hai thứ ngoài tầm token: thư viện Google API và
    client_secret.json. → (module, lỗi). Chung cho upload_check và youtube_login."""
    try:
        import dang_video_youtube as yt
    except Exception as e:
        return None, f"Không nạp được phần đăng YouTube: {e}"

    missing = yt._check_deps()
    if missing:
        return None, ("Thiếu thư viện Google API (" + missing + "). Cài bằng: pip "
                      "install google-api-python-client google-auth-oauthlib "
                      "google-auth-httplib2")
    if not yt.CLIENT_SECRET_FILE.exists():
        return None, f"Chưa có {yt.CLIENT_SECRET_FILE.name} trong myvoice/YOUTUBE/."
    return yt, ""


def upload_check() -> tuple[bool, str]:
    """Đủ điều kiện đăng YouTube chưa? → (ok, thông báo lỗi).

    KHÔNG BAO GIỜ mở trình duyệt đăng nhập: hàm này chạy trong luồng phục vụ trang
    web, chờ ở đây là treo cứng cả bảng điều khiển. Chưa có token dùng được thì báo
    để bấm nút "🔑 Đăng nhập YouTube" (youtube_login) — nút đó mới được mở trình
    duyệt, vì nó chạy ở luồng nền riêng.
    """
    yt, err = _yt_module()
    if err:
        return False, err
    # Giữ lại lời của get_credentials (token hết hạn / làm mới thất bại / thiếu
    # quyền) thay vì ném đi: nuốt mất thì mọi kiểu hỏng đều ra đúng một câu "chưa
    # đăng nhập", không biết là chưa đăng nhập bao giờ hay token vừa bị thu hồi.
    notes: list[str] = []
    try:
        creds = yt.get_credentials(lambda m, *a, **k: notes.append(str(m)),
                                   interactive=False)
    except Exception as e:
        return False, f"Không đọc được token YouTube: {e}"
    if creds is None:
        why = f" ({notes[-1]})" if notes else ""
        return False, (f"Chưa đăng nhập YouTube{why}. Bấm nút “🔑 Đăng nhập "
                       "YouTube” ở khối Đăng YouTube (hoặc mở app 'Đăng video "
                       "YouTube' bên GUI) để đăng nhập lại một lần.")
    return True, ""


def youtube_login(note, timeout: int = 300) -> tuple[dict | None, str]:
    """Đăng nhập YouTube: MỞ TRÌNH DUYỆT trên chính máy đang chạy server. → (kênh, lỗi).

    Gọi hàm này trong LUỒNG NỀN, đừng gọi thẳng từ handler: nó đứng chờ tới lúc
    người dùng bấm "Cho phép" xong (tối đa `timeout` giây).

    Mở trình duyệt được là vì server chỉ nghe 127.0.0.1 — người ngồi trước trang web
    cũng chính là người ngồi trước cái máy này, nên cửa sổ Google hiện ra đúng trước
    mặt họ. Còn token đã hết hạn/bị thu hồi thì không có cách nào lấy lại mà không
    qua trình duyệt.

    `note` nhận từng dòng tiến trình (truyền upload_runner.note để nó lên nhật ký
    hàng đợi đăng). Xong thì đọc luôn kênh: vừa có tên kênh để báo lại, vừa nạp
    kenh_video_cache.json cho việc xếp khung giờ đăng.
    """
    yt, err = _yt_module()
    if err:
        return None, err

    def _log(msg, *a, **k):         # chữ ký log của dang_video_youtube: log(text, level)
        note(str(msg))

    try:
        creds = yt.get_credentials(_log, login_timeout=timeout)
    except Exception as e:
        # So theo TÊN lớp thay vì isinstance: WSGITimeoutError kế thừa AttributeError
        # nên bắt bằng lớp cha sẽ nuốt nhầm lỗi lập trình thật, mà import lớp con vào
        # đây chỉ để so sánh thì lại kéo google_auth_oauthlib lên tận đầu module.
        if type(e).__name__ == "WSGITimeoutError":
            return None, (f"Chờ quá {timeout // 60} phút không thấy bấm Cho phép nên "
                          "đã đóng cửa sổ chờ. Bấm lại nút 🔑 khi sẵn sàng.")
        return None, f"{type(e).__name__}: {e}"
    if creds is None:               # interactive=True nên chỉ xảy ra nếu code đổi
        return None, "Không lấy được token đăng nhập."
    try:
        chan, _videos = yt.fetch_channel_videos(_log)
    except Exception as e:
        return None, f"Đã đăng nhập nhưng chưa đọc được kênh: {e}"
    return chan, ""


def refresh_channel() -> tuple[dict | None, str]:
    """Đọc lại kênh + video đã hẹn giờ (nạp cache cho việc xếp lịch đăng).

    → (thông tin kênh, lỗi). Gọi TRƯỚC khi xếp việc đăng, để biết đăng lên kênh nào
    và để khung giờ đăng (ô ⏰) không đè lên lịch sẵn có.
    """
    ok, err = upload_check()
    if not ok:
        return None, err
    try:
        import dang_video_youtube as yt
        chan, _videos = yt.fetch_channel_videos(lambda *a, **k: None)
        return chan, ""
    except Exception as e:
        return None, f"Không đọc được kênh YouTube: {e}"


def episodes_on_channel() -> set:
    """Số tập ĐÃ CÓ trên kênh (tách 'Số N' từ tiêu đề video trong cache).

    Chốt chặn đăng trùng cho tập đã đăng tay: tập đó không có youtube_upload.json
    nên chỉ nhìn file trong thư mục là không biết.
    """
    try:
        import dang_video_youtube as yt
        data = yt.load_video_cache()
        entry = data["channels"].get(data.get("current"))
        return yt.episode_numbers(entry["videos"]) if entry else set()
    except Exception:
        return set()


def upload_settings() -> dict:
    """Cài đặt đăng tự động (danh mục · chế độ · trẻ em · AI) — chung với bản GUI."""
    try:
        import dang_tap_youtube as up
        return up.load_settings()
    except Exception:
        return {}


def save_upload_settings(data: dict) -> dict:
    try:
        import dang_tap_youtube as up
        return up.save_settings(data)
    except Exception:
        return {}


# ── Cách đăng: "api" (Data API, hạn mức ~11 video/ngày) | "studio" (Chrome thật qua Playwright
# Extension: YouTube Studio + TikTok Studio, xem myvoice/TRINHDUYET). Lưu ở taogiong_pipeline.json.
UPLOAD_BACKENDS = {"api": "API YouTube (Data API)",
                   "studio": "Trình duyệt Chrome (YouTube Studio + TikTok Studio)"}


def upload_backend() -> str:
    b = str(load_pipeline().get("upload_backend") or "api").strip().lower()
    return b if b in UPLOAD_BACKENDS else "api"


def trinhduyet_status() -> dict:
    """{nền tảng: {"ok", "ly_do", "profile"}} của cấu hình đăng qua trình duyệt; lỗi nạp → {}."""
    try:
        import trinhduyet
        return trinhduyet.trang_thai()
    except Exception:
        return {}


def upload_choices() -> dict:
    """Danh sách lựa chọn cho form đăng: danh mục YouTube + các chế độ đăng."""
    try:
        import dang_tap_youtube as up
        import dang_video_youtube as yt
        return {"categories": [{"id": i, "label": lb} for lb, i in yt.CATEGORIES.items()],
                "privacy": [{"id": k, "label": v} for k, v in up.PRIVACY_LABELS.items()]}
    except Exception:
        return {"categories": [], "privacy": []}


def episodes_pending_upload() -> list[str]:
    """Tập đã dựng xong video + có SEO mà CHƯA đăng, và kênh cũng chưa có."""
    try:
        import dang_tap_youtube as up
    except Exception:
        return []
    on_channel = episodes_on_channel()
    out = []
    for folder in gui.episode_dirs():
        ep = gui.episode_of(folder.name)
        if (ep and up.find_video(folder) is not None
                and up.already_uploaded(folder) is None
                and int(ep) not in on_channel
                and seo_docx_valid(folder / "seoYoutube.docx")):
            out.append(ep)
    return out


def missing_episodes() -> dict:
    """Các số tập KÊNH CÒN THIẾU (đọc kenh_video_cache.json), chia làm hai nhóm:

      todo  — chưa có thư mục ở máy → cấp được cho link mới (làm bù thật sự).
      built — ĐÃ có thư mục (dựng xong rồi, chỉ chưa đăng) → không cấp cho link mới
              vì sẽ đụng thư mục đã có; việc cần làm với chúng là bấm ⑤ Đăng YouTube.

    Số tập lấy bằng cách đọc 'Số N' trong tiêu đề video trên kênh, nên chỉ mới tới
    lần đọc kênh gần nhất. Đọc kênh mặc định chỉ lấy 50 video mới nhất, và chỉ soát
    20 số gần nhất tính từ số tập lớn nhất — số cũ hơn nằm ngoài tầm nhìn nên không
    bị coi là thiếu — xem yt.find_missing_episodes / MISSING_CHECK_SPAN.
    """
    try:
        import dang_video_youtube as yt
        missing, lo, hi = yt.cached_missing_episodes()
    except Exception:
        return {"todo": [], "built": [], "lo": None, "hi": None}
    # Liệt kê thư mục tập MỘT lần rồi tra, thay vì dò lại cho từng số.
    have = {gui.episode_of(p.name) for p in gui.episode_dirs()}
    todo, built = [], []
    for n in missing:
        ep = str(n).zfill(2)
        (built if ep in have else todo).append(ep)
    return {"todo": todo, "built": built, "lo": lo, "hi": hi}


def next_publish_slot_text() -> str:
    """Khung giờ đăng trống kế tiếp, dạng 'dd/mm/YYYY HH:MM' (rỗng nếu chưa tính được)."""
    try:
        import dang_video_youtube as yt
        return f"{yt.next_publish_slot():%d/%m/%Y %H:%M}"
    except Exception:
        return ""


def python_exe() -> str:
    """Interpreter chạy các runner: ưu tiên venv của repo (nơi có torch/whisper)."""
    return str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable


def subprocess_env() -> dict:
    """Env cho runner: log tiếng Việt không vỡ, stdout không đệm (để stream)."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    # Snapshot the selection when queueing, including retries and SEO runners.
    # Mặc định extension (01/10/2026); Firefox chỉ khi người dùng chọn rõ.
    from gemini_backend import DEFAULT_BACKEND
    env["OMNI_GEMINI_BACKEND"] = load_pipeline().get("gemini_backend") or DEFAULT_BACKEND
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT), str(SCRIPTS_DIR), str(YOUTUBE_DIR), str(TRINHDUYET_DIR), env.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    return env
