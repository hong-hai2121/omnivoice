# -*- coding: utf-8 -*-
"""Sinh SEO (tiêu đề · mô tả · thẻ tag) cho video đã dịch — từ <base>_vi.srt.

Cách chạy (web xếp vào HÀNG ĐỢI CHÍNH — dùng chung phiên Gemini với bước ②
dịch nên không được chạy song song):
    venv\\Scripts\\python.exe myvideo\\seo_video.py --base "<thư mục>/<tên>_x0.7"
    (lặp --base để làm nhiều video trong MỘT phiên trình duyệt)

Cách hoạt động: mượn bộ lái Gemini của myvoice (dich_gemini — bản mới 01/10/2026
đi qua CHROME EXTENSION OmniVoice Gemini, Firefox/Selenium là dự phòng; lựa chọn
gemini_backend dùng chung với myvoice, KHÔNG cần API key), mỗi video mở CHAT MỚI
rồi gửi phụ đề tiếng Việt kèm lời dặn; trả về theo mốc "TIÊU ĐỀ / MÔ TẢ / THẺ
TAG" thì ghi <base>_seo.json = {"title", "desc", "tags", "hashtags"}. File này là
nguồn caption cho cả đăng YouTube (dang_youtube.py) lẫn lên lịch Facebook (FACEBOOK/…).

04/12/2026 — user: "dựa vào nội dung viết tiêu đề, mô tả kèm hashtag cho video chuẩn
SEO". Đề bài có thêm mục HASHTAG riêng (5-8 cái); kết quả giữ thêm khoá "hashtags" và
LUÔN nối dòng hashtag vào cuối "desc" để đăng YouTube/Facebook (chỉ đọc desc) có sẵn.
Cách dịch đang chọn là ✨ Gemini CLI (agy) / 🤖 GPT CLI thì dg.init_firefox trả về
GptCliDriver — mỗi video là MỘT lệnh, không trình duyệt, không cần giữ màn hình; bảng
Kết quả có nút "📑 Viết SEO" trên từng hàng (cột 📑 SEO), xong thì ✔ xanh + nút 📋 Copy.
Video dài đã chia đoạn mà chưa có _vi.srt cả bài thì gộp _vi.srt của các đoạn.

04/12/2026 (chiều) — user: "thư mục gốc có tên tiếng Trung, khi đặt tiêu đề kiểm tra
xem nó có khác xa quá không". Nguồn thường là E:\<tên bộ phim tiếng Trung>\P1-1.mp4
(hoặc file Bilibili tải về mang luôn tên Trung). ten_goc(base) tra lịch sử nguồn của web
(src_history / cho_chinh trong web_settings.json) ra file nguồn có tên trần trùng tên
video → ghép tên thư mục + tên file có chữ Hán thành TÊN GỐC gửi kèm đề bài: tiêu đề Việt
phải bám sát tên gốc, và Gemini trả thêm dòng "TÊN GỐC DỊCH" (dịch sát nghĩa) lưu ở khoá
"goc_vi" để popup 📑 Xem SEO đặt cạnh tiêu đề cho user tự so. --ten-goc để ép tay.
Extension gửi lỗi giữa chừng (chưa kết nối, "Gemini chưa xác nhận"...) thì tự
chuyển Firefox cho các video còn lại — y khuôn seo_youtube_gemini bên myvoice
(03/10/2026). Màn hình tắt là Chrome bóp tab Gemini, SEO hỏng — driver extension
(myvoice/scripts/gemini_extension.py) tự đánh thức/nhích chuột trong lúc gửi–đợi
Gemini (02/11/2026); đường Firefox không giữ màn hình.

⚠️ Dùng đường Firefox thì Firefox đang mở phải ĐÓNG trước (Selenium khoá profile).

05/12/2026 — user: "tiêu đề ngắn gọn súc tích, viết hoa chữ cái đầu, không dùng dấu ':',
ở cuối thêm tên kênh (nay là HaiSubx) nhưng chữ đó KHÔNG làm tiêu đề; tên kênh phải
có trong hashtag và từ khoá; tiêu đề không quá dài để làm thumbnail". Tên kênh đặt ở khoá
`seo_kenh` (myvideo/web/web_settings.json, ô "Tên kênh" khối ⑤). Kết quả JSON:
  "title_ngan" — tiêu đề NGẮN (25–45 ký tự, một câu một vế — LUAT_TIEU_DE, Viết Hoa Chữ Cái Đầu, không ':' '&' '|',
                 không tên kênh) → thumbnail_video.py đè lên ảnh;
  "title"      — "<title_ngan> | <tên kênh>" → đăng YouTube / Facebook.
chuan_tieu_de() ép các luật này kể cả khi Gemini quên; hashtag_kenh() ra "#HaiSubx",
hashtags/tags luôn được chèn tên kênh nếu thiếu. Tên kênh để trống thì chỉ áp luật tiêu đề.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]              # …/OmniVoice
VENV_PY = ROOT / "venv" / "Scripts" / "python.exe"
SETTINGS_FILE = ROOT / "myvideo" / "web" / "web_settings.json"

sys.path.insert(0, str(ROOT / "myvoice" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from noi_luu import OUTPUT_DIR  # noqa: E402  (E:\Myvideo, khai báo một chỗ)
import dich_gemini as dg  # noqa: E402  (bộ lái Gemini dùng chung — extension/Firefox/CLI)
import doan  # noqa: E402  (video dài chia đoạn — gộp _vi.srt các đoạn khi thiếu bản cả bài)

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass

MAX_INPUT_CHARS = 5000      # phụ đề dài thì phần đầu là đủ cho Gemini nắm nội dung
ATTEMPTS = 2                # mỗi video thử tối đa bấy nhiêu lượt (chat mới mỗi lượt)
MAX_HASHTAGS = 10           # giữ tối đa bấy nhiêu hashtag (đề bài xin 5-8)
MAX_TAG_CHARS = 450         # từ khoá (thẻ tag) nối bằng ", " không quá bấy nhiêu ký tự
_CJK = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]")   # chữ Hán / Nhật / Hàn
_HASHTAG = re.compile(r"#[^\s#,;.!?()\[\]{}<>\"']+")

_XTAG_CUOI = re.compile(r"_x\d+(?:\.\d+)?$")
_TIMESTAMP = re.compile(r"^\d{2}:\d{2}:\d{2}[,.]\d{3}\s*-->")


def ten_hienthi(base: str) -> str:
    # 06/12/2026: file kiểu mới ("<tên>/video_x0.8") không mang tên video → tên THƯ MỤC (doan.py).
    return doan.ten_hienthi(base)


def _srt_text(path: Path) -> str:
    """Ruột chữ của file SRT: bỏ số thứ tự, mốc giờ, dòng trống, gộp một mạch."""
    lines = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.strip().lstrip("\ufeff")
        if not s or s.isdigit() or _TIMESTAMP.match(s):
            continue
        lines.append(s)
    return " ".join(lines)


def srt_nguon(base: str) -> list[Path]:
    """File SRT tiếng Việt để lấy nội dung: <base>_vi.srt; video dài đã chia mà chưa
    ghép bản cả bài thì là _vi.srt của TỪNG ĐOẠN (theo thứ tự). [] = chưa dịch."""
    ca_bai = OUTPUT_DIR / f"{base}_vi.srt"
    if ca_bai.is_file():
        return [ca_bai]
    try:
        tung_doan = [Path(f"{d}_vi.srt") for d in doan.cac_doan(OUTPUT_DIR / base)]
    except Exception:
        tung_doan = []
    tung_doan = [p for p in tung_doan if p.is_file()]
    return tung_doan if tung_doan else []


def _noi_dung(srts: list[Path]) -> str:
    return " ".join(_srt_text(p) for p in srts)[:MAX_INPUT_CHARS]


def _doc_settings() -> dict:
    try:
        d = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def nguon_cua(base: str, settings: dict | None = None) -> str:
    """Đường dẫn FILE NGUỒN của một video trong output — tra lịch sử nguồn của web
    (src_history + cho_chinh): file có tên trần trùng tên video (P1-1.mp4 ↔ P1-1_x0.8).
    Link Bilibili chưa tải thì không có tên trên đĩa → bỏ qua. "" = không tìm thấy."""
    s = _doc_settings() if settings is None else settings
    ten = ten_hienthi(base).lower()
    for src in [*(s.get("src_history") or []), *(s.get("cho_chinh") or [])]:
        if (isinstance(src, str) and src.strip()
                and not src.lower().startswith(("http://", "https://"))
                and Path(src).stem.lower() == ten):
            return src
    return ""


def ten_goc(base: str, settings: dict | None = None) -> str:
    """TÊN GỐC tiếng Trung của video từ đường dẫn nguồn: tên THƯ MỤC chứa file (bộ phim)
    và/hoặc tên FILE (video Bilibili tải về mang luôn tên) — chỉ phần có chữ Hán. Tên
    file không có chữ Hán (P1-1) được ghi kèm làm mã tập. "" = không có gì để gửi."""
    src = nguon_cua(base, settings)
    if not src:
        return ""
    p = Path(src)
    folder = re.sub(r"[【】\[\]]", " ", p.parent.name).strip()
    stem = re.sub(r"_?哔哩哔哩_bilibili$", "", p.stem).strip("_ ")
    phan = [x for x in (folder, stem) if _CJK.search(x)]
    if not phan:
        return ""
    if stem not in phan:
        phan.append(f"(file: {stem})")
    return " — ".join(phan)


def tags_gioihan(tags: list, max_chars: int = MAX_TAG_CHARS) -> str:
    """Thẻ tag nối bằng ", " nhưng không quá max_chars ký tự (YouTube giới hạn 500 cho
    cả ô; user yêu cầu dưới 450) — lấy từ đầu, bỏ thẻ không còn chỗ."""
    ra: list[str] = []
    for t in tags or []:
        t = str(t).strip()
        if not t:
            continue
        them = (2 if ra else 0) + len(t)
        if sum(len(x) for x in ra) + 2 * max(0, len(ra) - 1) + them > max_chars:
            break
        ra.append(t)
    return ", ".join(ra)


NOI_KENH = " | "          # tiêu đề đăng = tiêu đề ngắn + NOI_KENH + tên kênh
TIEU_DE_NGAN_MAX = 50     # dài hơn thì nhắc (không cắt — cắt giữa chừng còn tệ hơn)
_CACH_KENH = re.compile(r"\s*[|\-–—:·]*\s*$")


def hashtag_kenh(kenh: str) -> str:
    """Tên kênh → hashtag không dấu, viết liền: "Hải Cẩu VietSub" → "#HaiCauVietSub"."""
    s = unicodedata.normalize("NFD", (kenh or "").replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^0-9A-Za-z]+", "", s)
    return f"#{s}" if s else ""


def viet_hoa_dau_tu(s: str) -> str:
    """Viết Hoa Chữ Cái Đầu Mỗi Từ (giữ nguyên phần còn lại: "VietSub", "iPhone")."""
    return " ".join(w[:1].upper() + w[1:] if w else w for w in s.split(" "))


def chuan_tieu_de(title: str, kenh: str = "") -> tuple[str, str]:
    """(tiêu đề NGẮN, tiêu đề ĐĂNG) theo luật 05/12/2026: bỏ tên kênh nếu Gemini tự
    chèn, không ':' '&' '|' (thay bằng ' - ' / 'và'), không dấu câu cuối, Viết Hoa Chữ
    Cái Đầu; tiêu đề đăng = ngắn + " | " + tên kênh (nếu có tên kênh)."""
    t = (title or "").strip().strip('"«»“”').strip()
    if kenh:
        # Gemini đưa tên kênh vào tiêu đề (đầu hoặc cuối, kèm | - – — :) → gỡ.
        t = re.sub(r"(?i)^\s*" + re.escape(kenh) + r"\s*[|\-–—:·]*\s*", "", t)
        t = re.sub(r"(?i)\s*[|\-–—:·(\[]*\s*" + re.escape(kenh) + r"\s*[)\]]*\s*$", "", t)
    t = t.replace("&", " và ").replace("|", " - ")
    t = re.sub(r"\s*[:：]\s*", " - ", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—.,;!?")
    t = viet_hoa_dau_tu(t)
    day_du = f"{t}{NOI_KENH}{kenh}" if kenh and t else t
    return t, day_du


# ── Mô tả theo KHUNG KÊNH (05/12/2026 — user đưa mẫu mô tả của một kênh khác và bảo
# "giữ cấu trúc như này cho kênh của tôi"; chưa có STK nên bỏ phần đó) ───────────────
# Khung = file myvideo/kenh/<kênh đang chọn>/mota.txt (tự tạo từ MOTA_MAU lần đầu để
# user sửa chân trang: tên dịch, bản quyền, hashtag chung, sau này thêm STK). Các ô
# {…} do Gemini điền từng mục (xem _prompt / _parse / ghep_mo_ta):
#   {hashtag_dau}   5-6 hashtag thể loại chữ thường không dấu — dòng đầu tiên
#   {canh_gioi}     một dòng: hệ cảnh giới / sức mạnh trong phim ("Không có" nếu không tu tiên)
#   {tieu_de_hoa}   tiêu đề ngắn VIẾT HOA (từ TIÊU ĐỀ)
#   {tom_tat}       3 đoạn tóm tắt, mỗi đoạn mở đầu bằng một emoji
#   {nhan_vat}      4 dòng 🔹 *Nam/Nữ chính:* · *Thân phận:* · *Năng lực:* · *Cảnh giới:*
#   {hashtag_phim}  8-10 hashtag ViếtHoaChữĐầu theo phim (= khoá "hashtags", có tên kênh)
#   {kenh}          tên kênh (seo_kenh)      {hashtag_kenh}  #HaiSubx
MOTA_TEN = "mota.txt"
MOTA_MAU = """{hashtag_dau}
Nhớ tăng tốc video 1,25 - 1,5 coi cho đã nhé !
Cảnh giới : {canh_gioi}
📌 Tóm Tắt Phim: 🔥 *{tieu_de_hoa}*

{tom_tat}

⚡ *THÂN PHẬN VÀ NĂNG LỰC:*

{nhan_vat}

{hashtag_phim}
-----------------------------------------------------------------------------------------------

____________
Phim được dịch bởi: HaiSubx
--------------
All content on this channel is authorized, enjoy them now
本频道所有内容均已授权,请立即观看
Copyright by HaiSubx - Do not reup !
All Music, Pictures, Videos and Sounds That Appear In This Video Are Owned By Their Respective Owners
Copyright Disclaimer, Under Section 107 of the Copyright Act 1976, allowance is made for 'fair use' for purposes such as criticism, comment, news reporting, teaching, scholarship, and research. Fair use is a use permitted by copyright statute that might otherwise be infringing. Non profit, educational or personal use tips the balance in favor of fair use.
_________________
{hashtag_kenh} #vietsub #hoathinh #hoathinh3d #tutien #xuyenkhong #hethong #taisinh #anime #reviewanimehay #xuhuong #2ksub
#HoatHinh3D #PhimTuTien #VoDichLuu #Donghua2026 #NuDe #HeThong #PhimHoatHinhTrungQuoc
"""
NHAN_VAT_MUC = ("Nhân vật chính", "Thân phận", "Năng lực", "Cảnh giới")


def mota_mau() -> str:
    """Khung mô tả của kênh đang chọn: kenh/<kênh>/mota.txt — chưa có thì ghi MOTA_MAU ra
    đó (để user sửa) rồi dùng; không có hồ sơ kênh thì dùng thẳng MOTA_MAU."""
    try:
        import kenh_hoso
        ten = kenh_hoso.hien_tai()
        if ten:
            f = kenh_hoso.thu_muc(ten) / MOTA_TEN
            if not f.is_file():
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(MOTA_MAU, encoding="utf-8")
                print(f"  📝 Tạo khung mô tả kênh: {f} (sửa file này để đổi chân trang / thêm STK)")
            return f.read_text(encoding="utf-8")
    except Exception as e:
        print(f"  ⚠️ Không đọc được khung mô tả kênh ({e}) — dùng khung mặc định.")
    return MOTA_MAU


def _hashtag_thuong(hashtags: list[str], n: int = 6) -> list[str]:
    """Hashtag thể loại chữ thường không dấu từ danh sách có dấu/hoa: #PhimTuTien → #phimtutien."""
    ra, thay = [], set()
    for h in hashtags:
        s = unicodedata.normalize("NFD", h.replace("đ", "d").replace("Đ", "D"))
        s = re.sub(r"[^0-9a-z]+", "", "".join(c for c in s if not unicodedata.combining(c)).lower())
        if s and s not in thay:
            thay.add(s)
            ra.append("#" + s)
        if len(ra) >= n:
            break
    return ra


def _dong_nhan_vat(khuc: str) -> list[str]:
    """Ruột mục NHÂN VẬT → 4 dòng '🔹 *Nhãn:* nội dung' theo NHAN_VAT_MUC (Gemini thiếu
    dòng nào thì bỏ dòng đó; nhãn Gemini đặt khác — 'Nam chính', 'Gia thế' — giữ nguyên)."""
    ra = []
    for dong in khuc.splitlines():
        d = re.sub(r"^[\s\-•🔹▪◦*]+", "", dong).strip()
        if not d or ":" not in d:
            continue
        nhan, nd = d.split(":", 1)
        nhan, nd = nhan.strip(" *"), nd.strip(" *")
        if nhan and nd:
            ra.append(f"🔹 *{nhan}:* {nd}")
    return ra[:6]


def _doan_tom_tat(khuc: str) -> list[str]:
    """Ruột mục TÓM TẮT → các đoạn (tách theo dòng trống / xuống dòng), mỗi đoạn một dòng."""
    doan_ = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n|\n", khuc)]
    return [p for p in doan_ if len(p) > 15][:5]


def ghep_mo_ta(mau: str, *, title_ngan: str, hashtag_dau: list[str], canh_gioi: str,
               tom_tat: list[str], nhan_vat: list[str], hashtags: list[str], kenh: str) -> str:
    """Điền các mục vào khung mô tả (ô thiếu → chuỗi rỗng, không nổ vì khung user sửa)."""
    o = {
        "hashtag_dau": " ".join(hashtag_dau),
        "canh_gioi": canh_gioi or "Không có",
        "tieu_de_hoa": title_ngan.upper(),
        "tom_tat": "\n\n".join(tom_tat),
        "nhan_vat": "\n\n".join(nhan_vat),
        "hashtag_phim": " ".join(hashtags),
        "kenh": kenh,
        "hashtag_kenh": hashtag_kenh(kenh),
    }
    if not nhan_vat:
        # Không có mục nhân vật (câu trả lời định dạng cũ) → bỏ luôn dòng tiêu đề mục,
        # kẻo mô tả có "THÂN PHẬN VÀ NĂNG LỰC:" trống không.
        mau = re.sub(r"(?m)^.*TH[ÂA]N PH[ẬA]N.*\n", "", mau)
    def _o(m):
        return str(o.get(m.group(1), m.group(0)))
    ra = re.sub(r"\{([a-z_]+)\}", _o, mau)
    ra = re.sub(r"\n{3,}", "\n\n", ra).strip() + "\n"
    return ra[:4900]          # YouTube tối đa 5000 ký tự


def _la_cli(driver) -> bool:
    """Driver là GPT CLI / Gemini CLI (dich_gptcli.GptCliDriver): không có trình duyệt,
    không cần chờ trang Gemini nạp."""
    return getattr(driver, "is_gpt_cli", False) is True


# 16/12/2026 — user: "tiêu đề đặt khó hiểu quá … đọc hiểu cho người Việt là quan trọng nhất,
# không ghép các chữ lại cho đủ yêu cầu". Luật cũ (30-55 ký tự + từ khoá chính ở đầu + bám
# sát tên gốc) đẻ ra "Siêu Thị Thông Tới Đại Đường Đổi Mì Gói Lấy Ngọc Bội". Nay dễ hiểu
# đứng trên mọi luật khác. Cùng ngày user chê tiếp bản 67 ký tự có vế "Nhưng Lại…": muốn
# đơn giản, ngắn gọn để dễ làm thumbnail → một câu MỘT VẾ, 25-45 ký tự.
LUAT_TIEU_DE = (
    "CÁCH ĐẶT TIÊU ĐỀ — QUAN TRỌNG NHẤT là NGƯỜI VIỆT ĐỌC MỘT LẦN LÀ HIỂU: người chưa xem "
    "phim, đọc lướt một lần phải hiểu ngay AI gặp CHUYỆN GÌ. Yêu cầu nào khác mà làm câu khó "
    "hiểu thì bỏ yêu cầu đó, giữ câu dễ hiểu.\n"
    "- NGẮN GỌN, ĐƠN GIẢN để in lên thumbnail: MỘT câu MỘT vế theo kiểu [AI] + [GẶP CHUYỆN GÌ], "
    "25-45 ký tự, không quá 50. Chọn đúng một tình huống lạ nhất của phim rồi DỪNG: không nối "
    "thêm vế sau (nhưng…, rồi…, để…, khi…, nhờ…), phần đó để cho tóm tắt.\n"
    "- Câu đúng ngữ pháp, như lời một người kể phim cho bạn mình: có người (cô gái, ông chủ "
    "tiệm…), có việc xảy ra với họ, không bỏ chữ làm câu cụt nghĩa.\n"
    "- KHÔNG ghép các cụm từ khoá cạnh nhau cho đủ ý.\n"
    "- Dùng từ người Việt nói hằng ngày, đổi từ kiểu truyện dịch ra lời thường (vả mặt → trả "
    "đũa, mạt thế → tận thế, tang thi → xác sống, dị năng → siêu năng lực, xuyên sách → xuyên "
    "vào truyện). Được giữ: trùng sinh, xuyên không, hệ thống, tu tiên. Tên riêng ít người "
    "biết thì thay bằng vai.\n"
    "- Gợi tò mò bằng chính tình huống lạ của phim, không bịa.\n"
    "- Nghĩ thầm 5 câu theo các cách kể khác nhau, đọc lại từng câu, loại câu phải đọc hai "
    "lần mới hiểu hoặc người Việt không ai nói như vậy, rồi CHỈ ghi ra câu ngắn và dễ hiểu nhất.\n"
    "- Ví dụ để hiểu cách viết (không chép lại): khó hiểu \"Siêu Thị Thông Tới Đại Đường Đổi "
    "Mì Gói Lấy Ngọc Bội\" → dễ hiểu \"Ông Chủ Siêu Thị Bán Mì Gói Cho Vua Đường\". Dài dòng "
    "\"Cô Gái Xuyên Vào Truyện Làm Vợ Gian Thần Nhưng Lại Thương Nhà Chồng\" → gọn \"Cô Gái "
    "Xuyên Vào Truyện Làm Vợ Gian Thần\".\n"
)


def _prompt(noi_dung: str, kenh: str, goc: str = "") -> str:
    """Lời dặn TỰ CHỨA — gửi vào chat mới trống vẫn ra đúng định dạng. `goc` = tên gốc
    tiếng Trung (ten_goc) — có thì tiêu đề phải bám sát nó và trả thêm TÊN GỐC DỊCH."""
    dong_kenh = (f"Video sẽ đăng trên kênh YouTube \"{kenh}\". KHÔNG ghi tên kênh vào "
                 "TIÊU ĐỀ (hệ thống tự nối \"| {kenh}\" vào cuối). Có thể nhắc tên kênh "
                 f"trong mô tả nếu tự nhiên. HASHTAG phải có {hashtag_kenh(kenh)} và THẺ "
                 f"TAG phải có \"{kenh}\".\n" if kenh else "")
    dong_goc = (
        f"TÊN GỐC của video (tiếng Trung, lấy từ tên thư mục / tên file nguồn): «{goc}»\n"
        "TIÊU ĐỀ tiếng Việt phải cùng CHỦ ĐỀ với tên gốc, KHÔNG đặt tiêu đề khác xa tên gốc, "
        "nhưng không dịch từng chữ và không gom hết các ý của tên gốc: chọn MỘT ý chính rồi "
        "viết thành câu tiếng Việt TỰ NHIÊN; đọc phụ đề để hiểu đúng chuyện. Mã tập trong tên file "
        "(P1-1, EP03…) chỉ là số tập, không đưa nguyên vào tiêu đề.\n"
        if goc else "")
    muc_goc = ("TÊN GỐC DỊCH: <một dòng: dịch sát nghĩa tên gốc sang tiếng Việt, để đối "
               "chiếu với tiêu đề>\n" if goc else "")
    so_muc = "tám" if goc else "bảy"
    # 05/12/2026: mô tả theo KHUNG KÊNH (MOTA_MAU) — Gemini điền từng mục, script tự ghép.
    return (
        "Bạn là chuyên gia SEO YouTube cho video tiếng Việt (phim hoạt hình / donghua "
        "thuyết minh). Dưới đây là phụ đề tiếng Việt của một video. Hãy viết bộ SEO đúng "
        "nội dung video, hấp dẫn nhưng không giật tít sai sự thật.\n"
        + dong_kenh + dong_goc + LUAT_TIEU_DE +
        f"TRẢ VỀ ĐÚNG ĐỊNH DẠNG SAU ({so_muc} mục, đúng tên mục, mỗi tên mục đứng đầu một "
        "dòng), không thêm lời dẫn nào khác:\n"
        + muc_goc +
        "TIÊU ĐỀ: <một dòng duy nhất: MỘT CÂU MỘT VẾ, 25-45 ký tự, theo CÁCH ĐẶT TIÊU ĐỀ ở trên, tiếng "
        "Việt có dấu, Viết Hoa Chữ Cái Đầu Mỗi Từ, KHÔNG dùng dấu hai chấm ':' , không '&' "
        "'|', không tên kênh, không dấu câu ở cuối>\n"
        "HASHTAG ĐẦU: <5-6 hashtag THỂ LOẠI trên một dòng, chữ thường không dấu viết liền, "
        "kiểu #tutien #hethong #hoathinh3d #xuyenkhong #2ksub — chọn đúng thể loại của phim>\n"
        "CẢNH GIỚI: <MỘT dòng: hệ thống cảnh giới / cấp bậc sức mạnh xuất hiện trong phim "
        "(vd Luyện Khí → Trúc Cơ → Kim Đan…); phim không có tu luyện thì ghi \"Không có\">\n"
        "TÓM TẮT:\n"
        "<3 đoạn, mỗi đoạn 1-2 câu, các đoạn cách nhau một dòng trống, MỖI đoạn mở đầu bằng "
        "một emoji hợp nội dung (⚔️ 💰 🔥 😱 👑 🌙…). Đoạn 1: nhân vật chính là ai, bối cảnh, "
        "biến cố mở đầu. Đoạn 2: hướng đi / cách nhân vật xoay chuyển. Đoạn 3: cao trào, điều "
        "hấp dẫn khiến người xem muốn xem — kết bằng dấu chấm than. Phải chứa từ khoá chính; "
        "KHÔNG chứa hashtag, không markdown>\n"
        "NHÂN VẬT:\n"
        "Nam chính: <tên + một câu ngắn về tính cách / vai trò — nhân vật chính là nữ thì "
        "ghi nhãn \"Nữ chính:\">\n"
        "Thân phận: <xuất thân, gia thế, địa vị>\n"
        "Năng lực: <kỹ năng, bảo vật, hệ thống, điểm mạnh>\n"
        "Cảnh giới: <cảnh giới hiện tại / hệ sức mạnh; không có thì ghi \"Không có hệ thống tu "
        "tiên\" + sức mạnh đến từ đâu>\n"
        "HASHTAG: <8-10 hashtag trên MỘT dòng, mỗi cái bắt đầu bằng #, ViếtHoaChữĐầu viết liền "
        "không dấu, cách nhau bằng dấu cách: tên nhân vật chính, tên phim / thể loại, chủ đề, "
        "kết thúc bằng #Vietsub"
        + (f", bắt buộc có {hashtag_kenh(kenh)}" if kenh else "") + ">\n"
        "THẺ TAG: <khoảng 400 ký tự, các thẻ phân cách bằng dấu phẩy, gồm từ "
        "khoá chính, chủ đề, và cụm người xem hay tìm"
        + (f", bắt buộc có \"{kenh}\"" if kenh else "") + ">\n\n"
        "PHỤ ĐỀ VIDEO:\n"
    ) + noi_dung


# Tên mục trong câu trả lời (đầu dòng, không phân biệt hoa thường / dấu). Thứ tự khai
# báo = thứ tự ưu tiên khi hai mẫu cùng khớp một dòng ("HASHTAG ĐẦU" trước "HASHTAG").
_MUC = [
    ("goc", r"T[ÊE]N\s*G[ỐO]C\s*D[ỊI]CH"),
    ("title", r"TI[ÊE]U\s*[ĐD][ỀE]"),
    ("hashtag_dau", r"HASHTAGS?\s*[ĐD][ẦA]U"),
    ("canh_gioi", r"C[ẢA]NH\s*GI[ỚO]I"),
    ("tom_tat", r"T[ÓO]M\s*T[ẮA]T"),
    ("nhan_vat", r"NH[ÂA]N\s*V[ẬA]T"),
    ("desc", r"M[ÔO]\s*T[ẢA]"),                 # định dạng cũ (trước 05/12/2026)
    ("hashtags", r"HASHTAGS?"),
    ("tags", r"TH[ẺE]\s*TAG"),
]
_MUC_RE = re.compile(r"(?m)^[ \t]*(?:" + "|".join(f"(?P<{k}>{p})" for k, p in _MUC)
                     + r")\s*:?[ \t]*", re.IGNORECASE)


def _tach_muc(t: str) -> dict[str, str]:
    """Chia câu trả lời thành {tên mục: ruột} — ruột một mục chạy từ sau tên mục tới tên
    mục KẾ TIẾP (hoặc hết chữ). Lưu ý "Cảnh giới:" cũng là một DÒNG CON trong mục NHÂN
    VẬT: dòng con đó đứng SAU mục NHÂN VẬT và trước HASHTAG nên không được cắt mục —
    chỉ nhận mốc CẢNH GIỚI đứng trước mục NHÂN VẬT / TÓM TẮT."""
    mocs = []
    for m in _MUC_RE.finditer(t):
        k = m.lastgroup
        if k == "canh_gioi" and any(x[0] == "nhan_vat" for x in mocs):
            continue                      # "Cảnh giới:" trong ruột NHÂN VẬT
        if k == "nhan_vat" and any(x[0] == "nhan_vat" for x in mocs):
            continue                      # "Nhân vật chính:" trong ruột NHÂN VẬT
        mocs.append((k, m.start(), m.end()))
    ra: dict[str, str] = {}
    for i, (k, _s, e) in enumerate(mocs):
        cuoi = mocs[i + 1][1] if i + 1 < len(mocs) else len(t)
        if k not in ra:
            ra[k] = t[e:cuoi].strip()
    return ra


def _parse(text: str, kenh: str = "", mau: str | None = None) -> dict | None:
    """Bóc {"title", "title_ngan", "desc", "tags", "hashtags", …} từ câu trả lời — định vị
    theo TÊN MỤC đầu dòng, không phụ thuộc hoa thường hay markdown Gemini tự thêm.
    `kenh` (tên kênh) → title = title_ngan + " | " + kênh, hashtag/từ khoá chèn tên kênh
    nếu thiếu. `mau` = khung mô tả kênh (mota_mau) → desc ghép theo khung từ các mục
    HASHTAG ĐẦU / CẢNH GIỚI / TÓM TẮT / NHÂN VẬT (05/12/2026); câu trả lời theo định dạng
    cũ (có MÔ TẢ) vẫn đọc được — mô tả cũ đứng vào chỗ tóm tắt."""
    if not text:
        return None
    # Gỡ markdown trang trí — "#" CHỈ gỡ khi là dấu tiêu đề markdown đầu dòng ("## MÔ
    # TẢ"), còn "#phimtrungquoc" là hashtag phải giữ.
    t = re.sub(r"(?m)^[ \t]*#{1,6}[ \t]+", "", text)
    t = re.sub(r"[*>`]+", "", t)
    muc = _tach_muc(t)
    if "title" not in muc or "tags" not in muc or not ("tom_tat" in muc or "desc" in muc):
        return None
    title = muc["title"].splitlines()[0].strip().strip('"').strip() if muc["title"] else ""
    goc_vi = (muc.get("goc") or "").splitlines()[0].strip().strip('"«»').strip() if muc.get("goc") else ""
    tags = [x.strip() for x in muc["tags"].replace("\n", ",").split(",") if x.strip()]
    tom_tat = _doan_tom_tat(muc.get("tom_tat") or muc.get("desc") or "")
    nhan_vat = _dong_nhan_vat(muc.get("nhan_vat") or "")
    canh_gioi = re.sub(r"\s+", " ", (muc.get("canh_gioi") or "").splitlines()[0]
                       if muc.get("canh_gioi") else "").strip(" .;")
    hashtags = _hashtags(muc.get("hashtags") or "") or _hashtags(muc.get("desc") or "")
    hashtag_dau = _hashtags(muc.get("hashtag_dau") or "")
    title_ngan, title = chuan_tieu_de(title, kenh)
    if not (5 <= len(title_ngan) <= 150) or not tom_tat or not tags:
        return None
    if kenh:
        # Tên kênh PHẢI có trong hashtag + từ khoá (05/12/2026) — Gemini quên thì chèn.
        hk = hashtag_kenh(kenh)
        if hk and hk.lower() not in {h.lower() for h in hashtags}:
            hashtags = ([*hashtags, hk] if len(hashtags) < MAX_HASHTAGS
                        else [*hashtags[:MAX_HASHTAGS - 1], hk])
        if kenh.lower() not in {x.lower() for x in tags}:
            tags.insert(min(1, len(tags)), kenh)   # gần đầu — tags_gioihan cắt từ cuối
    if not hashtag_dau:
        hashtag_dau = _hashtag_thuong([h for h in hashtags if h.lower() != hashtag_kenh(kenh).lower()])
    desc = ghep_mo_ta(mau if mau is not None else MOTA_MAU, title_ngan=title_ngan,
                      hashtag_dau=hashtag_dau, canh_gioi=canh_gioi, tom_tat=tom_tat,
                      nhan_vat=nhan_vat, hashtags=hashtags, kenh=kenh)
    ra = {"title": title, "title_ngan": title_ngan, "desc": desc, "tags": tags,
          "hashtags": hashtags, "hashtag_dau": hashtag_dau, "canh_gioi": canh_gioi,
          "tom_tat": tom_tat, "nhan_vat": nhan_vat}
    if goc_vi:
        ra["goc_vi"] = goc_vi
    return ra


def _hashtags(text: str) -> list[str]:
    """Các hashtag trong một đoạn (giữ thứ tự, bỏ trùng không phân biệt hoa thường)."""
    ra, thay = [], set()
    for h in _HASHTAG.findall(text or ""):
        if len(h) < 2 or h.lower() in thay:
            continue
        thay.add(h.lower())
        ra.append(h)
        if len(ra) >= MAX_HASHTAGS:
            break
    return ra


def seo_valid(base: str) -> bool:
    try:
        d = json.loads((OUTPUT_DIR / f"{base}_seo.json").read_text(encoding="utf-8"))
        return bool(d.get("title"))
    except (OSError, ValueError):
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Sinh SEO từ SRT tiếng Việt (Gemini web)")
    ap.add_argument("--base", action="append", default=[],
                    help="gốc video trong output (lặp cờ cho nhiều video)")
    ap.add_argument("--force", action="store_true", help="làm lại cả video đã có SEO")
    ap.add_argument("--ten-goc", default="",
                    help="ép TÊN GỐC (tiếng Trung) gửi kèm đề bài thay cho tên tra từ lịch sử nguồn")
    args = ap.parse_args()
    if not args.base:
        print("⛔ Thiếu --base.")
        return 2

    try:
        kenh = (json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                .get("seo_kenh") or "").strip()
    except (OSError, ValueError):
        kenh = ""

    viec = []
    for base in args.base:
        srts = srt_nguon(base)
        if not srts:
            print(f"⛔ {ten_hienthi(base)}: chưa có {Path(base).name}_vi.srt — chạy bước ② trước.")
            return 2
        if not args.force and seo_valid(base):
            print(f"⏭ {ten_hienthi(base)}: đã có SEO — bỏ qua (dùng --force để làm lại).")
            continue
        viec.append((base, srts))
    if not viec:
        print("✅ Không có video nào cần SEO.")
        return 0

    print(f"🌐 Mở {dg.browser_label()} (Gemini)...")
    backend_ep = None   # "firefox" sau khi extension lỗi giữa chừng — dùng tới hết mẻ
    try:
        driver = dg.init_firefox()
    except Exception as e:
        # Gemini CLI/GPT CLI chưa cài, chưa đăng nhập; Firefox/geckodriver thiếu…
        # — nói thẳng lý do, đừng ném traceback vào nhật ký hàng đợi.
        print(f"⛔ Không mở được {dg.browser_label()}: {e}")
        return 2
    mau = mota_mau()           # khung mô tả kênh (05/12/2026) — đọc một lần cho cả mẻ
    la_cli = _la_cli(driver)
    if la_cli:
        print(f"🤖 {getattr(driver, 'ten', 'CLI')}: mỗi video là một lệnh riêng, "
              "không mở trình duyệt, không cần giữ màn hình.")
    loi = 0

    def _gui(driver, prompt_text):
        """Gửi 1 lượt SEO. Lỗi của EXTENSION → chuyển Firefox dự phòng cho video
        này VÀ các video sau — y khuôn seo_youtube_gemini bên myvoice 03/10/2026
        (trước đó mỗi tập chết sau ~5 giây vì lỗi ném thẳng ra ngoài)."""
        nonlocal backend_ep
        try:
            return driver, dg.send_to_gemini(driver, prompt_text)
        except Exception as e:
            print(f"  ⚠️ Gửi SEO lỗi: {e}")
            if (backend_ep is None and getattr(driver, "is_chrome_extension", False)
                    and dg.fallback_enabled()):
                print("  🦊 DỰ PHÒNG: chuyển sang Firefox (Selenium) cho các video còn lại.")
                try:
                    driver.quit()   # nhả cổng bridge của extension
                except Exception:
                    pass
                backend_ep = "firefox"
                try:
                    driver = dg.init_firefox(backend=backend_ep)
                    return driver, dg.send_to_gemini(driver, prompt_text)
                except Exception as e2:
                    print(f"  ⚠️ Firefox dự phòng cũng lỗi: {e2}")
            return driver, None

    try:
        for i, (base, srts) in enumerate(viec):
            print(f"📑 [{i + 1}/{len(viec)}] {ten_hienthi(base)}"
                  + (f" (gộp {len(srts)} đoạn)" if len(srts) > 1 else ""))
            noi_dung = _noi_dung(srts)
            goc = args.ten_goc.strip() or ten_goc(base)
            if goc:
                print(f"  🈶 Tên gốc: {goc}")
            else:
                print("  ℹ️ Không tra được tên gốc tiếng Trung (nguồn không còn trong lịch sử) "
                      "— tiêu đề đặt theo nội dung phụ đề.")
            seo = None
            for lan in range(1, ATTEMPTS + 1):
                # Mỗi lượt một CHAT MỚI — gửi vào chat cũ dễ đọc nhầm câu trả
                # lời trước đó (bài học tập 55-58 bên myvoice dùng chung SEO).
                if not dg.is_driver_alive(driver):
                    driver = dg.restart_firefox(driver)
                else:
                    driver.get(dg.GEMINI_URL)
                    if not la_cli:
                        time.sleep(6)       # CLI không có trang để chờ nạp
                driver, tra_loi = _gui(driver, _prompt(noi_dung, kenh, goc))
                seo = _parse(tra_loi or "", kenh, mau)
                if seo:
                    break
                print(f"  ⚠️ Lượt {lan}: câu trả lời không đúng định dạng"
                      + (" — thử lại chat mới..." if lan < ATTEMPTS else ""))
            if not seo:
                # KHÔNG ghi bừa kết quả hỏng — thiếu SEO thì đăng bài dùng tên
                # video, còn hơn mang tiêu đề sai của video khác.
                print(f"  ⛔ Bỏ qua {ten_hienthi(base)} — Gemini không trả đúng định dạng.")
                loi += 1
                continue
            if goc:
                seo["goc"] = goc
            seo["made_at"] = datetime.now().isoformat(timespec="seconds")
            out = OUTPUT_DIR / f"{base}_seo.json"
            out.write_text(json.dumps(seo, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            print(f"  ✅ «{seo['title']}» → {out.name}"
                  + (f"  {' '.join(seo['hashtags'])}" if seo.get("hashtags") else ""))
            if len(seo.get("title_ngan") or "") > TIEU_DE_NGAN_MAX:
                print(f"  ⚠️ Tiêu đề ngắn dài {len(seo['title_ngan'])} ký tự (> {TIEU_DE_NGAN_MAX}) "
                      "— in lên thumbnail sẽ nhỏ chữ; bấm ↻ Viết lại nếu muốn ngắn hơn.")
            if seo.get("goc_vi"):
                print(f"  ↔ Tên gốc dịch sát: «{seo['goc_vi']}»")
    finally:
        try:
            driver.quit()
        except Exception:
            pass
    print(f"🏁 Xong: {len(viec) - loi}/{len(viec)} video có SEO.")
    return 0 if loi == 0 else 2


if __name__ == "__main__":
    if VENV_PY.exists() and Path(sys.executable).resolve() != VENV_PY.resolve():
        import subprocess
        raise SystemExit(subprocess.call([str(VENV_PY), *sys.argv], cwd=str(ROOT)))
    raise SystemExit(main())
