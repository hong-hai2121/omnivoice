# -*- coding: utf-8 -*-
"""Dựng danh sách bước (Step) cho hàng đợi web myvideo.

Quy trình 4 bước, mỗi bước là một script CLI có sẵn trong myvideo/ — web chỉ
xếp lệnh vào hàng đợi, không import logic nặng nào:
  ① video_chamlai_srt.py  chậm video + SRT tiếng gốc (luôn kèm --no-dich: dịch là bước ②)
  ② dich_srt.py           SRT gốc → SRT Việt qua Gemini (Chrome Extension,
                          Firefox dự phòng — gemini_backend dùng chung myvoice);
                          ô 🤖 GPT CLI (gemini_backend = "cli", cùng ô chọn) →
                          --cli: codex exec, tài khoản ChatGPT, không cần trình duyệt
  ③ taogiong_srt.py       giọng OmniVoice (mặc định) hoặc VieNeu giọng dựng sẵn chạy CPU (khoá
                          engine, 11/11/2026) từng câu + xếp timeline chống đè; cài đặt giọng
                          (🎚 mẫu, tông, vang, thiếu niên, 🔆 sáng, 🔊 âm lượng dB)
                          cùng khoá với myvoice
  ④ video_gansub_cung.py  vẽ sub cứng + (tuỳ chọn) thay tiếng bằng audio đã xếp
                          — cả vẽ sub, che mờ lẫn thay tiếng đều bỏ được

Mọi đường dẫn suy ra từ MỘT gốc <output>/<tên>_x<tốc độ> (đúng quy ước đặt tên
của các script), nên xếp bước ②③④ vào hàng đợi TRƯỚC khi bước ① chạy xong
vẫn trỏ đúng file.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from .jobs import Step

BASE_DIR = Path(__file__).resolve().parent.parent       # myvideo/
REPO_ROOT = BASE_DIR.parent
VENV_PY = REPO_ROOT / "venv" / "Scripts" / "python.exe"
# Kho giọng: từ 24/10/2026 DÙNG CHUNG DANH SÁCH với myvoice (user soạn danh sách giọng
# mới ở đó; .prompt.pt / .sang<N>.prompt.pt bên đó dùng lại được vì cùng cách lưu); từ
# 04/11/2026 kho đó là myvoice/voice/giong_mau (giọng mẫu gom riêng, voice/ chỉ còn code).
# Kho cũ myvideo/voice vẫn đọc thêm để giọng đã chọn không mất; trùng tên thì myvoice
# thắng. CÀI ĐẶT (giọng đang chọn, ⭐) vẫn riêng trong web_settings.json của myvideo —
# chỉ dùng chung kho FILE.
VOICE_DIRS = (REPO_ROOT / "myvoice" / "voice" / "giong_mau", BASE_DIR / "voice")
VOICE_DIR = BASE_DIR / "voice"     # kho cũ — còn dùng làm chỗ cache nghe thử (_nghe_thu)
# Kho NHẠC NỀN: bỏ file mp3/wav vào đây là ô chọn ở khối ④ thấy ngay.
NHAC_DIR = BASE_DIR / "nhac"
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}

# Hồ sơ kênh (logo.png / khung.png / outro.mp4 nằm trong thư mục hồ sơ) — kenh_hoso đứng
# một mình, không kéo FastAPI hay GUI nào theo.
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
import kenh_hoso  # noqa: E402
from noi_luu import OUTPUT_DIR  # noqa: E402  # E:\Myvideo từ 16/12/2026, khai báo một chỗ
import doan  # noqa: E402       # video dài chia đoạn: nhận tên đoạn, đếm đoạn
# Ô cách dịch (extension / firefox / cli) DÙNG CHUNG với myvoice — đọc lúc xếp hàng đợi.
_MYVOICE_SCRIPTS = REPO_ROOT / "myvoice" / "scripts"
if str(_MYVOICE_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_MYVOICE_SCRIPTS))
import gemini_backend  # noqa: E402

ORDER = ["cham", "dich", "giong", "gan"]
# seo/thumb không nằm trong chuỗi ①→④ (ORDER) nhưng CÓ trong danh sách "còn
# thiếu" của nút ⏩ — giống bảng tập bên myvoice tính cả SEO + thumbnail.
NUM = {"cham": "①", "dich": "②", "giong": "③", "gan": "④",
       "seo": "📑", "thumb": "🖼",
       # 05/12/2026 — hai bản DỌC dẫn xuất sau bước ④ (xem _doc_bien_the): Short ≤2:50
       # cho YouTube Shorts · bản <1h cho TikTok/Facebook. Ký hiệu cũng là chữ đầu nhãn
       # bước → server._dang_buoc(base, tt, NUM[k]) nhận ra việc đang chạy/đã xếp.
       "short": "📱", "h1": "📲"}
# Bản dọc dẫn xuất: khoá → (đuôi file trong DONE/, mốc giây, khoá ô tick, khoá dòng kêu gọi).
# Short 170s = 2:50 (YouTube nhận Short khi DƯỚI 3 phút, sát mốc quá lệch vài frame là
# thành video thường — cùng số với myvoice/video_short.MAX_SECONDS). Bản dài 3300s = 55
# phút (TikTok web nhận tối đa 60 phút, chừa dư cho câu cuối + nhạc đệm).
DOC_BIEN_THE = {
    "short": ("_short.mp4", 170, "xuat_short", "cta_short"),
    "h1": ("_1h.mp4", 3300, "xuat_1h", "cta_1h"),
}
# Tiếng GỐC của video (ô chọn trên trang) — quyết định Whisper nhận diện tiếng gì
# ở bước ① và số chữ/dòng SRT. Bước ② KHÔNG cần biết: dich_srt.py tự đoán từ
# chính file SRT nó đọc — chạy lẻ bước ② cho video cũ vẫn đúng tiếng của nó.
TEN_LANG = {"zh": "Trung", "en": "Anh"}
LABELS = {
    "catgoc": "✂ Cắt video gốc thành đoạn",      # lối cắt gốc trước (06/12/2026, chia_goc.py)
    "ghep": "🧩 Ghép các đoạn → bản cả bài",     # chay_doan.py --chi-ghep
    "cham": "① Chậm video + SRT tiếng gốc",
    "dich": "② Dịch Gemini → SRT tiếng Việt",
    "giong": "③ Tạo giọng (OmniVoice) + xếp timeline",
    "gan": "④ Vẽ sub cứng + thay tiếng",
    "seo": "📑 Sinh SEO (Gemini)",
    "thumb": "🖼 Vẽ thumbnail",
    "short": "📱 Short dọc ≤2:50 (YouTube Shorts)",
    "h1": "📲 Bản dọc <1h (TikTok/Facebook)",
}

HINHDAN_DIR = BASE_DIR / "hinhdan"          # 🏷 mẫu hình dán che logo (hinhdan_thietke.py)
_XTAG = re.compile(r"_x\d+(?:\.\d+)?")
_DOAN_SO = re.compile(r"_d\d{2}(?=_x\d)")      # số đoạn "_d01" chen trước tag tốc độ (doan.py)

# ⬇ LINK BILIBILI dán thẳng vào ô Nguồn: xếp bước tải (video_taibilibili.py —
# nhờ app Bili23 Downloader tải bản chất lượng cao nhất qua MCP) TRƯỚC bước ①.
# File về Downloads/<mã BV>.mp4 — tên biết TRƯỚC khi tải nên mọi bước sau trỏ
# đúng đường dẫn như file local, xếp cả chuỗi vào hàng đợi một lần vẫn ổn.
_BILI_LINK_RE = re.compile(r"https?://(?:www\.)?(?:bilibili\.com|b23\.tv)/", re.I)
_BILI_ID_RE = re.compile(r"\b(BV[0-9A-Za-z]{10}|av\d+)\b")
TAIVE_DIR = Path.home() / "Downloads"      # cũng là thư mục nút 📂 Thêm từ máy mở sẵn


def la_link_bilibili(src: str) -> bool:
    return bool(_BILI_LINK_RE.match((src or "").strip()))


def ten_tai_bilibili(src: str) -> str:
    """Link → tên file local sẽ tải về (không đuôi): mã BV/av, hoặc đoạn cuối
    link rút gọn b23.tv (link đó không lộ mã BV, lấy mã rút gọn làm tên)."""
    m = _BILI_ID_RE.search(src or "")
    if m:
        return m.group(1)
    duoi = re.sub(r"[^0-9A-Za-z]+", "", src.rstrip("/").rsplit("/", 1)[-1].split("?")[0])
    return f"b23_{duoi[:24]}" if duoi else ""


def _python() -> str:
    return str(VENV_PY) if VENV_PY.exists() else sys.executable


def _env() -> dict:
    return {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}


def _audio_in(d: Path) -> list[str]:
    """Tên các file audio trong thư mục `d` (xếp theo tên, không phân biệt hoa thường)."""
    try:
        return sorted((p.name for p in d.iterdir()
                       if p.is_file() and p.suffix.lower() in AUDIO_EXTS),
                      key=str.lower)
    except OSError:
        return []


def list_voices() -> list[str]:
    """Giọng mẫu cho ô chọn của bước ③: danh sách myvoice/voice/giong_mau trước, rồi các
    file CHỈ có trong kho cũ myvideo/voice (trùng tên thì bỏ qua bản cũ)."""
    out: list[str] = []
    for d in VOICE_DIRS:
        out += [n for n in _audio_in(d) if n not in out]
    return out


def voice_path(ten: str) -> Path | None:
    """Đường dẫn file giọng `ten` (tên file trần) — tìm lần lượt trong VOICE_DIRS;
    không có → None. Chỉ nhận đúng tên file (chặn ../)."""
    if not ten or ten != Path(ten).name:
        return None
    for d in VOICE_DIRS:
        p = d / ten
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS:
            return p
    return None


def list_nhac() -> list[str]:
    """File nhạc nền trong myvideo/nhac — cho ô chọn 🎵 của bước ④."""
    try:
        return sorted((p.name for p in NHAC_DIR.iterdir()
                       if p.is_file() and p.suffix.lower() in AUDIO_EXTS),
                      key=str.lower)
    except OSError:
        return []


def tenchinh(name: str) -> str:
    """Tên video GỐC từ một tên bất kỳ: cắt tag _x… và mọi thứ sau nó, hạ chữ.

    "abc_x0.7", "abc_x0.7_vi_audio", "abc" → "abc". Dùng để nhận ra một video
    đã chạy tới đâu dù đang cầm file nguồn hay file kết quả, ở tốc độ nào."""
    tags = list(_XTAG.finditer(name))
    return (name[:tags[-1].start()] if tags else name).lower()


def ten_goc(base) -> str:
    """TÊN VIDEO (giữ hoa/thường) của một gốc trong output — thay cho `Path(base).name` cắt
    tag khi tên file không còn mang tên video (06/12/2026, doan.kieu_moi): kiểu mới lấy
    tên THƯ MỤC ("<tên>/video_x0.8" → "<tên>"; bản thử "<tên>/thu3p/video_thu3p_x0.8" →
    "<tên>_thu3p" — giữ đuôi thử y như tenchinh của kiểu cũ); kiểu cũ → tên gốc bỏ tag."""
    rel = _base_rel(Path(base)) if Path(str(base)).is_absolute() else str(base)
    return doan.ten_hienthi(rel)


def goc(base) -> str:
    """Khoá video viết thường của một gốc — thay cho `tenchinh(Path(base).name)`."""
    return ten_goc(base).lower()


def la_video_cham(name: str) -> bool:
    """Tên (không đuôi) kết thúc ĐÚNG bằng tag _x… → video ra lò từ bước ①.

    Chặt hơn is_base: "abc_x0.7" đúng, còn "abc_x0.7_sub" (video thành phẩm
    của bước ④) thì không — dán cái đó vào ô Nguồn là chạy nhầm."""
    tags = list(_XTAG.finditer(name))
    return bool(tags) and tags[-1].end() == len(name)


def _co_ket_qua_cu(goc_cu: Path) -> bool:
    """Gốc kiểu cũ (…/<tên>_x0.8) đã có video ① hay SRT chưa — không dùng with_suffix vì
    ".8" trong tag bị coi là đuôi file."""
    return any(Path(f"{goc_cu}{d}").is_file() for d in (".mp4", ".srt", "_words.json"))


def base_for(src: str, speed) -> Path:
    """Nguồn (file gốc HOẶC một file kết quả có _x…) → gốc tên trong output.

    MỖI VIDEO MỘT THƯ MỤC (như myvoice): video mới ra output/<tên>/<tên>_x0.7.*
    Kết quả CŨ dạng phẳng (file nằm thẳng trong output/) vẫn nhận ra được.
    Cắt theo tag _x… trên p.name (xem chú thích ở scan_rows về bẫy p.stem)."""
    name = Path(src).name
    tags = list(_XTAG.finditer(name))
    if not tags:                       # video gốc mới → thư mục riêng theo tên
        stem = Path(src).stem
        tag = f"_x{float(speed):g}"
        # 05/12/2026: clip thử <tên>_thu3p.mp4 → nằm TRONG thư mục của video: <tên>/thu3p/
        # 06/12/2026: file trong thư mục đặt tên kiểu mới (video_x0.8 / video_thu3p_x0.8 —
        # doan.TEN_PHIM); video đã có kết quả kiểu CŨ (<tên>_x0.8.mp4/.srt) thì giữ kiểu cũ
        # để chạy tiếp đúng bộ file đó.
        if stem.lower().endswith(doan.THU_DUOI[0]):
            goc_ten = stem[:-len(doan.THU_DUOI[0])]
            thu = OUTPUT_DIR / goc_ten / doan.THU_TEN
            cu = thu / f"{stem}{tag}"
            if _co_ket_qua_cu(cu):
                return cu
            return thu / f"{doan.TEN_PHIM}{doan.THU_DUOI[0]}{tag}"
        cu = OUTPUT_DIR / stem / f"{stem}{tag}"
        if _co_ket_qua_cu(cu):
            return cu
        return OUTPUT_DIR / stem / f"{doan.TEN_PHIM}{tag}"
    b = name[:tags[-1].end()]
    folder = name[:tags[-1].start()]
    # Dán ĐƯỜNG DẪN một file kết quả: giữ đúng thư mục file đó đang nằm.
    try:
        parent = Path(src).resolve().parent
        out = OUTPUT_DIR.resolve()
        if parent.parent == out:
            return OUTPUT_DIR / parent.name / b
        if parent.name == doan.THU_TEN and parent.parent.parent == out:   # <tên>/thu3p/…
            return OUTPUT_DIR / parent.parent.name / doan.THU_TEN / b
        if parent == out:
            return OUTPUT_DIR / b      # kết quả cũ dạng phẳng
    except OSError:
        pass
    # Chỉ gõ tên trần: ưu tiên thư mục con, không có thì coi là dạng phẳng cũ.
    d3 = doan.THU_DUOI[0]
    if folder.lower().endswith(d3) and (OUTPUT_DIR / folder[:-len(d3)] / doan.THU_TEN).is_dir():
        return OUTPUT_DIR / folder[:-len(d3)] / doan.THU_TEN / b
    if (OUTPUT_DIR / folder).is_dir():
        return OUTPUT_DIR / folder / b
    return OUTPUT_DIR / b


# ── Trạng thái từng video trong output ───────────────────────────────────────
def _flags(base: str) -> dict:
    B = str(OUTPUT_DIR / base)
    r = {
        "base": base,
        "video": os.path.isfile(f"{B}.mp4"),
        "srt": os.path.isfile(f"{B}.srt"),
        "vi": os.path.isfile(f"{B}_vi.srt"),
        # Bước ③ ra một CẶP (audio tổng + SRT đã xếp) — thiếu một nửa coi như chưa xong.
        "audio": os.path.isfile(f"{B}_vi_audio.wav")
                 and os.path.isfile(f"{B}_vi_sapxep.srt"),
        # 05/12/2026: thành phẩm nằm DONE/ (hoặc chỗ cũ) — doan.video_xong.
        "sub": doan.video_xong(B) is not None,
        # có timeline.json → bảng hiện nút 🎞 xem trang xếp audio kiểu CapCut
        "tl": os.path.isfile(f"{B}_vi_timeline.json"),
        # Khâu SAU DỰNG: SEO · thumbnail · biên nhận đã đăng YouTube/Facebook.
        "seo": os.path.isfile(f"{B}_seo.json"),
        "thumb": os.path.isfile(f"{B}_thumb.jpg") or os.path.isfile(f"{B}_thumb.png"),
        "yt": os.path.isfile(f"{B}_youtube_upload.json"),
        "fb": os.path.isfile(f"{B}_facebook_upload.json"),
        # 📱 Short dọc ≤2:50 · 📲 bản dọc <1h — nằm DONE/ cạnh _sub.mp4 (05/12/2026).
        "short": doan.video_xong(B, DOC_BIEN_THE["short"][0]) is not None,
        "h1": doan.video_xong(B, DOC_BIEN_THE["h1"][0]) is not None,
        # ✂ Video dài đã chia: số đoạn (0 = không chia) — bảng ghi chú, còn các
        # cờ trên vẫn tính theo bản GHÉP cả bài nên logic còn lại không đổi.
        "doan": len(doan.cac_doan(B)),
    }
    # 06/12/2026 — lối CẮT GỐC TRƯỚC (doan.la_chia_goc): bản cả bài chỉ có sau khi ghép, nên
    # bảng cần biết TỪNG ĐOẠN đã xong bước nào → r["doan_tt"] = [{k, cham, dich, giong, gan}],
    # r["doan_xong"] = {bước: số đoạn đã xong}, r["goc_dir"] = thư mục goc/ (nút 📋 Thư mục gốc).
    r = _flags_doan(B, r)
    return r


def _flags_doan(B: str, r: dict) -> dict:
    r["chia_goc"] = False
    r["doan_tt"], r["doan_xong"], r["goc_dir"] = [], {}, ""
    if not r["doan"] or not doan.la_chia_goc(B):
        return r
    r["chia_goc"] = True
    g = doan.goc_dir(B)
    r["goc_dir"] = str(g) if g.is_dir() else ""
    xong = {k: 0 for k in ORDER}
    so = (doan.doc_so(B) or {}).get("doan") or []
    for k, C in enumerate(doan.cac_doan(B), 1):
        d = {"k": k, "ten": C.name,
             "cham": os.path.isfile(f"{C}.mp4") and os.path.isfile(f"{C}.srt"),
             "dich": os.path.isfile(f"{C}_vi.srt"),
             "giong": os.path.isfile(f"{C}_vi_audio.wav") and os.path.isfile(f"{C}_vi_sapxep.srt"),
             "gan": os.path.isfile(f"{C}_sub.mp4")}
        for b in ORDER:
            xong[b] += int(d[b])
        d["ok"] = sum(int(d[b]) for b in ORDER)
        # 06/12/2026: bảng sổ xuống từng đoạn (user) — tên file gốc + độ dài đoạn gốc (phút) từ sổ.
        m = so[k - 1] if k - 1 < len(so) and isinstance(so[k - 1], dict) else {}
        d["goc"] = str(m.get("goc") or "")
        try:
            d["phut"] = max(0.0, (float(m["den_goc"]) - float(m["tu_goc"])) / 60) if "den_goc" in m else 0.0
        except (TypeError, ValueError):
            d["phut"] = 0.0
        r["doan_tt"].append(d)
    r["doan_xong"] = xong
    return r


def missing_steps(r: dict, thaytieng: bool, vesub: bool = True,
                  bien_the: tuple[str, ...] = ()) -> tuple[list[str], str]:
    """→ (các bước còn thiếu theo thứ tự chạy, lý do nếu KHÔNG chạy tiếp được).

    13/10/2026 — giống bảng tập bên myvoice: tính cả 📑 SEO và 🖼 thumbnail vào
    danh sách còn thiếu, và xếp việc cần Gemini/màn hình sáng (dịch, SEO) lên
    TRƯỚC việc GPU (giọng, video) như ⏩ hai lượt bên đó. Đăng YouTube/Facebook
    vẫn KHÔNG vào ⏩ — tự đăng có ô bật/tắt riêng (mặc định TẮT).
    `bien_the` = các bản dọc dẫn xuất đang BẬT ("short"/"h1") — thiếu file thì cũng
    tính là còn thiếu, xếp sau bước ④ (cùng đầu vào với ④)."""
    miss = []
    if not r["vi"]:
        miss.append("dich")
    if not r["seo"]:
        miss.append("seo")
    if not r["thumb"]:
        miss.append("thumb")
    if thaytieng and not r["audio"]:
        miss.append("giong")
    if not r["sub"]:
        miss.append("gan")
    miss += [k for k in bien_the if k in DOC_BIEN_THE and not r.get(k)]
    if not miss:
        return [], ""
    # Bước đầu chuỗi phải có sẵn đầu vào; các bước sau do bước trước sinh ra
    # (SEO cần _vi.srt — bước dịch đứng trước trong cùng chuỗi sinh ra nó).
    if "dich" in miss and not r["srt"]:
        return [], "thiếu SRT tiếng gốc — chạy lại bước ① từ file nguồn"
    if not r["video"]:
        # Thumbnail bắt khung hình từ video ① — thiếu video thì bước ④ (và các bản
        # dọc dẫn xuất) cũng chịu.
        miss = [k for k in miss if k not in ("thumb", "gan", *DOC_BIEN_THE)]
        if not miss:
            return [], "thiếu video _x….mp4 — chạy lại bước ① từ file nguồn"
    if not (vesub or thaytieng):
        miss = [k for k in miss if k not in ("gan", *DOC_BIEN_THE)]
        if not miss:
            return [], "đã bỏ cả vẽ sub lẫn thay tiếng — bước ④ không còn việc gì"
    return miss, ""


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def bien_the_bat(s: dict) -> tuple[str, ...]:
    """Các bản dọc dẫn xuất đang tick trên trang ("short", "h1") theo cài đặt `s`."""
    return tuple(k for k, (_h, _g, khoa, _c) in DOC_BIEN_THE.items() if s.get(khoa))


def scan_rows(thaytieng: bool = True, limit: int = 25,
              vesub: bool = True, bien_the: tuple[str, ...] = ()) -> list[dict]:
    """Mỗi gốc _x… trong output → một hàng: bước nào đã xong, còn thiếu gì.

    Gốc là ĐƯỜNG DẪN TƯƠNG ĐỐI so với output: video mới nằm thư mục riêng
    ("<tên>/<tên>_x0.7"), kết quả cũ dạng phẳng vẫn ra hàng ("<tên>_x0.7").
    `bien_the` → missing_steps (bản dọc dẫn xuất đang bật, xem bien_the_bat).
    """
    seen: dict[str, float] = {}
    co_goc: set[str] = set()        # gốc có ít nhất MỘT file không phải file đoạn

    def note(ten: str, thu_muc: str, mt: float) -> None:
        # File/thư mục của MỘT ĐOẠN ("<tên>_d01_x0.7…") không thành hàng riêng — nó
        # tính vào gốc CẢ BÀI ("<tên>_x0.7"). 24/11/2026: trước đây bỏ qua hẳn, nên
        # video dài chỉ còn sót file đoạn (bản ghép đã xoá) nằm vài GB trong output
        # mà bảng báo "chưa có video nào" — không có hàng nào để bấm 🗑.
        # 04/12/2026: slow_video ghi ra "~<tên>.mp4" rồi mới đổi tên — file tạm tính
        # vào gốc của nó (như file đoạn), không được sinh hàng ma "~<tên>_x0.7".
        ten = ten.lstrip("~")
        la_doan = bool(doan.DOAN_RE.search(ten))
        if la_doan:
            ten = doan.goc_cua_doan(ten)      # "<tên>_d01_x0.7…" / "doan01_x0.7…" → gốc cả bài
        # Lấy gốc từ tên đầy đủ chứ KHÔNG phải stem: thư mục "…_x0.7_vi_tts" bị
        # stem coi ".7_vi_tts" là đuôi file → cụt còn "…_x0", sinh gốc ma.
        # Cắt theo vị trí tag _x… thì có đuôi hay không cũng ra đúng gốc.
        tags = list(_XTAG.finditer(ten))
        if not tags:
            return
        b = thu_muc + ten[:tags[-1].end()]
        seen[b] = max(seen.get(b, 0.0), mt)
        if not la_doan:
            co_goc.add(b)

    try:
        entries = list(OUTPUT_DIR.iterdir())
    except OSError:
        return []
    for p in entries:
        if _XTAG.search(p.name):                   # kết quả cũ dạng phẳng
            note(p.name, "", _mtime(p))
        elif p.is_dir():                           # thư mục riêng của một video
            try:
                subs = list(p.iterdir())
            except OSError:
                continue
            done_moi = 0.0          # DONE/ có thành phẩm tên cố định (youtube.mp4…) → mtime mới nhất
            for c in subs:
                if c.is_dir() and c.name in (doan.DONE_TEN, doan.THU_TEN):
                    # 05/12/2026: DONE/ (thành phẩm) tính vào gốc của thư mục; thu3p/ (bản
                    # thử 3 phút) là gốc riêng "<tên>/thu3p/<tên>_thu3p_x0.8".
                    duoi = f"{p.name}/" if c.name == doan.DONE_TEN else f"{p.name}/{c.name}/"
                    try:
                        for f in c.iterdir():
                            if c.name == doan.DONE_TEN and f.name in doan.TEN_DONE.values():
                                done_moi = max(done_moi, _mtime(f))
                                continue
                            note(f.name, duoi, _mtime(f))
                    except OSError:
                        pass
                    continue
                note(c.name, f"{p.name}/", _mtime(c))
            # 06/12/2026: thư mục CHỈ CÒN DONE/youtube.mp4… (đồ trung gian đã dọn) vẫn phải ra
            # một hàng để ▶ Xem / 🗑 — gốc kiểu mới không ghi tốc độ trong tên file DONE nên
            # lấy gốc "video_x0" (cờ ④/📱/📲 đọc qua video_xong → ten_done, không cần tốc độ).
            if done_moi and not any(k.startswith(f"{p.name}/") and k.count("/") == 1 for k in seen):
                b = f"{p.name}/{doan.TEN_PHIM}_x0"
                seen[b] = done_moi
                co_goc.add(b)

    rows = []
    for b, _mt in sorted(seen.items(), key=lambda kv: kv[1], reverse=True)[:limit]:
        r = _flags(b)
        r["missing"], r["resume_err"] = missing_steps(r, thaytieng, vesub, bien_the)
        r["missing_label"] = "".join(NUM[k] for k in r["missing"])
        # Chỉ còn file từng đoạn, không còn file nào của bản cả bài (kể cả sổ đoạn).
        r["chi_doan"] = b not in co_goc
        # 06/12/2026: tên video cho người đọc + tốc độ — tên file kiểu mới không mang tên video.
        r["ten"] = ten_goc(b)
        m_toc = _XTAG.search(Path(b).name)
        r["toc"] = m_toc.group(0)[2:] if m_toc else ""
        rows.append(r)
    return rows


# ── Dựng Step cho hàng đợi ───────────────────────────────────────────────────
# server.py gắn hàm vào đây lúc khởi động: dựng xong bước ④ của một video thì
# gọi hook(base_tương_đối) để xếp việc TỰ ĐĂNG (nếu bật và đã có kênh). Đặt là
# biến module thay vì import server — steps không được kéo FastAPI vào.
after_build_hook = None


def _base_rel(base: Path) -> str:
    try:
        return base.relative_to(OUTPUT_DIR).as_posix()
    except ValueError:
        return base.as_posix()


def tat_dau_giay(s: dict) -> float:
    """🔇 Ô "tắt tiếng gốc N phút đầu" (khối ①, 08/12/2026) → số GIÂY theo video gốc gửi cho
    video_chamlai_srt.py --tat-dau; ô tắt / số hỏng / 0 → 0 (không gửi cờ)."""
    if not s.get("tat_dau"):
        return 0.0
    try:
        phut = float(str(s.get("tat_dau_phut") or "3").replace(",", "."))
    except ValueError:
        phut = 3.0
    return round(max(0.0, phut) * 60, 3)


def cat_dau_giay(s: dict) -> float:
    """✂ Ô "bỏ N giây đầu video gốc" (khối ①, 11/12/2026, cùng cấp với 🔇) → số GIÂY theo video
    gốc gửi cho video_chamlai_srt.py --cat-dau; ô tắt / số hỏng / 0 → 0 (không gửi cờ).
    Rác → 5 (mặc định user chốt); kẹp 0…600."""
    if not s.get("cat_dau"):
        return 0.0
    try:
        giay = float(str(s.get("cat_dau_giay") or "5").replace(",", "."))
    except ValueError:
        giay = 5.0
    return round(min(600.0, max(0.0, giay)), 3)


def toc_ghep(s: dict) -> str:
    """⏩ Tăng tốc TỪNG ĐOẠN đã dựng ④ xong trước khi ghép (06/12/2026, user: đoạn làm chậm 0,8,
    dịch + gắn sub xong thì tăng 1,15 rồi mới ghép thành bản chính; ô chỉnh ở ✂ Video dài).
    Trả "1.15" dạng chuỗi gọn, "" khi ≤ 1 (không tăng). Chỉ áp cho video CÓ chia đoạn."""
    try:
        x = float(str(s.get("ghep_tocdo") or "1").replace(",", "."))
    except ValueError:
        return ""
    return f"{min(2.0, x):g}" if x > 1.0 + 1e-6 else ""


def _boc_doan(B: str, key: str, argv: list[str], bo_qua_da_xong: bool, toc_doan: str = "") -> list[str]:
    """Bọc lệnh một bước ②③④ qua chay_doan.py: video đã chia đoạn (sổ _doan.json
    do bước ① ghi) thì chạy từng đoạn rồi ghép; chưa chia thì chạy y nguyên —
    nên lúc xếp hàng đợi KHÔNG cần biết video có bị chia hay không. `toc_doan`
    (bước ④) → chay_doan tự thêm --toc-do cho từng đoạn KHI video có chia."""
    return ([_python(), "-u", str(BASE_DIR / "chay_doan.py"), "--base", B, "--buoc", key]
            + (["--bo-qua-da-xong"] if bo_qua_da_xong else [])
            + (["--toc-doan", toc_doan] if toc_doan else []) + ["--"] + argv)


def _steps_for(keys: list[str], src: str, base: Path, s: dict,
               bo_qua_da_xong: bool = False, doan_k: tuple[int, int] | None = None) -> list[Step]:
    """doan_k = (k, N): dựng lệnh cho ĐOẠN k/N của lối cắt gốc trước (base là gốc đoạn
    "<tên>/doan01_x0.8", src là "<tên>/goc/doan01.mp4"): ① không --chia-doan (đoạn đã là
    đoạn), ②③④ KHÔNG bọc chay_doan (một đoạn không có sổ đoạn con; bọc là chay_doan dọn
    _sub.mp4 của đoạn vào DONE/ nhầm), ④ không gọi hook tự đăng (chỉ bản ghép mới đăng),
    nhãn thêm "· đoạn k/N" để cột ⏱ Trạng thái / dải đoạn ở bảng biết đang làm đoạn nào."""
    B = str(base)
    env = _env()
    steps = []
    for k in keys:
        label = LABELS[k]
        if k == "cham":
            lang = s.get("lang") or "zh"
            ten = TEN_LANG.get(lang, "Trung")
            label = f"① Chậm video + SRT tiếng {ten}"
            # Mỗi tiếng một ngưỡng dài dòng riêng nên trang lưu hai số khác nhau, đổi
            # ô ngôn ngữ không làm mất số của tiếng kia. "0" = không giới hạn (mặc
            # định tiếng Trung): gửi nguyên số 0, script hiểu là mỗi dòng một câu.
            n = str(s.get("maxchars_en") or "42") if lang == "en" else str(s["maxchars"])
            # --out-dir là THƯ MỤC RIÊNG của video (base.parent) — script tự tạo.
            argv = [_python(), "-u", str(BASE_DIR / "video_chamlai_srt.py"), src,
                    "--speed", str(s["speed"]), "--model", s["model"],
                    "--max-chars", n, "--hard-max", n, "--no-dich",
                    "--lang", lang, "--out-dir", str(base.parent)]
            # 06/12/2026: gốc kiểu mới → file đặt tên "video_x0.8…" (bản thử "video_thu3p_x0.8…")
            # thay cho tên file nguồn tiếng Trung; gốc kiểu cũ không gửi → script dùng tên nguồn.
            if doan.kieu_moi(base.name):
                argv += ["--ten", _XTAG.sub("", base.name)]
            # ✂ Video dài: chia đoạn ~N phút tại chỗ HẾT CÂU (bước ① tự quyết theo
            # thời lượng — ngắn hơn N+5 phút thì không chia). Xem doan.py.
            # Lối cắt gốc trước (06/12/2026): đoạn k/N KHÔNG chia đoạn con (_steps_goc đã
            # tắt chiadoan trong s_doan); video chưa đủ dài để cắt gốc vẫn chia theo lối cũ.
            if s.get("chiadoan", True) and not doan_k:
                argv += ["--chia-doan", str(s.get("chiadoan_phut") or "30")]
            if not s.get("ngucanh", True):
                argv.append("--khong-ngu-canh")
            if s.get("redoasr"):
                argv.append("--redo-asr")
            # 🔇 08/12/2026 (user): sau khi nhận diện xong, TẮT TIẾNG GỐC N phút đầu rồi mới
            # giảm tốc (nhạc hiệu / lời mở đầu không lọt vào bản thành phẩm). Giây theo video
            # GỐC; lối cắt gốc trước chỉ đoạn 1 mang quãng đầu phim nên chỉ đoạn 1 nhận cờ.
            giay = tat_dau_giay(s)
            if giay and (not doan_k or doan_k[0] == 1):
                argv += ["--tat-dau", f"{giay:g}"]
                label += f" · 🔇 tắt tiếng gốc {giay / 60:g}' đầu"
            # ✂ 11/12/2026 (user): BỎ N giây đầu video gốc trước khi làm video nền — cũng sau
            # nhận diện (Whisper nghe trọn, SRT dời lên), cùng cấp với 🔇; mặc định 5 s.
            # Lối cắt gốc trước: chỉ đoạn 1 có quãng đầu phim. Bản thử 3' đi qua ① nên cũng bị bỏ.
            giay_cat = cat_dau_giay(s)
            if giay_cat and (not doan_k or doan_k[0] == 1):
                argv += ["--cat-dau", f"{giay_cat:g}"]
                label += f" · ✂ bỏ {giay_cat:g}s đầu"
        elif k == "dich":
            argv = [_python(), "-u", str(BASE_DIR / "dich_srt.py"), f"{B}.srt",
                    "--batch-chars", str(s.get("batchchars", "1200"))]
            if not s.get("gopcau", True):
                argv.append("--giu-dong")
            if s.get("offline"):
                argv.append("--offline")
                label = "② Dịch offline opus-mt (nháp)"
            elif gemini_backend.saved_backend() == "gemini_cli":
                # ✨ Ô "Gemini CLI" (26/11/2026): cùng đường --cli, lệnh gọi là agy.
                argv.append("--gemini-cli")
                label = "② Dịch Gemini CLI (agy) → SRT tiếng Việt"
            elif gemini_backend.saved_backend() == "cli":
                # 🤖 Ô "GPT CLI" (lựa chọn thứ ba cạnh Extension/Firefox, dùng chung
                # myvoice): chốt lúc xếp hàng đợi → --cli, không cần Chrome/Firefox;
                # đề bài gửi lại trọn gói từng lô (xem dich_srt.cli_prompt).
                argv.append("--cli")
                label = "② Dịch GPT CLI (Codex) → SRT tiếng Việt"
        elif k == "giong":
            argv = [_python(), "-u", str(BASE_DIR / "taogiong_srt.py"), f"{B}_vi.srt"]
            # 11/11/2026: engine — khoá engine ("omni" mặc định | "vieneu" = phương án thứ 2,
            # VieNeu giọng dựng sẵn chạy CPU) + giong_vieneu. Chỉ thêm cờ khi chọn VieNeu để
            # lệnh mặc định (OmniVoice) y như trước; --voice vẫn gửi để đổi về omni là có giọng mẫu.
            if s.get("engine") == "vieneu":
                argv += ["--engine", "vieneu", "--giong-vieneu",
                         str(s.get("giong_vieneu") or "").strip() or "Ngọc Huyền"]
                label = "③ Tạo giọng (VieNeu, CPU) + xếp timeline"
            if s.get("voice"):
                argv += ["--voice", s["voice"]]
            # 🔆 Sáng giọng (khối ③ trang chính, khoá sanggiong, mặc định 0 từ 05/11/2026, "0" = tắt):
            # EQ giọng mẫu lúc dựng prompt + EQ audio tổng. Gửi luôn để script khỏi
            # đoán; đổi mức là script tự đọc lại toàn bộ câu (sổ _vanban.json).
            argv += ["--sang", str(s.get("sanggiong") or "0").strip()]
            # 🎵 Tông giọng + 🔔 tiếng vang + 🧒 thiếu niên — mang từ myvoice sang
            # 24/10/2026, cùng tên khoá bên đó; mặc định 0 = như cũ.
            argv += ["--pitch", str(s.get("pitch") or "0").strip(),
                     "--vang", str(s.get("vang_truong_do") or "0").strip(),
                     str(s.get("vang_cuong_do") or "0").strip(),
                     "--thieunien", str(s.get("thieu_nien") or "0").strip()]
            # 🔊 Âm lượng cơ bản (dB) — mang từ myvoice sang 09/11/2026 (khoá am_luong_db
            # cùng tên bên đó); cộng lên audio tổng ở bước cuối, 0 = giữ nguyên.
            argv += ["--am-luong", str(s.get("am_luong_db") or "0").strip()]
            if s.get("redotts"):
                argv.append("--redo-tts")
        elif k == "seo":
            # Trong chuỗi ⏩: SEO đứng ngay sau dịch (cùng cần Gemini/màn hình
            # sáng), script tự bỏ qua video đã có SEO nên chạy lại vô hại.
            argv = [_python(), "-u", str(BASE_DIR / "seo_video.py"),
                    "--base", _base_rel(base)]
            # SEO hỏng (Gemini treo…) không được kéo đổ giọng/video/bản dọc phía sau.
            extra_seo = {"continue_on_fail": True}
        elif k == "thumb":
            argv = [_python(), "-u", str(BASE_DIR / "thumbnail_video.py"),
                    "--base", _base_rel(base)]
        elif k in DOC_BIEN_THE:                 # 📱 short · 📲 h1 (bản dọc dẫn xuất)
            argv = _doc_bien_the(k, src, base, s)
        else:                                   # gan
            # Ba việc của bước ④ bỏ được từng cái: vẽ sub · che mờ sub gốc ·
            # thay tiếng. Bỏ cả vẽ sub lẫn che mờ thì script giữ nguyên hình
            # (-c:v copy), chỉ ghép lại tiếng.
            ve_sub = bool(s.get("vesub", True))
            thay = bool(s.get("thaytieng", True))
            argv = [_python(), "-u", str(BASE_DIR / "video_gansub_cung.py"), f"{B}.mp4",
                    "--max-chars", str(s.get("subchars", "50")),
                    "--dong", str(s.get("subdong") or "2"),
                    "--kieu", s.get("kieusub") or "hopbo"]
            # Font · màu chữ · màu viền · cỡ chữ: chỉ gửi ô nào có đặt — bỏ trống
            # là giữ đúng của kiểu.
            from . import chinhtruoc as ct
            khoa_ct = goc(base).replace(ct.THU_DUOI, "")
            # 🔍 Cỡ chữ RIÊNG của video (khung 🎛, 13/12/2026 — to nhỏ theo độ dày dải che)
            # đè subcochu chung.
            cochu_video = ct.cochu(khoa_ct)
            for co, ten in (("subfont", "--font"), ("submau", "--mau"),
                            ("submauvien", "--mau-vien"), ("subcochu", "--cochu")):
                if co == "subcochu" and cochu_video is not None:
                    argv += [ten, str(cochu_video)]
                elif s.get(co):
                    argv += [ten, str(s[co])]
            # ↕ Vị trí chữ: số RIÊNG của video này (khung 🎛 Chỉnh trước, 03/12/2026)
            # đè số chung của khối ④ (subvitri); cả hai trống = tự đặt theo dải che.
            # chay_doan chuyển nguyên cờ xuống từng đoạn → video dài cùng một vị trí.
            vitri_video = ct.vitri(khoa_ct)
            if vitri_video is not None:
                argv += ["--vitri", str(vitri_video)]
            elif s.get("subvitri"):
                argv += ["--vitri", str(s["subvitri"])]
            # ↔ Lật ngang (06/12/2026, ô ở khung 🎛 Chỉnh trước / khối ④): hflip trước che mờ + phóng.
            if s.get("lat"):
                argv.append("--lat")
            # Phóng to video nền: 0/rỗng = giữ nguyên, khỏi gửi cờ.
            if str(s.get("zoom") or "").strip() not in ("", "0"):
                argv += ["--zoom", str(s["zoom"])]
                # ↕ Vị trí dọc (thanh kéo ở khung 🎛 Chỉnh trước): chỉ có nghĩa khi có
                # phóng. Viết liền "--zoom-y=-40" — số âm đứng riêng dễ bị đọc thành cờ.
                if str(s.get("zoom_y") or "").strip() not in ("", "0"):
                    argv.append(f"--zoom-y={str(s['zoom_y']).strip()}")
            # 🎵 Nhạc nền nhỏ dưới tiếng chính — chọn ở khối ④, mặc định tắt.
            if s.get("nhacnen"):
                nf = NHAC_DIR / s["nhacnen"]
                if nf.is_file():
                    argv += ["--nhac", str(nf),
                             "--nhac-db", str(s.get("nhacnen_db") or "-18")]
            # 🔉 Tiếng gốc (thanh kéo kiểu CapCut): ô rỗng = như cũ (thay tiếng
            # → tắt hẳn, giữ tiếng gốc → nguyên mức); có số = mức dB của tiếng
            # gốc (thay tiếng thì trộn nhỏ dưới giọng đọc, kiểu thuyết minh).
            # gocnorm: chuẩn hoá tiếng gốc về -23 LUFS (EBU R128) trước.
            if str(s.get("gocdb") or "").strip():
                argv += ["--goc-db", str(s["gocdb"]).strip()]
            if s.get("gocnorm"):
                argv.append("--goc-norm")
            # 🗣 Giọng đọc (kênh thứ hai của tab 🔊, độc lập với tiếng gốc): ttsdb = chỉnh
            # thêm dB ("0" = như cũ). Chỉ có nghĩa khi thay tiếng — không có --audio thì
            # script tự bỏ qua. (Chuẩn hoá −14 LUFS giọng đọc gỡ hẳn 10/11/2026.)
            if str(s.get("ttsdb") or "").strip() not in ("", "0"):
                argv += ["--tts-db", str(s["ttsdb"]).strip()]
            # 🏷 Logo / khung viền / outro theo HỒ SƠ KÊNH đang chọn — chỉ gửi
            # khi ô bật VÀ file có thật trong myvideo/kenh/<tên>/ (thiếu file thì
            # thôi, không làm hỏng lượt dựng; script cũng tự bỏ qua nếu file biến
            # mất sau). Khung bản dọc (khung_doc.png) script tự lấy khi --khung doc.
            if s.get("logo_kenh") or s.get("khung_kenh") or s.get("outro_kenh"):
                kenh = kenh_hoso.hien_tai()
                if kenh:
                    # Hồ sơ có thể chứa nhiều "logo*.png" (hai mascot…) — lấy cái
                    # chọn trên web (logo_file); không có thì logo.png / cái đầu.
                    lg = kenh_hoso.logo_path(kenh, s.get("logo_file") or "")
                    kv = kenh_hoso.thu_muc(kenh) / "khung.png"
                    ot = kenh_hoso.thu_muc(kenh) / "outro.mp4"
                    if s.get("logo_kenh") and lg and lg.is_file():
                        argv += ["--logo", str(lg)]
                        # 🏷 Vị trí + cỡ logo kéo thả ở khung 🎛 (07/12/2026): bản RIÊNG của
                        # video → bản CHUNG (logo_vitri) → không gửi = góc phải trên như cũ.
                        # % khung thành phẩm nên bản dọc / từng đoạn dùng chung một cờ.
                        lv = ct.logo_ap(khoa_ct, s.get("logo_vitri"))
                        if lv:
                            argv += ["--logo-vitri", f"{lv['x']:g}:{lv['y']:g}:{lv['w']:g}"]
                    if s.get("khung_kenh") and kv.is_file():
                        argv += ["--khung-vien", str(kv)]
                    if s.get("outro_kenh") and ot.is_file():
                        argv += ["--outro", str(ot)]
            # ⚠️ Dòng lưu ý góc trái trên (chữ trắng nét mảnh): mỗi dòng có chữ
            # là một cờ --luuy; ô tick tắt hoặc cả hai dòng trống thì không gửi.
            if s.get("luuy"):
                for dong in (s.get("luuy1"), s.get("luuy2")):
                    if str(dong or "").strip():
                        argv += ["--luuy", str(dong).strip()]
            # 🏷 Hình dán che logo (06/12/2026): bản ghi RIÊNG của video (khung 🎛) → không có thì
            # hình dán CHUNG trong cài đặt (ô "dùng cho mọi video") → không có thì thôi. File PNG
            # phải còn trong myvideo/hinhdan/. chay_doan chuyển nguyên cờ xuống từng đoạn.
            hd = ct.hinhdan_ap(khoa_ct, s.get("hinhdan_chung"))
            if hd and (HINHDAN_DIR / hd["mau"]).is_file():
                argv += ["--hinhdan", f"{HINHDAN_DIR / hd['mau']}:{hd['x']}:{hd['y']}:{hd['w']}"]
            if s.get("chesub", True):
                # 🎛 Chỉnh trước / trang 🫥 đã kéo tay dải che cho video này → gửi
                # thẳng --vung (theo pixel; chay_doan chuyển nguyên cờ xuống từng
                # đoạn của video dài). Chưa chỉnh thì để script tự dò như cũ.
                vt = ct.vung(khoa_ct)
                if vt:
                    # Lớp che hẹp hơn bề ngang → thêm mép trái:phải (y0:y1:x0:x1).
                    ng = ct.ngang(vt)
                    argv += ["--vung", f"{vt['y0']}:{vt['y1']}"
                                       + (f":{ng[0]}:{ng[1]}" if ng else "")]
                else:
                    argv.append("--che-sub-goc")
                # 🔒 Che suốt video (13/12/2026, user: "lúc mở lúc tắt, muốn luôn mở làm mặc
                # định"): bước ④ mặc định tắt che ở khe im tiếng gốc > 1 s; --che-khe 0 = che liền.
                if s.get("che_luon", True):
                    argv += ["--che-khe", "0"]
            if thay:
                argv += ["--audio", f"{B}_vi_audio.wav"]
            if ve_sub:
                # Thay tiếng thì vẽ bản ĐÃ XẾP (khớp giọng đọc), giữ tiếng gốc
                # thì vẽ bản _vi.srt (khớp mốc giờ gốc).
                argv += ["--srt", f"{B}_vi_sapxep.srt" if thay else f"{B}_vi.srt"]
            label = ("④ Vẽ sub cứng + thay tiếng" if (ve_sub and thay) else
                     "④ Vẽ sub cứng (giữ tiếng gốc)" if ve_sub else
                     "④ Thay tiếng, không vẽ sub" if thay else
                     "④ Chỉ che mờ sub gốc")
            if s.get("cpu"):
                argv.append("--cpu")
        if k == "gan" and doan_k and toc_ghep(s):
            # ⏩ Đoạn của lối cắt gốc trước: tăng tốc ngay trong ④ của đoạn, 🧩 ghép chỉ nối.
            argv += ["--toc-do", toc_ghep(s)]
        if k in ("dich", "giong", "gan") and not doan_k:
            # Bọc qua chay_doan.py (xem _boc_doan): ⏩ bỏ qua đoạn đã xong, nút
            # bấm tay chạy lại mọi đoạn. Bước dọc phía dưới nối thêm --khung doc
            # vào đuôi → rơi đúng vào lệnh bên trong, chay_doan tự hiểu là bản dọc.
            # Lối chia sau ①: --toc-doan để chay_doan tăng tốc từng đoạn ④ khi video có chia.
            argv = _boc_doan(B, k, argv, bo_qua_da_xong, toc_ghep(s) if k == "gan" else "")
        extra = {}
        if k == "seo":
            extra.update(extra_seo)
        if doan_k:
            label = f"{label} · đoạn {doan_k[0]}/{doan_k[1]}"
        if k == "gan" and after_build_hook is not None and not doan_k:
            # Xong bước ④ = video thành phẩm → cho server cơ hội xếp việc tự
            # đăng. Hook tự kiểm ô bật/tắt + kênh đã có chưa, ở đây chỉ báo.
            extra["on_success"] = (lambda rb=_base_rel(base): after_build_hook(rb))
        steps.append(Step(label=label, argv=argv, cwd=str(REPO_ROOT), env=env, **extra))
        if k == "gan" and s.get("xuatdoc"):
            # 📱 Bản DỌC 9:16 kèm theo — cùng bộ tuỳ chọn, chỉ thêm --khung doc
            # (script tự đặt tên <B>_doc.mp4 và soạn chữ theo khung 1080×1920).
            steps.append(Step(label="④ 📱 Bản dọc 9:16 (TikTok/Shorts)",
                              argv=argv + ["--khung", "doc"],
                              cwd=str(REPO_ROOT), env=env))
    return steps


# ── Lối CẮT GỐC TRƯỚC (06/12/2026 — xem doan.py đầu mục GOC_TEN, chia_goc.py) ────────
def _ket_qua_doan(C: Path, k: str) -> bool:
    """Đoạn C đã có kết quả bước k chưa (cùng luật với chay_doan._ket_qua)."""
    if k == "cham":
        return os.path.isfile(f"{C}.mp4") and os.path.isfile(f"{C}.srt")
    if k == "dich":
        return os.path.isfile(f"{C}_vi.srt")
    if k == "giong":
        return os.path.isfile(f"{C}_vi_audio.wav") and os.path.isfile(f"{C}_vi_sapxep.srt")
    return os.path.isfile(f"{C}_sub.mp4")


def so_doan_goc(src: str, base: Path, s: dict) -> int:
    """Lối cắt gốc trước áp dụng cho video này không? → số đoạn N (0 = không: ô tắt, video
    ngắn, hay gốc kiểu cũ). Đã có sổ chia_goc thì theo sổ (kể cả khi ô đã tắt — video đang
    làm dở theo lối này phải làm nốt); chưa có thì đo thời lượng nguồn (ffprobe, nhanh) và
    đếm theo doan.ke_hoach_goc — cùng công thức chia_goc.py dùng lúc cắt nên ra cùng N."""
    B = str(base)
    if doan.la_chia_goc(B):
        return len(doan.cac_doan(B))
    if not s.get("chia_goc", True) or not doan.kieu_moi(base.name) or doan.la_thu(B):
        return 0
    if not src or not os.path.isfile(src) or la_link_bilibili(src):
        return 0
    tong = doan.thoi_luong(src)
    if tong <= 0:
        return 0
    n = len(doan.ke_hoach_goc(tong, float(s.get("chia_goc_phut") or 60)))
    return n if n >= 2 else 0


def _steps_goc(keys: list[str], src: str, base: Path, s: dict, n: int,
               bo_qua_da_xong: bool = True) -> list[Step]:
    """Chuỗi việc cho video dài theo lối cắt gốc trước, N đoạn:
         ✂ cắt gốc (khi chưa đủ N file goc/ hay chưa có sổ)
         → đoạn 1: ①②③④ → đoạn 2: ①②③④ → … (mỗi đoạn làm TRỌN rồi mới sang đoạn kế)
         → 🧩 ghép bản cả bài → 📑 SEO / 🖼 thumb / 📱📲 bản dọc (trên bản ghép, như thường).
    keys = các bước muốn chạy (tập con của ORDER + seo/thumb/bản dọc). bo_qua_da_xong: đoạn đã
    có kết quả bước đó thì không xếp lại (▶ Chạy / ⏩); nút ②③④ bấm tay (single) đặt False."""
    B = str(base)
    buoc_doan = [k for k in ORDER if k in keys]
    sau = [k for k in keys if k not in ORDER]
    tag = f"_x{float(s['speed']):g}"
    ten_goc_bai = _XTAG.sub("", base.name)             # "video"
    g = doan.goc_dir(B)
    steps: list[Step] = []
    # Lệnh ① của đoạn cần file goc/doanNN.mp4 — chưa có đủ thì xếp bước cắt trước.
    goc_mp4 = [g / f"{doan.TEN_DOAN}{k:02d}.mp4" for k in range(1, n + 1)]
    can_cat = (not doan.la_chia_goc(B) or not all(p.is_file() for p in goc_mp4))
    if can_cat and ("cham" in buoc_doan or not doan.la_chia_goc(B)):
        if not src or not os.path.isfile(src):
            raise FileNotFoundError(src or "(trống)")
        steps.append(Step(
            label=f"{LABELS['catgoc']} ({n} đoạn ~{float(s.get('chia_goc_phut') or 60):g} phút)",
            argv=[_python(), "-u", str(BASE_DIR / "chia_goc.py"), src,
                  "--out-dir", str(base.parent), "--phut", str(s.get("chia_goc_phut") or 60),
                  "--speed", str(s["speed"]), "--lang", s.get("lang") or "zh", "--ten", ten_goc_bai],
            cwd=str(REPO_ROOT), env=_env()))
    # Cài đặt cho từng đoạn: không chia đoạn con.
    s_doan = dict(s, chiadoan=False, chia_goc=False)
    for k in range(1, n + 1):
        C = base.parent / doan.ten_doan(ten_goc_bai, k, tag)
        for b in buoc_doan:
            if bo_qua_da_xong and _ket_qua_doan(C, b):
                continue
            steps += _steps_for([b], str(goc_mp4[k - 1]), C, s_doan, doan_k=(k, n))
    if buoc_doan:
        # Ghép đúng các bước vừa chạy (chuỗi chỉ ① hay ①② cũng ghép được, không đòi ③④).
        steps.append(Step(label=f"{LABELS['ghep']} ({n} đoạn)",
                          argv=[_python(), "-u", str(BASE_DIR / "chay_doan.py"), "--base", B,
                                "--buoc", ",".join(buoc_doan), "--chi-ghep"],
                          cwd=str(REPO_ROOT), env=_env()))
        if "gan" in buoc_doan and after_build_hook is not None:
            steps[-1].on_success = (lambda rb=_base_rel(base): after_build_hook(rb))
    if sau:
        steps += _steps_for(sau, src, base, s, bo_qua_da_xong=bo_qua_da_xong)
    return steps


def _doc_bien_the(k: str, src: str, base: Path, s: dict) -> list[str]:
    """Lệnh dựng bản DỌC dẫn xuất `k` ("short" ≤2:50 cho YouTube Shorts · "h1" <1h cho
    TikTok/Facebook — 05/12/2026, user chốt: cả hai lấy TỪ ĐẦU phim, dọc 9:16, dải video
    phóng to như bản dọc myvoice, dòng kêu gọi ở đáy).

    Dựng bằng ĐÚNG lệnh bước ④ của video này (cùng kiểu sub, che mờ, logo, khung dọc,
    dòng lưu ý, nhạc, âm lượng…) nhưng:
      • trên bản GHÉP cả bài (<B>.mp4 + <B>_vi_audio.wav + <B>_vi_sapxep.srt) — KHÔNG
        bọc chay_doan: ghép từng đoạn rồi cắt là thừa, video_gansub_cung chỉ đọc tới
        mốc --den nên phim 2 giờ cũng không phải encode cả bài;
      • --khung doc + --doc-phong (ô "phóng dải video dọc", % — 115 mặc định) + --den
        (cắt ở cuối câu) + --seo-json (tiêu đề SEO in TO trên dải) + --cta (chữ dưới dải:
        "đậm / nhỏ") + --out <B><đuôi> + --vao-done (vào DONE/ cạnh _sub.mp4);
      • bỏ --vitri (vị trí chữ chung của khung ngang — script tự hạ chữ xuống dưới dải
        video đã phóng) và --outro (outro 16:9 nối vào bản dọc sẽ méo)."""
    hau, den, _khoa, cta_khoa = DOC_BIEN_THE[k]
    goc = _steps_for(["gan"], src, base, s)[0].argv
    if "--" in goc:                     # vỏ chay_doan: [..., "--", <lệnh bước ④>]
        goc = goc[goc.index("--") + 1:]
    argv, bo = [], False
    for a in goc:
        if bo:
            bo = False
            continue
        if a in ("--vitri", "--outro", "--toc-do"):   # --toc-do: bản dọc có tốc độ riêng (doc_tocdo)
            bo = True
            continue
        argv.append(a)
    argv += ["--khung", "doc", "--out", f"{base}{hau}", "--den", str(den),
             "--doc-phong", str(s.get("docphong") or "115").strip() or "115", "--vao-done",
             "--seo-json", f"{base}_seo.json",
             "--toc-do", str(s.get("doc_tocdo") or "1").strip() or "1"]
    cta = str(s.get(cta_khoa) or "").strip()
    if cta:
        argv += ["--cta", cta]
    return argv


def chain_keys(start: str, s: dict) -> list[str]:
    """Bấm nút bước nào thì chạy từ bước đó; các ô ⛓ quyết định nối tiếp bao xa.
    Chuỗi chạm tới bước ④ thì nối thêm các bản dọc dẫn xuất đang tick (📱 Short, 📲 <1h)."""
    keys = [start]
    nxt = {"cham": "auto2", "dich": "auto3", "giong": "auto4"}
    k = start
    while k in nxt and s.get(nxt[k]):
        k = ORDER[ORDER.index(k) + 1]
        keys.append(k)
    if "gan" in keys:
        bt = list(bien_the_bat(s))
        if bt and "seo" not in keys:
            # Bản dọc in "<tiêu đề SEO> | kênh" dưới dải video → 📑 SEO phải đi trước
            # (script bỏ qua video đã có SEO; lỗi SEO không chặn bản dọc: continue_on_fail).
            keys.append("seo")
        keys += bt
    return keys


def _check_input(start: str, B: str, s: dict) -> str:
    """Đầu vào của BƯỚC ĐẦU chuỗi phải có sẵn (các bước sau do chuỗi sinh ra)."""
    name = Path(B).name
    if start == "dich" and not os.path.isfile(f"{B}.srt"):
        return f"Chưa có {name}.srt — chạy bước ① trước."
    if start == "giong" and not os.path.isfile(f"{B}_vi.srt"):
        return f"Chưa có {name}_vi.srt — chạy bước ② trước."
    if start in ("gan", *DOC_BIEN_THE):     # bản dọc dẫn xuất cùng đầu vào với ④
        if not os.path.isfile(f"{B}.mp4"):
            return f"Chưa có {name}.mp4 — chạy bước ① trước."
        ve_sub, thay = bool(s.get("vesub", True)), bool(s.get("thaytieng", True))
        # Chỉ chỉnh TIẾNG GỐC (thanh 🔉 / 📏 -23 LUFS) cũng là việc hợp lệ
        # của bước ④ — không bắt phải vẽ sub hay thay tiếng.
        chinh_goc = bool(str(s.get("gocdb") or "").strip()) or bool(s.get("gocnorm"))
        if not ve_sub and not thay and not chinh_goc:
            return ("Bước ④ không còn việc gì: đã bỏ cả vẽ sub lẫn thay tiếng "
                    "(tick lại một trong hai, hoặc chỉnh 🔉 tiếng gốc).")
        if thay:
            # Không vẽ sub thì chỉ cần file audio, khỏi đòi bản SRT đã xếp.
            can = [f"{B}_vi_audio.wav"] + ([f"{B}_vi_sapxep.srt"] if ve_sub else [])
            for f in can:
                if not os.path.isfile(f):
                    return f"Chưa có {Path(f).name} — chạy bước ③ trước (hoặc bỏ tick thay tiếng)."
        elif not os.path.isfile(f"{B}_vi.srt"):
            return f"Chưa có {name}_vi.srt — chạy bước ② trước."
    return ""


def build(start: str, src: str, s: dict) -> tuple[str, list[Step], str]:
    """Từ form chính: → (tiêu đề việc, các bước, lỗi — khác rỗng là chưa chạy được)."""
    src = (src or "").strip().strip('"')
    # Ô Nguồn là LINK BILIBILI → thêm bước ⬇ tải lên đầu rồi coi file sẽ về
    # (Downloads/<mã BV>.mp4) như nguồn local; các kiểm tra isfile bên dưới bỏ
    # qua vì file CHỈ có sau khi bước ⬇ chạy xong.
    buoc_tai: list[Step] = []
    if la_link_bilibili(src):
        if start not in ("cham", "tatca", "thu60", "thu3p", "tai"):
            return "", [], ("Link Bilibili chỉ chạy được từ bước ① (nút ▶/🧪/①/⬇) — "
                            "các bước sau cần file đã tải sẵn.")
        ten = ten_tai_bilibili(src)
        if not ten:
            return "", [], f"Không nhận ra mã video trong link: {src}"
        dich = TAIVE_DIR / f"{ten}.mp4"
        buoc_tai = [Step(label="⬇ Tải video Bilibili (Bili23 — bản cao nhất)",
                         argv=[_python(), "-u",
                               str(BASE_DIR / "video_taibilibili.py"), src,
                               "--out", str(dich)],
                         cwd=str(REPO_ROOT), env=_env())]
        # ⬇ CHỈ TẢI VỀ: dán cả danh sách link rồi bấm MỘT nút — mỗi link một
        # việc riêng (một link hỏng không chặn các link sau), hàng đợi một
        # worker nên tải LẦN LƯỢT; KHÔNG chạy ①→④, file nằm sẵn ở Downloads
        # để lúc rảnh 📂 Thêm từ máy chạy quy trình. Tiêu đề thật của video
        # nằm trên dòng 🎬 trong nhật ký (tên file là mã BV cho khỏi đổi).
        if start == "tai":
            return f"🔗 {ten} — ⬇ chỉ tải về Downloads", buoc_tai, ""
        src = str(dich)
    elif start == "tai":
        return "", [], ("⬇ Chỉ tải về chỉ nhận LINK Bilibili — dòng này không phải "
                        f"link: {src or '(trống)'}")
    if start == "thu3p":
        # 🎛 CHỈNH TRƯỚC — chạy thử 3 PHÚT ĐẦU: cắt rồi chạy TRỌN ① chậm + SRT → ②
        # dịch → ③ giọng → ④ dựng (sub chữ + che mờ + phóng + trộn tiếng). Trước
        # 03/12/2026 bỏ ④ (khung mô phỏng che/phóng/âm lượng bằng CSS + Web Audio),
        # user: "video 3p không có sub text, không được áp dụng các chức năng đã
        # chỉnh" → dựng thật để xem đúng cái sẽ ra; khung mở bản _sub.mp4 và tắt
        # mô phỏng. Tên clip <tên>_thu3p.mp4 do chinhtruoc.py định — server tìm
        # lại kết quả theo đúng tên đó.
        if not src or (not buoc_tai and not os.path.isfile(src)):
            return "", [], f"Không thấy file nguồn: {src or '(trống)'}"
        from . import chinhtruoc as ct
        # 05/12/2026: clip + kết quả thử nằm TRONG thư mục của video: <tên>/thu3p/
        clip = OUTPUT_DIR / Path(src).stem / doan.THU_TEN / f"{Path(src).stem}{ct.THU_DUOI}.mp4"
        base = base_for(str(clip), s["speed"])
        # Khung 🎛 Chỉnh trước đã cắt sẵn clip gốc 3 phút lúc user chọn video (và có
        # thể đang phát nó) → dùng lại, KHÔNG cắt đè lần hai. Chỉ cắt khi chưa có
        # clip (link vừa tải về, file nguồn đã đổi…).
        if not buoc_tai and ct.clip_con_dung(Path(src), clip):
            cut = []
        else:
            clip.parent.mkdir(parents=True, exist_ok=True)    # ffmpeg không tự tạo thư mục
            cut = [Step(label=f"✂ Cắt {ct.THU_GIAY // 60} phút đầu", argv=ct.lenh_cat(src, clip),
                        cwd=str(REPO_ROOT), env=_env())]
        steps = buoc_tai + cut + _steps_for(ORDER, str(clip), base, s)
        # Tiêu đề ghi cả TỐC ĐỘ (×0.7): mỗi tốc độ một bản thử riêng, khung chỉnh trước
        # dò việc đang chạy theo đúng tốc độ nó đang xem (server._ct_muc: viec_thu).
        return (f"{Path(src).name} — 🧪 thử {ct.THU_GIAY // 60} phút "
                f"×{float(s['speed']):g} ①②③④"), steps, ""
    if start == "thu60":
        # 🧪 BẢN NHÁP: cắt 60 giây rồi chạy TRỌN 4 bước (bỏ qua các ô ⛓) —
        # duyệt giọng/kiểu sub/vùng che trước khi tốn nửa tiếng cho cả bài.
        # Ô "từ phút thứ…" dời khúc cắt vào giữa bài: 60s ĐẦU thường là intro
        # nhạc hiệu, không đại diện cho giọng đọc lẫn vùng sub của cả video.
        if not src or (not buoc_tai and not os.path.isfile(src)):
            return "", [], f"Không thấy file nguồn: {src or '(trống)'}"
        try:
            tu_phut = max(0.0, float(str(s.get("thu60_tu") or "0").replace(",", ".")))
        except ValueError:
            tu_phut = 0.0
        clip = OUTPUT_DIR / f"{Path(src).stem}_thu60.mp4"
        base = base_for(str(clip), s["speed"])
        # -ss TRƯỚC -i + -c copy: nhảy theo keyframe, cắt tức thì — bản nháp
        # lệch vài giây quanh mốc không sao.
        seek = ["-ss", f"{tu_phut * 60:g}"] if tu_phut > 0 else []
        nhan = f"✂ Cắt 60 giây từ phút {tu_phut:g}" if tu_phut > 0 else "✂ Cắt 60 giây đầu"
        cut = Step(label=nhan,
                   argv=["ffmpeg", "-y", "-loglevel", "error", *seek, "-t", "60",
                         "-i", src, "-c", "copy", str(clip)],
                   cwd=str(REPO_ROOT), env=_env())
        steps = buoc_tai + [cut] + _steps_for(ORDER, str(clip), base, s)
        return f"{Path(src).name} — 🧪 thử 60s ①②③④", steps, ""
    if start == "tatca":
        # ▶ CHẠY TẤT CẢ: từ bước ① tới bước ④ một mạch, BỎ QUA các ô ⛓ (chúng
        # chỉ điều khiển mấy nút "Chạy bước …" riêng lẻ ở từng khối). Một nút
        # cho cả quy trình — khỏi phải nhớ đã tick đủ ba ô ⛓ hay chưa.
        if not src or (not buoc_tai and not os.path.isfile(src)):
            return "", [], f"Không thấy file nguồn: {src or '(trống)'}"
        base = base_for(src, s["speed"])
        bt = list(bien_the_bat(s))
        keys = ORDER + (["seo"] if bt else []) + bt       # SEO trước bản dọc (tiêu đề)
        # Tiêu đề ghi gốc TƯƠNG ĐỐI ("<tên>/video_x0.8") — tên file kiểu mới không còn
        # mang tên video, bảng khớp việc với hàng theo gốc (server._viec_cua / _khop_nguon).
        n = so_doan_goc(src, base, s) if not buoc_tai else 0
        if n:
            return (f"{_base_rel(base)} — ▶ ✂{n} {''.join(NUM[k] for k in keys)}",
                    _steps_goc(keys, src, base, s, n), "")
        return (f"{_base_rel(base)} — ▶ {''.join(NUM[k] for k in keys)}",
                buoc_tai + _steps_for(keys, src, base, s), "")
    if start == "cham":
        if not src or (not buoc_tai and not os.path.isfile(src)):
            return "", [], f"Không thấy file nguồn: {src or '(trống)'}"
    elif not src:
        return "", [], ("Điền nguồn (file gốc hoặc tên _x… trong output) — "
                        "hoặc dùng nút ở bảng Kết quả bên dưới.")
    base = base_for(src, s["speed"])
    if start != "cham":
        err = _check_input(start, str(base), s)
        if err:
            return "", [], err
    keys = chain_keys(start, s)
    title = f"{_base_rel(base)} — {''.join(NUM[k] for k in keys)}"
    if start == "cham" and not buoc_tai:
        n = so_doan_goc(src, base, s)
        if n:
            return (f"{_base_rel(base)} — ✂{n} {''.join(NUM[k] for k in keys)}",
                    _steps_goc(keys, src, base, s, n), "")
    return title, buoc_tai + _steps_for(keys, src, base, s), ""


def resume(base: str, s: dict) -> tuple[str, list[Step], str]:
    """Nút ⏩ của bảng: chạy liền mạch các bước còn thiếu của một gốc
    (kể cả 📑 SEO + 🖼 thumbnail — như ⏩ Chạy tiếp bên myvoice)."""
    r = _flags(base)
    if r.get("chia_goc"):
        return _resume_goc(base, r, s)
    miss, err = missing_steps(r, s.get("thaytieng", True),
                              vesub=bool(s.get("vesub", True)), bien_the=bien_the_bat(s))
    if err:
        return "", [], f"{base}: {err}."
    if not miss:
        return "", [], f"{base}: đủ cả rồi, không còn bước nào thiếu."
    title = f"{base} — ⏩ {''.join(NUM[k] for k in miss)}"
    return title, _steps_for(miss, "", OUTPUT_DIR / base, s, bo_qua_da_xong=True), ""


def _resume_goc(base: str, r: dict, s: dict) -> tuple[str, list[Step], str]:
    """⏩ / ▶ Chạy cho video theo lối cắt gốc trước: đoạn nào còn thiếu bước gì thì làm nấy
    (①②③④ theo thứ tự từng đoạn), ghép, rồi SEO/thumb/bản dọc còn thiếu trên bản ghép.
    Bản cả bài chưa có (chưa ghép) không tính là "thiếu ①②③④" — các đoạn mới là chỗ đo."""
    B = OUTPUT_DIR / base
    thay = bool(s.get("thaytieng", True))
    n = r["doan"]
    buoc_can = [k for k in ORDER if k != "giong" or thay]
    thieu_doan = any(not d[k] for d in r["doan_tt"] for k in buoc_can)
    # Bản cả bài: thiếu file ghép nào thì cũng phải ghép lại (bước 🧩 tự xét đủ đoạn).
    thieu_ghep = not (r["video"] and r["srt"] and r["vi"] and (r["audio"] or not thay) and r["sub"])
    miss_sau, err = missing_steps(dict(r, video=True, srt=True, vi=True, audio=True, sub=True),
                                  thay, vesub=bool(s.get("vesub", True)), bien_the=bien_the_bat(s))
    if not thieu_doan and not thieu_ghep and not miss_sau:
        return "", [], f"{base}: đủ cả rồi, không còn bước nào thiếu."
    keys = (buoc_can if (thieu_doan or thieu_ghep) else []) + miss_sau
    so = doan.doc_so(B) or {}
    src = str(so.get("goc") or "")
    try:
        steps = _steps_goc(keys, src, B, s, n, bo_qua_da_xong=True)
    except FileNotFoundError:
        return "", [], (f"{base}: thiếu file gốc đoạn trong {doan.GOC_TEN}/ mà file nguồn "
                        f"({src or 'không rõ'}) không còn — 📂 Thêm từ máy rồi chạy lại.")
    nhan = "".join(NUM[k] for k in keys)
    return f"{base} — ⏩ ✂{n} {nhan}", steps, ""


def single(base: str, key: str, s: dict) -> tuple[str, list[Step], str]:
    """Nút ②③④ (và 📱 Short / 📲 <1h) của bảng: chạy lại đúng MỘT bước cho một gốc."""
    if key not in ("dich", "giong", "gan", *DOC_BIEN_THE):
        return "", [], f"Bước không hợp lệ: {key}"
    B = OUTPUT_DIR / base
    if key in ORDER and doan.la_chia_goc(B):
        # Lối cắt gốc trước: chạy lại bước này cho TỪNG ĐOẠN (đoạn nào cũng chạy, đúng nghĩa
        # "chạy lại") rồi ghép bước đó. Đầu vào xét ở đoạn 1 (các đoạn cùng một lối).
        cac = doan.cac_doan(B)
        err = _check_input(key, str(cac[0]), s)
        if err:
            return "", [], f"{err} (đoạn 1/{len(cac)})"
        n = len(cac)
        steps = _steps_goc([key], "", B, s, n, bo_qua_da_xong=False)
        return f"{base} — ✂{n} {NUM[key]}", steps, ""
    err = _check_input(key, str(B), s)
    if err:
        return "", [], err
    return f"{base} — {NUM[key]}", _steps_for([key], "", B, s), ""


# ── Khâu SAU DỰNG: SEO · thumbnail · đăng YouTube · lên lịch Facebook ────────
# SEO đi HÀNG ĐỢI CHÍNH (dùng chung phiên Gemini — extension/Firefox — với
# bước ②, chạy song song là giẫm nhau); thumbnail cũng hàng chính (ffmpeg).
# Đăng YouTube/Facebook đi hai hàng đợi riêng (jobs.q_dang / jobs.q_fb) vì chỉ
# tốn băng thông.
def seo_steps(bases: list[str], force: bool = False) -> tuple[str, list[Step]]:
    argv = [_python(), "-u", str(BASE_DIR / "seo_video.py")]
    for b in bases:
        argv += ["--base", b]
    if force:
        argv.append("--force")
    ten = ten_goc(bases[0]) if len(bases) == 1 else f"{len(bases)} video"
    return (f"📑 SEO — {ten}",
            [Step(label="📑 Sinh SEO (Gemini)", argv=argv,
                  cwd=str(REPO_ROOT), env=_env())])


def thumb_steps(bases: list[str], force: bool = False, giay: float | None = None,
                zoom: int = 0, zoom_y: int = 0, lat: bool = False) -> tuple[str, list[Step]]:
    """05/12/2026: `giay` = mốc khung hình user chọn ở popup 🖼 (None = script tự chọn 1/4 bài);
    zoom/zoom_y/lat = cài đặt phóng to / lật ngang của khối ④ để khung hình y như video thành phẩm."""
    argv = [_python(), "-u", str(BASE_DIR / "thumbnail_video.py")]
    for b in bases:
        argv += ["--base", b]
    if force:
        argv.append("--force")
    if giay is not None:
        argv += ["--giay", f"{float(giay):.2f}"]
    if zoom:
        argv += ["--zoom", str(int(zoom)), f"--zoom-y={int(zoom_y or 0)}"]
    if lat:
        argv.append("--lat")
    ten = ten_goc(bases[0]) if len(bases) == 1 else f"{len(bases)} video"
    return (f"🖼 Thumbnail — {ten}",
            [Step(label="🖼 Vẽ thumbnail", argv=argv,
                  cwd=str(REPO_ROOT), env=_env())])


def youtube_steps(base: str, kenh: str) -> tuple[str, list[Step]]:
    """Một video một việc, đăng bằng HỒ SƠ KÊNH `kenh` — mã 77 (kênh này đã
    đăng rồi / hồ sơ chưa cấu hình) là bỏ qua có chủ ý, hàng đợi hiện
    "stopped" chứ không đỏ."""
    return (f"⬆ YouTube [{kenh}] — {Path(base).name}",
            [Step(label="⬆ Đăng YouTube", argv=[
                _python(), "-u", str(BASE_DIR / "dang_youtube.py"),
                "--base", base, "--kenh", kenh],
                cwd=str(REPO_ROOT), env=_env(), soft_fail_codes=(77,))])


def youtube_login_steps(kenh: str, doi_kenh: bool = False) -> tuple[str, list[Step]]:
    argv = [_python(), "-u", str(BASE_DIR / "dang_youtube.py"), "--dangnhap",
            "--kenh", kenh]
    if doi_kenh:
        argv.append("--doi-kenh")
    return (f"🔑 Đăng nhập YouTube [{kenh}]",
            [Step(label="🔑 Đăng nhập YouTube", argv=argv,
                  cwd=str(REPO_ROOT), env=_env(), soft_fail_codes=(77,))])


def facebook_steps(mode: str, kenh: str,
                   chon: list[str] | None = None) -> tuple[str, list[Step]]:
    """mode: 'chay' (đăng thật, --yes) · 'xemtruoc' (--dry-run) · 'quet' (--sync),
    trên Page của HỒ SƠ KÊNH `kenh`.

    Mã thoát 2 của script = tạm ngưng vì hạn mức/token — vẫn để đỏ cho dễ thấy,
    nhật ký nói rõ phải làm gì."""
    argv = [_python(), "-u", str(BASE_DIR / "FACEBOOK" / "dang_video_facebook.py"),
            "--kenh", kenh]
    if mode == "quet":
        argv.append("--sync")
        label = f"🔄 Cập nhật lịch Page [{kenh}]"
    elif mode == "xemtruoc":
        argv.append("--dry-run")
        label = f"🔍 Xem kế hoạch đăng Page [{kenh}]"
    else:
        argv.append("--yes")
        label = f"📘 Lên lịch đăng Page [{kenh}]"
    for b in chon or []:
        argv += ["--chon", b]
    return (label, [Step(label=label, argv=argv, cwd=str(REPO_ROOT), env=_env())])


# ── Xoá output: CHỈ đưa vào Thùng rác (mọi thao tác xoá phải khôi phục được) ──
def is_base(name: str) -> bool:
    """Gốc hợp lệ từ form: có tag _x…, tối đa MỘT cấp thư mục con, cấm ..

    Gốc giờ là đường dẫn tương đối trong output ("<thư mục>/<tên>_x0.7" hoặc
    dạng phẳng cũ "<tên>_x0.7")."""
    if not name or "\\" in name or ".." in name:
        return False
    parts = name.split("/")
    # tối đa "<tên>/thu3p/<tên>_thu3p_x0.8" (bản thử nằm trong thư mục video, 05/12/2026)
    if len(parts) > 3 or any(not p.strip() for p in parts):
        return False
    if len(parts) == 3 and parts[1] != doan.THU_TEN:
        return False
    return bool(_XTAG.search(parts[-1]))


def files_of(base: str) -> list[Path]:
    """Mọi file/thư mục của MỘT gốc trong output.

    So khớp phần đuôi sau tên gốc phải rỗng hoặc bắt đầu bằng . hay _ — để
    "abc_x0.7" không vơ nhầm file của gốc khác trùng tiền tố kiểu "abc_x0.75".
    Nếu gốc có thư mục riêng và trong đó KHÔNG còn gì khác → trả về nguyên
    thư mục (vào Thùng rác một cục, gọn hơn từng file).

    24/11/2026: vơ cả file TỪNG ĐOẠN của video dài ("abc_d01_x0.7…" — số đoạn chen
    TRƯỚC tag tốc độ nên không trùng tiền tố "abc_x0.7"). Trước đó 🗑 chỉ lấy bản
    ghép, để sót mọi đoạn trong output (vài GB) mà bảng không còn hàng nào để xoá.
    """
    target = OUTPUT_DIR / base
    parent, prefix = target.parent, target.name
    tags = list(_XTAG.finditer(prefix))
    moi = doan.kieu_moi(prefix)
    if moi and tags:                  # 06/12/2026: gốc "video_x0.8" → đoạn "doan01_x0.8…"
        doan_re = re.compile(re.escape(doan.TEN_DOAN) + r"\d{2}" + re.escape(prefix[tags[-1].start():]))
        # Hàng "chỉ còn DONE/" lấy gốc video_x0 (scan_rows) → vơ mọi "video_x…" / "doan…" trong thư mục.
        if prefix == f"{doan.TEN_PHIM}_x0":
            doan_re = re.compile(rf"(?:{re.escape(doan.TEN_PHIM)}|{re.escape(doan.TEN_DOAN)}\d{{2}})_x\d+(?:\.\d+)?")
    else:
        doan_re = (re.compile(re.escape(prefix[:tags[-1].start()]) + r"_d\d{2}"
                              + re.escape(prefix[tags[-1].start():])) if tags else None)
    try:
        entries = list(parent.iterdir())
    except OSError:
        return []
    def _khop(ten: str) -> bool:
        m = doan_re.match(ten) if doan_re else None
        dau = m.end() if m else (len(prefix) if ten.startswith(prefix) else -1)
        return dau >= 0 and (ten[dau:] == "" or ten[dau:][0] in "._")

    def _khop_done(ten: str) -> bool:
        # Thành phẩm tên cố định (youtube.mp4 / tiktok.mp4 / short.mp4) thuộc gốc kiểu mới.
        return _khop(ten) or (moi and ten in doan.TEN_DONE.values())

    matched, tron = [], 0             # tron = số mục cấp một thuộc TRỌN gốc này
    for p in entries:
        ten = p.name.lstrip("~")        # file tạm "~<tên>…" của render dở (04/12/2026)
        if parent != OUTPUT_DIR and ten.startswith('noi_'):
            matched.append(p)       # ~noi_<pid>.txt/.mp4 của lần nối bị dừng dở (doan.noi_video)
            tron += 1
            continue
        if p.is_dir() and ten == doan.DONE_TEN:
            # 05/12/2026: DONE/ chứa thành phẩm (có thể nhiều tốc độ) — lấy đúng của gốc này.
            try:
                trong = list(p.iterdir())
            except OSError:
                trong = []
            cua = [f for f in trong if _khop_done(f.name)]
            matched += cua
            if cua and len(cua) == len(trong):
                tron += 1
            continue
        if p.is_dir() and ten == doan.THU_TEN:
            tron += 1               # bản thử 3 phút thuộc video này (mọi tốc độ) — /xoa dọn qua _tep_thu
            continue
        if p.is_dir() and ten == doan.GOC_TEN and moi:
            # 06/12/2026: goc/ (video gốc từng đoạn của lối cắt gốc trước) thuộc video này —
            # xoá ở bảng = dọn sạch, vài GB stream copy không được nằm lại output.
            matched.append(p)
            tron += 1
            continue
        if _khop(ten):
            matched.append(p)
            tron += 1
    if matched and parent != OUTPUT_DIR and tron == len(entries):
        return [parent]
    return matched


def recycle(paths: list[Path], on_log=None) -> tuple[int, int]:
    """Đưa danh sách vào Thùng rác qua xoa_antoan của myvoice → (ok, lỗi).

    Tái dùng CODE qua import là chủ trương chung (như whisper/gansub) — chỉ
    cấm chia sẻ cài đặt người dùng giữa hai bảng điều khiển.
    """
    scripts = str(REPO_ROOT / "myvoice" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import xoa_antoan
    return xoa_antoan.send_to_recycle_bin(paths, on_log=on_log)


# ── Xếp lại output theo bố cục mới (05/12/2026) ──────────────────────────────
def don_layout(on_log=print) -> int:
    """Đồ dựng TRƯỚC 05/12/2026 còn nằm theo bố cục cũ → dời sang bố cục mới (xem doan.py):
      <tên>/<tên>_x…_sub.mp4 | _doc.mp4   → <tên>/DONE/
      output/<tên>_thu3p.mp4, output/<tên>_thu3p/*   → <tên>/thu3p/
    Gọi lúc server khởi động (hàng đợi rảnh, không file nào đang ghi). Trả số mục đã dời.
    Kết quả cũ dạng phẳng (file nằm thẳng trong output/) để nguyên."""
    n = 0
    try:
        entries = list(OUTPUT_DIR.iterdir())
    except OSError:
        return 0
    d3 = doan.THU_DUOI[0]

    def _doi(src: Path, dst: Path) -> bool:
        nonlocal n
        if dst.exists():
            return False
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dst)
            n += 1
            on_log(f"📦 {src.relative_to(OUTPUT_DIR).as_posix()} → {dst.relative_to(OUTPUT_DIR).as_posix()}")
            return True
        except OSError as e:
            on_log(f"⚠️ Không dời được {src.name}: {e}")
            return False

    for p in entries:
        if not p.is_dir() or p.name.lower().endswith(d3):
            continue
        try:
            files = [f for f in p.iterdir() if f.is_file()]
        except OSError:
            continue
        for f in files:
            if f.suffix.lower() != ".mp4" or not (f.stem.endswith("_sub") or f.stem.endswith("_doc")):
                continue
            goc = f.stem[:-4]
            if not la_video_cham(goc) or doan.DOAN_RE.search(f.name) or doan.la_thu(goc):
                continue            # đoạn của video dài / bản thử: không phải thành phẩm cả bài
            _doi(f, p / doan.DONE_TEN / f.name)
    for p in entries:
        ten = p.name
        if p.is_dir() and ten.lower().endswith(d3):
            dst = OUTPUT_DIR / ten[:-len(d3)] / doan.THU_TEN
            try:
                con = list(p.iterdir())
            except OSError:
                continue
            for f in con:
                _doi(f, dst / f.name)
            try:
                p.rmdir()           # chỉ xoá được khi đã trống
            except OSError:
                pass
        elif p.is_file() and ten.lower().endswith(d3 + ".mp4"):
            _doi(p, OUTPUT_DIR / ten[:-len(d3) - 4] / doan.THU_TEN / ten)
    return n
