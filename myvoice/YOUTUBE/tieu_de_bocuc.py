# -*- coding: utf-8 -*-
"""🤖 Hỏi AI bố cục tiêu đề thumbnail (09/12/2026, user duyệt: "cả nhóm to lên chút là được,
hỏi tự động, bản dọc dùng lại dòng").

AI (theo ô gemini_backend chung: Chrome Extension / Firefox / GPT CLI — y như bước SEO) chỉ
quyết PHẦN NGHĨA: xuống dòng ở đâu cho trọn ý, cụm nào tô màu nhấn, dòng nào là "cú đấm" được
phóng to cả dòng. Code quyết PHẦN HÌNH: cỡ chữ, đo từng dòng lọt khung, số dòng tối đa — AI
không nhìn thấy khung nên được báo "ngân sách ký tự" tính từ hộp chữ HẸP NHẤT trong các mẫu
giấy, nhờ vậy một câu trả lời dùng được cho mọi mẫu chọn ngẫu nhiên lúc render.
Cỡ chữ do DÒNG DÀI NHẤT quyết định, nên ngân sách báo THEO SỐ DÒNG (ngan_sach_dong: 2 dòng
≤ N2 ký tự/dòng, 3 dòng ≤ N3, 4 dòng ≤ N4 — N_k là số ký tự mà k dòng đạt cỡ chữ lớn nhất
chiều cao hộp cho phép); AI chọn số dòng ít nhất mà dòng dài nhất còn trong ngân sách.
(09/12/2026 user: "chữ bé" — bản đầu chỉ báo một ngân sách 23 ký tự nên AI gom 19 ký tự vào
một dòng, chữ bị dòng đó khoá nhỏ.)

Kết quả chuyển thành TIÊU ĐỀ CÓ ĐÁNH DẤU (danh_dau) để đi qua đúng đường tiêu đề hiện có:
    "Mẹ Chồng Giấu [2 Tỷ]\\nTiền Hồi Môn\\n^Và [Cái Kết Không Ngờ]"
  • mỗi dòng = một dòng trên ảnh ("\\n", gõ tay chấp nhận cả " // ")
  • "^" đầu dòng = dòng phóng to (SCALE_TO, cả dòng)
  • [cụm] / *từ* = tô màu nhấn (cú pháp đã có của dien_tieu_de_thumbnail.parse_emphasis)
Sai gì (AI đổi chữ, quá số dòng, JSON hỏng, không kết nối...) → trả tiêu đề gốc để renderer
tự ngắt dòng + nhấn theo luật cũ; KHÔNG BAO GIỜ chặn pipeline.

Cache theo tập: <thư mục tập>/thumbnail_bocuc.json (khớp tiêu đề thì không hỏi lại; sửa tay
khoá "markup" trong file là render lại theo ý mình — thêm "sua_tay": true để không bị hỏi lại
khi PHIEN_BAN tăng). Tắt/bật: tieu_de_bocuc.json {bat}
(ô "🤖 Hỏi AI bố cục tiêu đề" ở khối Thumbnail web), mặc định BẬT.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent / "scripts"
for _p in (str(HERE), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CAU_HINH_FILE = HERE / "tieu_de_bocuc.json"
TEN_FILE_CACHE = "thumbnail_bocuc.json"          # trong thư mục tập
PHIEN_BAN = 2        # tăng khi đổi PROMPT/ngân sách: cache ghi phiên bản cũ thì hỏi lại (2 = ngân sách theo số dòng 09/12/2026)
MAC_DINH = {"bat": True}

SCALE_TO = 1.25            # dòng "cú đấm" to hơn các dòng khác bấy nhiêu (user: "to lên chút")
MAX_DONG = 4               # bản ngang: renderer add_title(max_lines=4)
NHAN_TOI_DA = 0.5          # cụm nhấn không quá nửa số từ (AI tô nhiều quá là mất "nhấn")
NOI_LONG_KY_TU = 1.3       # dòng dài hơn ngân sách tới mức này vẫn nhận (renderer tự hạ cỡ chữ)
NEW_CHAT_URL = "https://gemini.google.com/app"
CHO_CHAT_MOI = 4           # giây chờ trang chat mới (Extension/Firefox)
TRA_LOI_TIMEOUT = 120      # giây chờ AI trả lời (tiêu đề ngắn, JSON vài dòng)
SO_LAN_HOI = 2


# ── Cấu hình bật/tắt ───────────────────────────────────────────────────────────
def doc_cau_hinh() -> dict:
    cfg = dict(MAC_DINH)
    try:
        d = json.loads(CAU_HINH_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            cfg.update(d)
    except (OSError, ValueError):
        pass
    cfg["bat"] = bool(cfg.get("bat", True))
    return cfg


def luu_cau_hinh(**thay) -> dict:
    cfg = doc_cau_hinh()
    cfg.update(thay)
    CAU_HINH_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def dang_bat() -> bool:
    return doc_cau_hinh()["bat"]


# ── Ngân sách ký tự theo khung ──────────────────────────────────────────────────
_NGAN_SACH_DONG: dict[int, int] | None = None
_MAU_DO = "Mẹ Chồng Giấu Tiền Hồi Môn Và Cái Kết Không Ngờ Sự Thật Đau Đớn"
NGAN_SACH_MAC_DINH = {1: 8, 2: 10, 3: 14, 4: 18}   # khi thiếu font/PIL (đo 09/12/2026)


def ngan_sach_dong() -> dict[int, int]:
    """{k dòng: số ký tự tối đa MỖI dòng} (k = 1..MAX_DONG) cho bản ngang.

    Hộp ảo = bề ngang hộp HẸP nhất × chiều cao THẤP nhất trong các mẫu giấy (TEXT_BOXES),
    tính từ đáy thẻ số (dòng rộng phải nằm dưới thẻ số). Với mỗi k: cỡ chữ lớn nhất để k dòng
    (một dòng phóng to SCALE_TO, chữ cao "Ấ" + đuôi "g") vừa chiều cao → N_k = bề ngang /
    bề ngang trung bình một ký tự ở cỡ đó. Dòng nào dài hơn N_k thì chính nó kéo cỡ chữ
    xuống dưới mức k dòng cho phép."""
    global _NGAN_SACH_DONG
    if _NGAN_SACH_DONG is not None:
        return _NGAN_SACH_DONG
    try:
        from PIL import Image, ImageDraw
        import dien_tieu_de_thumbnail as r
        boxes = list(r.TEXT_BOXES.values()) + [r.TEXT_BOX]
        day_the = r.badge_zones()[-1][3]
        w = min(b[2] - b[0] for b in boxes) - r.TEXT_PADDING
        h = min(b[3] - max(b[1], day_the) for b in boxes) - r.TEXT_PADDING
        measure = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        vien = r.TITLE_WHITE_STROKE
        bang: dict[int, int] = {}
        for k in range(1, MAX_DONG + 1):
            mau = ["Ấg"] * k
            size = 24
            for size in range(240, 23, -2):
                fonts = [r.find_font(round(size * SCALE_TO)) if i == k - 1 else r.find_font(size)
                         for i in range(k)]
                _, rects = r._do_dong(measure, mau, fonts, max(6, round(size * 0.08)), vien)
                if max(b for _, _, b in rects) - min(t for _, t, _ in rects) <= h:
                    break
            tb_ky_tu = measure.textlength(_MAU_DO, font=r.find_font(size)) / len(_MAU_DO)
            bang[k] = max(6, int(w / tb_ky_tu))
        _NGAN_SACH_DONG = bang
    except Exception as e:   # pragma: no cover - chỉ khi thiếu font/PIL
        logging.warning(f"🤖 Không đo được ngân sách ký tự ({e}) → dùng mặc định.")
        _NGAN_SACH_DONG = dict(NGAN_SACH_MAC_DINH)
    return _NGAN_SACH_DONG


def ngan_sach() -> tuple[int, int, int]:
    """(M dòng tối đa, N ký tự/dòng DÀI NHẤT cho phép = N_M, N_to của dòng phóng to)."""
    bang = ngan_sach_dong()
    n = bang.get(MAX_DONG, max(bang.values()))
    return MAX_DONG, n, max(6, int(n / SCALE_TO))


def bang_ngan_sach(bang: dict[int, int] | None = None, n_to: int | None = None) -> str:
    """Chuỗi cho prompt/log: "2 dòng: ≤10 ký tự/dòng · 3 dòng: ≤14 · 4 dòng: ≤18"."""
    bang = bang or ngan_sach_dong()
    phan = []
    for k in sorted(bang):
        if k < 2:
            continue
        phan.append(f"{k} dòng: ≤{bang[k]}" + (" ký tự/dòng" if len(phan) == 0 else ""))
    return " · ".join(phan)


# ── Prompt ─────────────────────────────────────────────────────────────────────
PROMPT = """Bạn là người dàn chữ cho ảnh thumbnail YouTube của kênh truyện audio tiếng Việt.
Khung chữ là tờ giấy nằm ngang, font serif đậm, chữ căn giữa.

TIÊU ĐỀ (giữ NGUYÊN từng chữ, đúng thứ tự, không sửa chính tả, không thêm bớt):
{tieu_de}

GIỚI HẠN KHUNG (cỡ chữ do DÒNG DÀI NHẤT quyết định: dòng dài nhất càng ngắn, chữ càng to):
- Tối đa {m} dòng; không dòng nào quá {n} ký tự (tính cả dấu cách).
- Ngân sách ký tự mỗi dòng theo số dòng dùng: {bang}.
  Chọn số dòng ÍT NHẤT mà dòng dài nhất vẫn trong ngân sách; các dòng dài gần bằng nhau.
  Ví dụ tiêu đề 40 ký tự thì 3 dòng ~14 ký tự tốt hơn 2 dòng 20 ký tự.
- Được chọn tối đa 1 dòng phóng to (to gấp 1,25 lần); dòng phóng to ngắn hơn ngân sách
  khoảng 20% (tối đa {n_to} ký tự).
- Dòng cuối không được dài hơn dòng trên nó quá nhiều (hình tam giác ngược xấu).

VIỆC CẦN LÀM:
1. Xuống dòng sao cho mỗi dòng là một cụm trọn nghĩa. Không để từ nối (và, của, trong,
   với, khi, là, bị, được) đứng cuối dòng. Số và đơn vị đi liền nhau (2 Tỷ, 388 Tệ, 18 Tuổi).
2. Chọn 1–2 cụm (mỗi cụm 1–3 từ) gây tò mò nhất để tô màu nhấn: con số, bí mật, cái kết,
   sự thật, kẻ phản diện. Không tô quá một nửa số chữ.
3. Chọn dòng mang "cú đấm" (thường là dòng cuối) để phóng to, nếu có.

CHỈ TRẢ LỜI BẰNG JSON, không giải thích, không rào ```:
{{"dong": ["...", "...", "..."], "nhan": ["cụm 1", "cụm 2"], "to": 3}}
- "dong": các dòng theo thứ tự.  "nhan": cụm tô màu, chép đúng chữ trong tiêu đề.
- "to": số thứ tự dòng phóng to (1 là dòng đầu), hoặc 0 nếu không phóng.

VÍ DỤ:
Tiêu đề: Mẹ Chồng Giấu 2 Tỷ Tiền Hồi Môn Và Cái Kết Không Ngờ
{{"dong": ["Mẹ Chồng Giấu 2 Tỷ", "Tiền Hồi Môn", "Và Cái Kết", "Không Ngờ"], "nhan": ["2 Tỷ", "Cái Kết Không Ngờ"], "to": 4}}"""


def prompt(tieu_de: str, m: int | None = None, n: int | None = None, n_to: int | None = None,
           bang: dict[int, int] | None = None) -> str:
    m0, n0, nto0 = ngan_sach()
    return PROMPT.format(tieu_de=tieu_de.strip(), m=m or m0, n=n or n0, n_to=n_to or nto0,
                         bang=bang_ngan_sach(bang))


# ── Đọc + kiểm câu trả lời ─────────────────────────────────────────────────────
def _chuan(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "")
    s = re.sub(r"[​ ]", " ", s)
    return " ".join(s.split())


def _khoa(s: str) -> str:
    """Khoá so khớp: NFC, thường, bỏ dấu câu đầu/cuối từ (AI hay bỏ dấu ? ! cuối)."""
    return " ".join(w.strip(".,;:!?…\"'“”‘’()[]") for w in _chuan(s).casefold().split()).strip()


def parse_tra_loi(text: str) -> dict | None:
    """Lấy JSON {"dong","nhan","to"} trong câu trả lời (bỏ rào ```, chữ thừa trước/sau)."""
    if not text:
        return None
    s = text.strip()
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        return None
    doan = s[i:j + 1]
    try:
        d = json.loads(doan)
    except ValueError:
        try:
            d = json.loads(doan.replace("“", '"').replace("”", '"').replace("'", '"'))
        except ValueError:
            return None
    return d if isinstance(d, dict) and isinstance(d.get("dong"), list) else None


def kiem_tra(tieu_de: str, plan: dict, m: int | None = None, n: int | None = None,
             n_to: int | None = None) -> tuple[dict | None, str]:
    """Đối chiếu kế hoạch của AI với tiêu đề gốc. Trả (kế_hoạch_sạch, lý_do_bỏ).

    Dòng được DỰNG LẠI từ đúng các từ của tiêu đề gốc theo số từ mỗi dòng AI đưa (AI đổi
    hoa/thường hay bỏ dấu câu không làm sai chữ trên ảnh); AI thêm/bớt/đảo từ → bỏ."""
    m0, n0, nto0 = ngan_sach()
    m, n, n_to = m or m0, n or n0, n_to or nto0
    goc = _chuan(tieu_de).split()
    if not goc:
        return None, "tiêu đề trống"
    dong_ai = [_chuan(str(x)) for x in plan.get("dong", []) if _chuan(str(x))]
    if not dong_ai:
        return None, "không có dòng nào"
    if len(dong_ai) > m:
        return None, f"{len(dong_ai)} dòng > tối đa {m}"
    if _khoa(" ".join(dong_ai)) != _khoa(" ".join(goc)):
        return None, "AI đổi chữ của tiêu đề"
    dong, k = [], 0
    for ln in dong_ai:
        so = len(ln.split())
        dong.append(" ".join(goc[k:k + so]))
        k += so
    try:
        to = int(plan.get("to") or 0)
    except (TypeError, ValueError):
        to = 0
    if not 0 <= to <= len(dong):
        to = 0
    for i, ln in enumerate(dong, 1):
        gioi_han = n_to if i == to else n
        if len(ln) > gioi_han * NOI_LONG_KY_TU:
            return None, f"dòng {i} dài {len(ln)} ký tự > {gioi_han}"
    # Cụm nhấn → cờ theo từ (tìm chuỗi từ liên tiếp trong tiêu đề gốc, không phân biệt hoa thường).
    khoa_goc = _khoa(" ".join(goc)).split()
    flags = [False] * len(goc)
    nhan_dung: list[str] = []
    for cum in plan.get("nhan") or []:
        tu = _khoa(str(cum)).split()
        if not tu or len(tu) > 4:
            continue
        for s in range(len(khoa_goc) - len(tu) + 1):
            if khoa_goc[s:s + len(tu)] == tu:
                for q in range(s, s + len(tu)):
                    flags[q] = True
                nhan_dung.append(" ".join(goc[s:s + len(tu)]))
                break
    if sum(flags) > max(1, int(len(goc) * NHAN_TOI_DA)):
        flags = [False] * len(goc)       # tô quá nửa → bỏ nhấn, giữ xuống dòng + phóng to
        nhan_dung = []
    return {"dong": dong, "nhan": nhan_dung, "to": to, "flags": flags}, ""


def danh_dau(plan: dict) -> str:
    """Kế hoạch sạch → tiêu đề có đánh dấu cho renderer (xem đầu file)."""
    flags = plan.get("flags") or []
    k = 0
    ra = []
    for i, ln in enumerate(plan["dong"], 1):
        words = ln.split()
        parts, mo = [], False
        for w in words:
            f = flags[k] if k < len(flags) else False
            k += 1
            if f and not mo:
                parts.append("[" + w)
                mo = True
            elif f:
                parts.append(w)
            else:
                if mo:
                    parts[-1] += "]"
                    mo = False
                parts.append(w)
        if mo:
            parts[-1] += "]"
        s = " ".join(parts)
        ra.append(("^" + s) if i == plan.get("to") else s)
    return "\n".join(ra)


def co_danh_dau(tieu_de: str) -> bool:
    """Tiêu đề đã có dấu bố cục (người dùng gõ tay / cache) → không hỏi AI nữa."""
    t = tieu_de or ""
    return "\n" in t or " // " in t or t.lstrip().startswith("^")


# ── Hỏi AI ─────────────────────────────────────────────────────────────────────
def hoi_ai(tieu_de: str, log=None, driver=None, so_lan: int = SO_LAN_HOI) -> tuple[str | None, dict | None]:
    """Gửi MỘT tin hỏi bố cục, trả (tiêu_đề_đánh_dấu, kế_hoạch) hoặc (None, None).
    driver: phiên AI đang mở để dùng lại (SEO vừa chạy); None → mở theo gemini_backend."""
    log = log or logging.info
    import dich_gemini as g
    m, n, n_to = ngan_sach()
    # Extension/Firefox giữ phiên mở như bước SEO (keep_open); CLI không có gì để đóng.
    if driver is None:
        driver = g.init_firefox(url=NEW_CHAT_URL, on_log=log)
    cau = prompt(tieu_de, m, n, n_to)
    for lan in range(1, max(1, so_lan) + 1):
        try:
            driver.get(NEW_CHAT_URL)            # chat mới, không lẫn câu cũ (CLI: xoá ngữ cảnh)
            if not g._is_cli(driver):
                time.sleep(CHO_CHAT_MOI)
            log(f"🤖 Hỏi {g.browser_label()} bố cục tiêu đề ({bang_ngan_sach()}; "
                f"dòng to ≤{n_to})" + (f" — lần {lan}" if lan > 1 else "") + "...")
            ans = g.send_to_gemini(driver, cau, on_log=log, timeout=TRA_LOI_TIMEOUT)
        except Exception as e:
            log(f"⚠️ Gửi câu hỏi bố cục lỗi: {e}")
            continue
        plan = parse_tra_loi(ans or "")
        if plan is None:
            log(f"⚠️ AI không trả JSON bố cục: {' '.join((ans or '').split())[:160]}")
            continue
        sach, ly_do = kiem_tra(tieu_de, plan, m, n, n_to)
        if sach is None:
            log(f"⚠️ Bố cục AI bị loại ({ly_do}): {json.dumps(plan, ensure_ascii=False)[:200]}")
            continue
        return danh_dau(sach), sach
    return None, None


# ── Dùng trong pipeline ────────────────────────────────────────────────────────
def doc_cache(folder: Path) -> dict | None:
    try:
        d = json.loads((Path(folder) / TEN_FILE_CACHE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def ghi_cache(folder: Path, tieu_de: str, markup: str, plan: dict | None) -> None:
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / TEN_FILE_CACHE).write_text(json.dumps({
            "tieu_de": tieu_de, "markup": markup, "phien_ban": PHIEN_BAN,
            "dong": (plan or {}).get("dong"), "nhan": (plan or {}).get("nhan"),
            "to": (plan or {}).get("to"),
            "luc": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        logging.warning(f"🤖 Không ghi được {TEN_FILE_CACHE}: {e}")


def lay_bocuc(folder: Path | None, tieu_de: str, log=None, hoi_lai: bool = False,
              driver=None) -> str:
    """Tiêu đề (có thể đã đánh dấu) để đưa vào renderer. Không bao giờ ném lỗi.

    • Tắt / tiêu đề đã có dấu → trả nguyên.
    • Cache trong thư mục tập khớp tiêu đề → dùng (khoá "markup", sửa tay được).
    • Không → hỏi AI, được thì ghi cache; hỏng → tiêu đề gốc (renderer tự ngắt dòng)."""
    log = log or logging.info
    tieu_de = (tieu_de or "").strip()
    if not tieu_de or co_danh_dau(tieu_de):
        return tieu_de
    # Đuôi "| Mimi audio" không lên ảnh (renderer bỏ) → bỏ trước khi hỏi, kẻo AI xếp nó thành
    # một dòng và ngân sách ký tự bị tính sai (A216 09/12/2026).
    try:
        import dien_tieu_de_thumbnail as r
        tieu_de = r.strip_brand_suffix(tieu_de).strip() or tieu_de
    except Exception:
        pass
    try:
        if not dang_bat():
            return tieu_de
        if folder is not None and not hoi_lai:
            c = doc_cache(folder)
            if c and _khoa(str(c.get("tieu_de", ""))) == _khoa(tieu_de) and c.get("markup"):
                if c.get("sua_tay") or int(c.get("phien_ban") or 1) >= PHIEN_BAN:
                    log(f"🤖 Bố cục tiêu đề: dùng lại {TEN_FILE_CACHE} ({c.get('luc', '')}).")
                    return str(c["markup"])
                log(f"🤖 {TEN_FILE_CACHE} là bản prompt cũ (phiên bản {c.get('phien_ban') or 1} < {PHIEN_BAN}) → hỏi lại.")
        markup, plan = hoi_ai(tieu_de, log=log, driver=driver)
        if not markup:
            log("🤖 Không lấy được bố cục từ AI → renderer tự ngắt dòng + nhấn theo luật cũ.")
            return tieu_de
        log("🤖 Bố cục AI: " + " / ".join(plan["dong"]) + (f" · to: dòng {plan['to']}" if plan["to"] else "")
            + (f" · nhấn: {', '.join(plan['nhan'])}" if plan["nhan"] else ""))
        if folder is not None:
            ghi_cache(folder, tieu_de, markup, plan)
        return markup
    except Exception as e:
        log(f"⚠️ Hỏi AI bố cục lỗi lạ ({e}) → dùng tiêu đề gốc.")
        return tieu_de


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Hỏi AI bố cục tiêu đề thumbnail (in tiêu đề đánh dấu).")
    ap.add_argument("tieu_de", nargs="?", default="Mẹ Chồng Giấu 2 Tỷ Tiền Hồi Môn Và Cái Kết Không Ngờ")
    ap.add_argument("--prompt", action="store_true", help="Chỉ in câu hỏi, không gửi.")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print("Ngân sách (M, N, N_to):", ngan_sach(), "|", bang_ngan_sach())
    if a.prompt:
        print(prompt(a.tieu_de))
    else:
        mk, pl = hoi_ai(a.tieu_de, log=print)
        print(mk or "Không lấy được bố cục.")
