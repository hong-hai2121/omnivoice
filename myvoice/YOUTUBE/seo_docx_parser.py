# -*- coding: utf-8 -*-
"""
seo_docx_parser.py — Tách TIÊU ĐỀ / MÔ TẢ / THẺ TAG từ file SEO của Gemini
(seoYoutube.docx) để dùng đăng YouTube qua API.

Định dạng Gemini trả về (nhận diện theo TỪ KHÓA, KHÔNG phụ thuộc emoji/số bước):

    ... CHỌN TIÊU ĐỀ VIDEO
        (Độ dài ...)                    ← chú thích, bỏ qua
        <tiêu đề ứng viên> (61 ký tự)   ← có đợt Gemini ghi kèm số ký tự sau mỗi tiêu đề
        ...
    🏆 TIÊU ĐỀ TỐT NHẤT ĐƯỢC CHỌN:      ← hoặc 'Tiêu đề QUÁN QUÂN', 'Tiêu đề ĐƯỢC CHỌN:'
        <tiêu đề>                       ← LẤY dòng ngay sau mốc này
    ... THẺ TAG ...
        (Độ dài ...)                    ← chú thích, bỏ qua
        Plaintext                       ← nhãn khối code, bỏ qua
        tag1, tag2, tag3, ...           ← dòng CSV = danh sách THẺ TAG
    ... MÔ TẢ VIDEO ...
        (Bạn chỉ cần copy ...)          ← chú thích, bỏ qua
        <toàn bộ phần còn lại>          ← gộp thành MÔ TẢ

Dùng:
    from seo_docx_parser import parse_seo_docx
    seo = parse_seo_docx("seoYoutube.docx")
    seo["title"], seo["description"], seo["tags"]   # tags là list[str]
"""

import re
from pathlib import Path


# Ghi chú số ký tự Gemini kẹp sau tiêu đề: '(61 ký tự)', '(Độ dài: 61 ký tự)', kể cả
# khi đứng sau '| Mimi audio'. Tập 86 và 91 (08/2026) đã lọt nguyên đuôi này vào tiêu
# đề đăng YouTube + tên file video dọc. Chỉ bỏ ghi chú CÓ SỐ + 'ký tự' để không đụng
# ngoặc đơn thật trong tên truyện.
_CHAR_NOTE = r"[(（][^()（）]*?\d+\s*k[ýí]\s*t[ựư][^()（）]*?[)）]"
# Ghi chú ở CUỐI: bỏ luôn dấu câu Gemini thêm sau ngoặc ('(61 ký tự).').
_CHAR_NOTE_TAIL_RE = re.compile(r"\s*" + _CHAR_NOTE + r"[\s.,;:!?…。\"'’”]*$", re.IGNORECASE)
# Ghi chú ở GIỮA ('Tên truyện (61 ký tự) | Mimi audio'): thay bằng một khoảng trắng.
_CHAR_NOTE_ANY_RE = re.compile(r"\s*" + _CHAR_NOTE + r"\s*", re.IGNORECASE)


def strip_char_count_note(title):
    """Bỏ ghi chú '(N ký tự)' Gemini kẹp vào tiêu đề (ở cuối hoặc ở giữa)."""
    t = _CHAR_NOTE_TAIL_RE.sub("", (title or "").strip())
    t = _CHAR_NOTE_ANY_RE.sub(" ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def _norm(s):
    """Chuẩn hoá để so khớp từ khoá: gộp khoảng trắng + viết hoa (bỏ dấu giữ nguyên)."""
    return " ".join((s or "").split()).upper()


def _is_note(text):
    """Dòng chú thích trong ngoặc kiểu '(Độ dài ...)' — bỏ qua khi tách nội dung.

    Chấp nhận cả khi Gemini thêm dấu câu/nháy sau dấu ')' cuối, ví dụ '(...).' hay '(...)”'.
    """
    t = (text or "").strip()
    if not t.startswith("("):
        return False
    core = t.rstrip(" .,;:!?…。\"'’”")
    return core.endswith(")") or core.endswith("）")


# Hậu tố thương hiệu '| Mimi audio' Gemini gắn sau tên truyện — KHÔNG tính vào độ dài
# khi xét "có phải tiêu đề không" (bản đăng lẫn thumbnail đều bỏ hậu tố này rồi ghép lại).
_BRAND_TAIL_RE = re.compile(r"\s*\|\s*mimi\s*(?:audio|truyện)\s*$", re.IGNORECASE)
# Ngưỡng cho TÊN TRUYỆN trần (đã bỏ hậu tố + ghi chú số ký tự). Tập 113 (09/2026): tên
# truyện 17 từ + '| Mimi audio' = 20 từ, ngưỡng cũ 18 từ (đếm cả hậu tố) gạt mất tiêu đề
# được chọn → vòng tìm trôi qua mốc '🏷️ BƯỚC 3: VIẾT THẺ TAG YOUTUBE' (Word không gán
# Heading) và lấy nhầm dòng đó làm tiêu đề — lên cả thumbnail lẫn tên video. Câu mở đầu
# dài dòng của Gemini vẫn bị loại vì vượt 110 ký tự.
TITLE_MAX_CHARS = 110
TITLE_MAX_WORDS = 22

# Dòng MỐC mục của Gemini ('🎯 BƯỚC 2: CHỌN TIÊU ĐỀ VIDEO', '🏷️ BƯỚC 3: VIẾT THẺ TAG
# YOUTUBE', '📝 BƯỚC 4: VIẾT MÔ TẢ VIDEO CHUẨN SEO'). Nhận theo NỘI DUNG vì Word không
# phải lúc nào cũng gán style Heading cho các dòng này.
_STEP_RE = re.compile(r"^\W*BƯỚC\s*\d+\b")
_SECTION_KEYS = ("CHỌN TIÊU ĐỀ", "THẺ TAG", "MÔ TẢ VIDEO", "TIÊU ĐỀ TỐT NHẤT")


def core_title(title):
    """Tên truyện trần để ĐO độ dài: bỏ ghi chú '(N ký tự)' và hậu tố '| Mimi audio'."""
    return _BRAND_TAIL_RE.sub("", strip_char_count_note(title)).strip()


def title_too_long(title):
    """Tiêu đề dài bất thường (đo trên tên truyện trần) → gần như chắc là parse nhầm
    câu mở đầu / đoạn văn. Dùng chung cho parser và chốt chặn trước khi vẽ thumbnail."""
    core = core_title(title)
    return len(core) > TITLE_MAX_CHARS or len(core.split()) > TITLE_MAX_WORDS


def _is_section_marker(text):
    """Dòng mốc mục ('BƯỚC n: ...' hoặc chứa từ khoá mục) — không bao giờ là tiêu đề."""
    t = _norm(text)
    return bool(_STEP_RE.match(t)) or any(k in t for k in _SECTION_KEYS)


def _looks_like_title(text):
    """Dòng TIÊU ĐỀ thật: ngắn gọn, không phải chú thích/câu dẫn/mốc mục.

    Loại bỏ: dòng chú thích '(...)'; dòng toàn KÝ HIỆU không có chữ nào (vd '**' —
    Markdown Gemini để sót, tập 138 lên thumbnail với tên truyện '**'); dòng MỐC kết
    thúc bằng ':' (vd 'Tiêu đề quán quân tốt nhất:'); dòng mốc mục 'BƯỚC n: ...' dù
    Word không gán Heading; và CÂU
    MỞ ĐẦU dài dòng của Gemini (vd 'Dưới đây là 5 tiêu đề được thiết kế chuẩn
    SEO...') — vốn hay bị lấy nhầm làm tiêu đề. Độ dài đo trên tên truyện trần (bỏ
    '| Mimi audio' + ghi chú số ký tự) để tên truyện dài hợp lệ không bị gạt.
    """
    t = (text or "").strip()
    if not t or _is_note(t):
        return False
    if not re.search(r"[^\W_]", t):        # không có chữ/số nào → chỉ là ký hiệu
        return False
    if t.endswith(":") or t.endswith("："):
        return False
    if _is_section_marker(t):
        return False
    return not title_too_long(t)


# Nhãn rác do Gemini chèn khi xuất khối code (không phải nội dung thật).
_CODE_LABELS = {"PLAINTEXT", "PLAIN TEXT", "TEXT", "CODE", "MARKDOWN"}

# Câu hướng dẫn Gemini hay chèn đầu phần Mô tả — luôn bỏ khỏi mô tả dù nằm ở đâu.
_DESC_SKIP_PHRASES = ("copy toàn bộ nội dung", "dán vào phần mô tả")


def _is_desc_hint(text):
    """Dòng hướng dẫn 'copy ... dán vào phần mô tả' — không phải nội dung mô tả thật."""
    t = _norm(text)
    return any(_norm(p) in t for p in _DESC_SKIP_PHRASES)


# Markdown Gemini để sót trong câu trả lời (tập 138, 17/10/2026): dòng trích dẫn '> '
# và in đậm '**…**'. Khi đó mốc tiêu đề thành HAI dòng:
#     > **Tiêu đề quán quân:**
#     > **Sự Thật Đằng Sau Kẻ Giả Làm Cao Thủ Tu Tiên | Mimi audio**
# Không gỡ thì phần sau dấu ':' của dòng mốc còn đúng '**' và bị lấy làm tên truyện
# (lên cả thumbnail lẫn tên video). Gỡ NGAY LÚC ĐỌC để tiêu đề, tag, mô tả cùng sạch.
_MD_QUOTE_RE = re.compile(r"^\s*(?:>\s*)+")
_MD_BOLD = ("**", "__")

# Cũng lượt đó Gemini bọc cả câu trả lời trong thẻ '<ElicitationsGroup>' …
# '</ElicitationsGroup>'. Dòng chỉ có một thẻ như vậy không phải nội dung — mà lọt
# vào mô tả thì YouTube từ chối (mô tả không được chứa '<' '>').
_TAG_LINE_RE = re.compile(r"^\s*</?[A-Za-z][\w.:-]*(?:\s[^<>]*)?/?>\s*$")


def strip_markdown(text):
    """Bỏ dấu trích dẫn '>' đầu dòng và dấu in đậm '**'/'__' Gemini để sót."""
    t = _MD_QUOTE_RE.sub("", text or "")
    for mark in _MD_BOLD:
        t = t.replace(mark, "")
    return t.strip()


def _is_tag_line(text):
    """Dòng chỉ là một thẻ HTML/XML ('<ElicitationsGroup>', '</ElicitationsGroup>')."""
    return bool(_TAG_LINE_RE.match(text or ""))


def _read_paragraphs(path):
    """Đọc (text, is_heading) của từng paragraph đã strip, GIỮ NGUYÊN thứ tự.

    GIỮ luôn Heading/Title thay vì bỏ: khi người dùng DÁN nội dung Gemini vào Word,
    các mốc mục ('BƯỚC 3: THẺ TAG', 'BƯỚC 4: MÔ TẢ VIDEO') hay bị Word gán style
    Heading — nếu bỏ thì không định vị được THẺ TAG / MÔ TẢ (mất tag + mô tả). Cờ
    is_heading để phần tách TIÊU ĐỀ tránh nhặt nhầm dòng mốc làm tiêu đề.

    Mỗi dòng được gỡ Markdown sót (strip_markdown); dòng chỉ là thẻ '<…>' bị bỏ hẳn
    (_is_tag_line) — xem chú thích phía trên.
    """
    from docx import Document
    doc = Document(str(path))
    out = []
    for p in doc.paragraphs:
        style = p.style.name or ""
        is_heading = style.startswith("Heading") or style.startswith("Title")
        text = strip_markdown(p.text)
        if _is_tag_line(text):
            continue
        out.append((text, is_heading))
    return out


def _title_after_marker(line):
    """Tiêu đề nằm CÙNG dòng với mốc (kiểu DÁN: 'TIÊU ĐỀ TỐT NHẤT ĐƯỢC CHỌN: <tiêu đề>').

    Tách phần sau dấu ':' (hoặc '：') ĐẦU TIÊN — chính là dấu hai chấm của mốc, nên
    phần còn lại là tiêu đề nguyên vẹn. Không có ':' hoặc sau ':' rỗng → trả ''.
    """
    for sep in (":", "："):
        if sep in line:
            return line.split(sep, 1)[1].strip()
    return ""


def parse_seo_docx(path):
    """Trả về dict {'title': str, 'description': str, 'tags': list[str]}."""
    rows = _read_paragraphs(path)
    paras = [t for t, _ in rows]
    heads = [h for _, h in rows]
    n = len(paras)

    def find(keyword):
        kw = keyword.upper()
        for i, t in enumerate(paras):
            if kw in _norm(t):
                return i
        return -1

    # Mốc "tiêu đề tốt nhất": khớp nhiều cách Gemini diễn đạt — "TIÊU ĐỀ TỐT NHẤT
    # ĐƯỢC CHỌN" hoặc "Tiêu đề QUÁN QUÂN tốt nhất" (có 'quán quân' chen giữa).
    i_best = find("TIÊU ĐỀ TỐT NHẤT")
    if i_best < 0:
        i_best = find("QUÁN QUÂN")
    if i_best < 0:
        i_best = find("TỐT NHẤT")
    # Biến thể 'Tiêu đề được chọn:' (tập 86, 91): thiếu mốc này thì rơi xuống dự phòng
    # và lấy nhầm ỨNG VIÊN SỐ 1 (luôn là mẫu 'Sự Thật Đằng Sau...') thay vì tiêu đề chọn.
    if i_best < 0:
        i_best = find("ĐƯỢC CHỌN")
    i_tag = find("THẺ TAG")
    i_desc = find("MÔ TẢ VIDEO")
    if i_desc < 0:
        i_desc = find("MÔ TẢ")

    def section_end(start, *marks):
        """Chỉ số dòng mốc mục KẾ TIẾP sau `start` (hoặc n) — tiêu đề chỉ tìm TRONG mục
        của nó, không được trôi sang mục THẺ TAG / MÔ TẢ (tập 113 đã trôi như vậy)."""
        return min([i for i in marks if i > start] + [n])

    # ── TIÊU ĐỀ: ưu tiên phần CÙNG dòng với mốc (kiểu dán), sau đó tới dòng kế ──
    title = ""
    if i_best >= 0:
        # Kiểu DÁN: 'TIÊU ĐỀ TỐT NHẤT ĐƯỢC CHỌN: <tiêu đề>' — tiêu đề nằm ngay trên dòng mốc.
        same_line = _title_after_marker(paras[i_best])
        if _looks_like_title(same_line):
            title = same_line
        else:
            # Kiểu Gemini gốc: tiêu đề ở dòng NỘI DUNG kế tiếp (bỏ qua các dòng mốc/heading
            # như 'Plaintext' không phải heading nhưng dòng mốc BƯỚC 3/4 thì bỏ nhờ heads).
            for idx in range(i_best + 1, section_end(i_best, i_tag, i_desc)):
                if heads[idx]:
                    continue
                if _looks_like_title(paras[idx]):
                    title = paras[idx]
                    break
    # Dự phòng: chưa có mốc "tốt nhất" thì lấy ứng viên đầu trong mục chọn tiêu đề
    # (bỏ qua câu mở đầu dài dòng nhờ _looks_like_title).
    if not title:
        i_pick = find("CHỌN TIÊU ĐỀ")
        if i_pick >= 0:
            for t in paras[i_pick + 1:section_end(i_pick, i_best, i_tag, i_desc)]:
                if _looks_like_title(t):
                    title = t
                    break
    title = strip_char_count_note(title)

    # ── THẺ TAG: dòng CSV (nhiều dấu phẩy nhất) trong khoảng [i_tag, i_desc) ──
    tags = []
    if i_tag >= 0:
        end = i_desc if i_desc > i_tag else n
        best_line = ""
        for t in paras[i_tag + 1:end]:
            if not t or _is_note(t) or _norm(t) in _CODE_LABELS:
                continue
            if t.count(",") > best_line.count(","):
                best_line = t
        tags = [x.strip() for x in best_line.split(",") if x.strip()]

    # ── DANH SÁCH PHÁT (BƯỚC 4, 10/12/2026): dòng "Danh sách phát: <tên>" — tên nằm sau
    # dấu ':' cùng dòng, hoặc ở dòng nội dung kế (AI xuống dòng / trích dẫn). Dòng mốc mục
    # "BƯỚC 4: XẾP DANH SÁCH PHÁT" cũng chứa từ khoá nhưng phần sau ':' là tên mục → bỏ qua
    # nhờ _is_section_marker. Mục này đứng SAU mô tả nên mô tả phải dừng trước nó.
    playlist = ""

    def _ten_pl(s):
        """Tên danh sách phát sạch từ một ứng viên; '' nếu rỗng / vẫn là nhãn mục."""
        s = (s or "").strip().strip("\"'“”‘’").strip()
        if not s or len(s) > 120 or "DANH SÁCH PHÁT" in _norm(s) or _is_section_marker(s):
            return ""
        return s

    for i, t in enumerate(paras):
        if "DANH SÁCH PHÁT" not in _norm(t) or _STEP_RE.match(_norm(t)):
            continue            # dòng mốc "BƯỚC 4: XẾP DANH SÁCH PHÁT" không phải dòng tên
        ung = _ten_pl(_title_after_marker(t))
        if not ung:
            for j in range(i + 1, min(i + 4, n)):
                if paras[j] and not heads[j] and not _is_section_marker(paras[j]):
                    ung = _ten_pl(_title_after_marker(paras[j])
                                  if "DANH SÁCH PHÁT" in _norm(paras[j]) else paras[j])
                    break
        if ung:
            playlist = ung
            break
    # Mốc đầu tiên của mục danh sách phát (heading BƯỚC 4 hoặc chính dòng "Danh sách phát:")
    # để cắt mô tả; chỉ tính khi nó đứng sau mục mô tả.
    i_pl_cut = next((i for i, t in enumerate(paras)
                     if "DANH SÁCH PHÁT" in _norm(t) and i > i_desc), -1) if i_desc >= 0 else -1
    if i_pl_cut > 0 and _norm(paras[i_pl_cut - 1]) in ("---", "—", "–"):
        i_pl_cut -= 1

    # ── MÔ TẢ: từ sau dòng chú thích của mục Mô tả tới hết tài liệu (hoặc tới BƯỚC 4) ──
    description = ""
    if i_desc >= 0:
        start = i_desc + 1
        while start < n and (not paras[start] or _is_note(paras[start])):
            start += 1
        end = i_pl_cut if i_pl_cut > start else n
        desc_lines = [ln for ln in paras[start:end] if not _is_desc_hint(ln)]
        while desc_lines and (not desc_lines[-1] or desc_lines[-1].strip() in ("---", "—", "–")):
            desc_lines.pop()                       # bỏ dòng trống / thanh ngăn ở cuối
        description = "\n".join(desc_lines).strip()

    # ── Tổng hợp lỗi CẤU TRÚC để báo cho người dùng nếu Gemini trả khác mong đợi ──
    issues = []
    if n == 0:
        issues.append("File chưa có nội dung SEO (rỗng).")
    else:
        if not title:
            issues.append("Không tìm thấy TIÊU ĐỀ "
                          "(thiếu mục 'TIÊU ĐỀ TỐT NHẤT' hoặc 'CHỌN TIÊU ĐỀ').")
        if not tags:
            issues.append("Không tìm thấy THẺ TAG "
                          "(thiếu mục 'THẺ TAG' hoặc dòng tag ngăn cách bằng dấu phẩy).")
        if not description:
            issues.append("Không tìm thấy MÔ TẢ (thiếu mục 'MÔ TẢ VIDEO').")

    return {"title": title, "description": description, "tags": tags, "issues": issues,
            "playlist": playlist}


if __name__ == "__main__":
    import sys
    src = sys.argv[1] if len(sys.argv) > 1 else str(
        Path(__file__).resolve().parent.parent / "kịch_bản" / "seoYoutube.docx"
    )
    seo = parse_seo_docx(src)
    if seo["issues"]:
        print("⚠️ CẢNH BÁO CẤU TRÚC:")
        for s in seo["issues"]:
            print("  •", s)
        print()
    print("===== TIÊU ĐỀ =====")
    print(seo["title"], f"({len(seo['title'])} ký tự)")
    print("\n===== THẺ TAG =====")
    print(f"{len(seo['tags'])} tag | tổng {sum(len(t) for t in seo['tags'])} ký tự")
    print(", ".join(seo["tags"]))
    print("\n===== MÔ TẢ =====")
    print(seo["description"])
