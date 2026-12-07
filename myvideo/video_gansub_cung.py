# -*- coding: utf-8 -*-
"""
video_gansub_cung.py — VẼ CỨNG (burn/hardsub) phụ đề SRT vào video đã làm chậm,
tuỳ chọn THAY luôn tiếng bằng audio TTS đã sắp xếp.

Ba việc của bước này đều BỎ ĐƯỢC, tự do phối:
  • vẽ sub  — bỏ --srt là không vẽ chữ nào (video sạch, chỉ thay tiếng).
  • che mờ  — không có --che-sub-goc/--vung là để nguyên sub gốc đốt trong hình.
              Mặc định CHỈ che lúc có tiếng gốc (theo <video>.srt của bước ①):
              khe không thoại dài hơn 1 giây (--che-khe) để nguyên hình nét —
              cảnh võ thuật / không thoại thường không có hardsub.
  • thay tiếng — không có --audio là giữ tiếng gốc.
Bỏ cả vẽ sub lẫn che mờ thì HÌNH GIỮ NGUYÊN: chỉ ghép lại tiếng (-c:v copy),
không encode lại nên nhanh và không mất tí chất lượng nào.

KIỂU phụ đề chọn bằng --kieu <tên> — kho kiểu nằm ở myvideo/kieusub_mau/*.json
(xem myvideo/kieusub.py): hộp bo góc cổ điển, viền đậm, karaoke nhuộm màu,
Hormozi hiện từng chữ, bật từng từ… Mặc định "hopbo" — y hệt sub myvoice cũ.

Cách dùng:
    # gắn sub Việt vào video chậm (tiếng giữ nguyên tiếng gốc)
    python video_gansub_cung.py "output/…_x0.7.mp4" --srt "output/…_x0.7_vi.srt"

    # KHÔNG vẽ sub, chỉ thay tiếng Việt (hình giữ nguyên, không encode lại)
    python video_gansub_cung.py "output/…_x0.7.mp4" --audio "output/…_x0.7_vi_audio.wav"

    # bản TTS hoàn chỉnh: sub ĐÃ SẮP XẾP + thay tiếng bằng giọng Việt
    python video_gansub_cung.py "output/…_x0.7.mp4" \
        --srt "output/…_x0.7_vi_sapxep.srt" --audio "output/…_x0.7_vi_audio.wav"

    --kieu …    kiểu phụ đề (tên file trong kieusub_mau, mặc định hopbo).
    --font/--mau/--mau-vien/--cochu/--vitri  đè font · màu chữ · màu viền ·
                cỡ chữ (%) · vị trí chữ (% chiều cao từ đáy) của kiểu.
    --cpu       ép encode CPU (libx264) — dùng khi GPU đang bận TTS/nhận diện.
    --out …     tên video kết quả (mặc định: <video>_sub.mp4).

Dòng quá dài tự xuống dòng ở ranh giới từ (wrap_sentence của video_gansub, chia
đều để không có dòng mồ côi); SRT song ngữ (2 dòng/câu) giữ nguyên 2 dòng.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

SCRIPT_DIR = Path(__file__).resolve().parent
MYVOICE_SCRIPTS = SCRIPT_DIR.parent / "myvoice" / "scripts"
sys.path.insert(0, str(MYVOICE_SCRIPTS))
sys.path.insert(0, str(SCRIPT_DIR))
from video_gansub import has_nvenc, wrap_sentence  # noqa: E402
import kieusub  # noqa: E402
import timvungsub  # noqa: E402

MAX_LINE_CHARS = 50          # cùng mặc định --max-chars của video_gansub.py

_TS = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})")


def parse_srt_multiline(path):
    """Đọc SRT → list (start_s, end_s, text) — GIỮ nguyên xuống dòng trong câu
    (bản song ngữ có 2 dòng/câu; dich_srt.parse_srt nối mất nên không dùng)."""
    content = Path(path).read_text(encoding="utf-8-sig")
    cues = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = [l for l in block.splitlines() if l.strip()]
        ti = next((i for i, l in enumerate(lines) if len(_TS.findall(l)) >= 2), None)
        if ti is None:
            continue
        m = _TS.findall(lines[ti])
        def sec(h, mi, s, ms):
            return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000
        text = "\n".join(l.strip() for l in lines[ti + 1:]).strip()
        if text:
            cues.append((sec(*m[0]), sec(*m[1]), text))
    return cues


def chia_cue(start, end, text, max_chars=MAX_LINE_CHARS, dong=2):
    """Một cue SRT → các LẦN HIỆN ≤ `dong` dòng; mốc giờ chia theo số ký tự.

    Nếp cũ (wrap_cue) bẻ dòng xong hiện TẤT CẢ một lượt — câu dịch dài (nhất là
    khi bước ② gộp câu) ra 3-4 dòng chữ chiếm nửa màn hình. Giờ theo đúng nếp
    build_cues bên myvoice: cắt câu thành mẩu vừa MỘT lần hiện (≤ max_chars ×
    dong ký tự, cắt ở ranh giới từ) rồi bẻ mẩu thành các dòng dài xấp xỉ nhau.
    Khác myvoice ở chỗ cue ở đây MANG SẴN mốc giờ: chia khoảng giờ của cue cho
    các mẩu theo tỉ lệ ký tự — tổng thời lượng không đổi, không đè sang cue sau.
    """
    dong = max(1, int(dong or 1))
    units = []                       # mỗi phần tử = các dòng của MỘT lần hiện
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        for mau in wrap_sentence(line, max_chars * dong):
            units.append(wrap_sentence(mau, max_chars))
    if not units:
        return []
    # Cue gốc có sẵn nhiều dòng (bản song ngữ 2 dòng/câu): các dòng ngắn đứng
    # cạnh nhau vẫn nên hiện CÙNG LÚC — gộp mẩu liền kề tới khi đủ `dong` dòng.
    gop = [units[0]]
    for u in units[1:]:
        if len(gop[-1]) + len(u) <= dong:
            gop[-1] = gop[-1] + u
        else:
            gop.append(u)
    trong = [sum(len(l) for l in u) for u in gop]
    tong = sum(trong) or 1
    out, t = [], start
    for u, w in zip(gop, trong):
        t2 = t + (end - start) * w / tong
        out.append((t, t2, "\n".join(u)))
        t = t2
    out[-1] = (out[-1][0], end, out[-1][2])     # chống sai số cộng dồn
    return out


# ── ⚠️ DÒNG LƯU Ý góc trái trên (16/11/2026) ─────────────────────────────────
# Kiểu "VIDEO AI · KHÔNG BẮT CHƯỚC / CHỈ DÀNH CHO 18+" (câu chữ do web gửi qua
# --luuy): chữ trắng NÉT MẢNH, nhỏ vừa đọc, nằm suốt video.
# Vẽ bằng một file .ass RIÊNG (không nhét vào .ass phụ đề của kieusub — kho kiểu
# đó dùng chung với myvoice) nên bật được cả khi không vẽ sub.
LUUY_FONT = "Segoe UI Light"     # font Windows nét mảnh, đủ dấu tiếng Việt
LUUY_CO = 0.027                  # cỡ chữ = 2,7% cạnh ngắn khung (1080 → 29px)
LUUY_LE = 0.03                   # lề trái/trên = 3% cạnh ngắn; có khung viền thì
LUUY_LE_KHUNG = 0.06             # lùi vào 6% cho khỏi đè lên dải viền


def write_ass_luuy(dong, ass_path, play_w, play_h, co_khung=False, goc=None):
    """Ghi file .ass chỉ chứa DÒNG LƯU Ý (list các dòng chữ) ở góc trái trên.

    Chữ trắng, không đậm; viền đen mờ 1px + bóng nhẹ chỉ để còn đọc được trên
    cảnh sáng (chữ trắng trần đặt lên trời/áo trắng là mất hút). \\an7 = neo góc
    trái trên; hiện từ giây 0 tới hết (mốc cuối đặt thừa 10 giờ)."""
    canh = min(play_w, play_h)
    co = max(12, round(canh * LUUY_CO))
    le = round(canh * (LUUY_LE_KHUNG if co_khung else LUUY_LE))
    # goc=(x, y): neo chữ vào đúng điểm này thay vì góc khung — khung DỌC đặt dòng lưu ý
    # vào góc trái trên CỦA DẢI VIDEO (user 05/12/2026: "chữ nhỏ và logo ở trên cùng phải
    # mang xuống vào trong video").
    gx, gy = (int(goc[0]), int(goc[1])) if goc else (le, le)
    # { } mở thẻ ghi đè của ASS, \ là ký tự điều khiển — gỡ khỏi chữ người dùng gõ.
    sach = [re.sub(r"[{}\\]", "", d).strip() for d in dong]
    text = r"\N".join(d for d in sach if d)
    Path(ass_path).write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_w}
PlayResY: {play_h}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, \
BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, \
BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: LuuY,{LUUY_FONT},{co},&H00FFFFFF,&H00FFFFFF,&H64000000,&H96000000,\
0,0,0,0,100,100,0,0,1,1,1,7,{le},{le},{le},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 5,0:00:00.00,9:59:59.00,LuuY,,0,0,0,,{{\\an7\\pos({gx},{gy})}}{text}
""", encoding="utf-8")
    return ass_path


# 📣 CHỮ QUANH DẢI VIDEO ở khung DỌC (bản Short / bản <1h cho TikTok, Facebook —
# user chốt 05/12/2026, lần 2):
#   TRÊN dải:  TIÊU ĐỀ SEO — to, rõ, vàng viền đen (Segoe UI Black), canh giữa, đáy chữ
#              cách đỉnh dải TD_CACH px; để người xem tìm được bản trọn bộ.
#   DƯỚI dải:  chữ --cta, "dòng đậm / dòng nhỏ" ngăn bằng " / " (Short: "YTB @kênh / Link
#              full ở bình luận"; <1h: "Full tại YTB: @kênh"), đỉnh cách đáy dải CTA_CACH.
#   Dòng lưu ý + logo kênh nằm TRONG dải video (hai góc trên), không ở góc khung nữa.
TD_FONT = "Segoe UI Black"
TD_CO = 0.062                    # cỡ chữ tiêu đề = 6,2% bề ngang khung (1080 → 67px)
TD_CACH = 26                     # đáy tiêu đề cách đỉnh dải video (px)
TD_MAU = "&H0050E0FF"            # vàng #FFE050 (ASS ghi BGR)
CTA_FONT = "Segoe UI Semibold"
CTA_CO = 0.040                   # dòng đậm dưới dải = 4% bề ngang (1080 → 43px)
CTA_CO_PHU = 0.80                # dòng nhỏ = 80% dòng đậm
CTA_CACH = 18                    # đỉnh khối chữ dưới dải cách đáy dải (px)
DOC_LE_TRONG = 0.03              # lề của lưu ý/logo tính từ mép dải video (3% bề ngang)
# 📱 DẢI VIDEO khung dọc: 16:9 vừa bề ngang 1080 → cao 608 = PHÓNG 100% (không cắt gì);
# --doc-phong 115 → cao 700, cắt hai mép; tối đa ~178% = dải VUÔNG 1080×1080 (như bản
# dọc myvoice). User 05/12/2026 chốt mặc định 115%.
DOC_W, DOC_H = 1080, 1920
DOC_BAND_MIN, DOC_BAND_MAX = 608, 1080
DOC_PHONG_MIN = 100
DOC_PHONG_MAX = round(DOC_BAND_MAX / DOC_BAND_MIN * 100)        # 178


def doc_band_cao(phong) -> int:
    """Chiều cao (px, chẵn) của dải video trong khung dọc theo % PHÓNG (100 = vừa bề
    ngang, không cắt; 178 = dải vuông). Giá trị rỗng/0/dưới 100 → 100."""
    try:
        p = float(phong or 0)
    except (TypeError, ValueError):
        p = 0.0
    p = max(DOC_PHONG_MIN, min(DOC_PHONG_MAX, p)) if p > 0 else DOC_PHONG_MIN
    return max(DOC_BAND_MIN, min(DOC_BAND_MAX, round(DOC_BAND_MIN * p / 100 / 2) * 2))


def doc_dai_vi_tri(doc_phong) -> tuple[int, int]:
    """(đỉnh, đáy) px của dải video trong khung dọc 1080×1920 (đặt giữa)."""
    cao = doc_band_cao(doc_phong)
    return (DOC_H - cao) // 2, (DOC_H + cao) // 2


def write_ass_cta(text, ass_path, play_w, play_h, tieude="", dinh_dai=None, day_dai=None):
    """Ghi .ass chữ quanh dải video khung dọc: `tieude` TRÊN dải (đáy chữ ở dinh_dai −
    TD_CACH), `text` DƯỚI dải (đỉnh ở day_dai + CTA_CACH; "đậm / nhỏ" ngăn bằng " / ").
    Phần nào rỗng thì bỏ phần đó."""
    sach = lambda t: re.sub(r"[{}\\]", "", str(t or "")).strip()   # noqa: E731
    co_td = max(12, round(play_w * TD_CO))
    co = max(12, round(play_w * CTA_CO))
    co_phu = max(12, round(co * CTA_CO_PHU))
    dinh_dai = int(dinh_dai if dinh_dai is not None else play_h * 0.3)
    day_dai = int(day_dai if day_dai is not None else play_h * 0.7)
    le_td = max(0, play_h - dinh_dai + TD_CACH)          # \an2: MarginV tính từ đáy
    le_cta = max(0, day_dai + CTA_CACH)                  # \an8: MarginV tính từ đỉnh
    events = []
    td = sach(tieude)
    if td:
        events.append(f"Dialogue: 5,0:00:00.00,9:59:59.00,TieuDe,,0,0,0,,{td}")
    dong = [sach(d) for d in str(text or "").split(" / ")]
    dong = [d for d in dong if d]
    if dong:
        phan = [dong[0]]
        for d in dong[1:]:
            # Dòng nhỏ hơn, không đậm, trắng ngà — cùng một event để xếp chồng đúng
            # dù dòng đậm phải ngắt làm hai.
            phan.append(("{\\fs%d\\b0\\c&H00E8E8E8&}" % co_phu) + d)
        events.append("Dialogue: 5,0:00:00.00,9:59:59.00,CTA,,0,0,0,," + "\\N".join(phan))
    Path(ass_path).write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_w}
PlayResY: {play_h}
ScaledBorderAndShadow: yes
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, \
BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, \
BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TieuDe,{TD_FONT},{co_td},{TD_MAU},{TD_MAU},&H00000000,&H80000000,\
-1,0,0,0,100,100,0,0,1,4,2,2,36,36,{le_td},1
Style: CTA,{CTA_FONT},{co},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,\
-1,0,0,0,100,100,0,0,1,3,1,8,36,36,{le_cta},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n", encoding="utf-8")
    return ass_path


def tieude_tu_seo(seo_json) -> str:
    """Tiêu đề ngắn trong <B>_seo.json (title_ngan, không kèm '| tên kênh'); rỗng nếu chưa
    có SEO — bản dọc vẫn dựng, dòng 1 chỉ còn tên kênh."""
    if not seo_json:
        return ""
    try:
        d = json.loads(Path(seo_json).read_text(encoding="utf-8"))
    except Exception:
        return ""
    t = str(d.get("title_ngan") or "").strip()
    if not t:
        t = str(d.get("title") or "").split("|")[0].strip()
    return t


def diem_cat_cuoi_cau(cues, den, pad=0.25):
    """Mốc cắt (giây) cho --den: CUỐI CÂU cuối cùng kết thúc trước mốc `den`, cộng
    thêm `pad` giây nghỉ (không vượt `den`). Không câu nào → cắt cứng tại `den`."""
    ket = [e for _s, e, _t in cues if e <= den]
    if not ket:
        return float(den)
    return min(float(den), max(ket) + pad)


def khung_goc(video):
    """→ (rộng, cao, SAR "num/den" | "") của hình ĐI VÀO filter của ffmpeg.

    SAR (tỉ lệ điểm ảnh) lấy để trả lại sau khi phóng — xem loc_zoom; "" = file
    không ghi. Video quay điện thoại có cờ xoay 90°: ffmpeg tự xoay trước khi
    vào filter nên rộng/cao (và SAR) đổi chỗ cho nhau.
    """
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
         "-of", "json", str(video)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    st = json.loads(r.stdout)["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    try:
        sn, sd = (int(x) for x in str(st.get("sample_aspect_ratio") or "").split(":"))
    except ValueError:
        sn = sd = 0
    xoay = (st.get("tags") or {}).get("rotate") or 0
    for sdl in st.get("side_data_list") or []:
        xoay = sdl.get("rotation", xoay)
    try:
        nam_doc = abs(int(float(xoay))) % 180 == 90
    except (TypeError, ValueError):
        nam_doc = False
    if nam_doc:
        w, h, sn, sd = h, w, sd, sn
    return w, h, (f"{sn}/{sd}" if sn > 0 and sd > 0 else "")


def loc_zoom(zoom, zoom_y=0, w=0, h=0, sar=""):
    """Chuỗi filter PHÓNG TO: phóng (1 + zoom/100) lần rồi cắt về ĐÚNG khung cũ w×h.

    w, h = cỡ khung của hình đi vào filter (burn() đo bằng khung_goc) — phải là
    SỐ CỤ THỂ. Bản trước để ffmpeg tự tính bằng biểu thức trunc(iw/z/2)*2: số
    thực làm hụt khung (528/1.1 = 479,99999… → 478), video 854×480 phóng 10%
    ra 852×478 — không còn đúng cỡ lẫn tỉ lệ của video gốc (user báo
    24/11/2026). Giờ cỡ phóng tính bằng SỐ NGUYÊN, làm tròn LÊN số chẵn (luôn
    ≥ khung gốc) rồi crop đúng w:h; cạnh lẻ hạ xuống chẵn (yuv420p/libx264 từ
    chối cạnh lẻ).

    sar ("num/den", rỗng = file không ghi): hai cạnh làm tròn chẵn nên không
    phóng đều tuyệt đối → filter scale tự sửa SAR để giữ tỉ lệ hiển thị, video
    ra mang một SAR lạ (21142:21105). setsar trả lại đúng SAR gốc: khung ra
    giống khung vào cả cỡ lẫn tỉ lệ, chỉ nội dung là to hơn.

    zoom_y (−100…+100, 19/11/2026 — thanh "vị trí dọc" của khung 🎛 Chỉnh trước):
    dời CỬA SỔ CẮT theo chiều dọc trong phần hình dôi ra do phóng. 0 = cắt giữa;
    +100 = hình dịch LÊN hết cỡ (mép trên mất hết phần dôi, lộ trọn mép dưới);
    −100 = hình dịch XUỐNG hết cỡ (đẩy mép dưới — chỗ sub gốc — ra ngoài
    khung). Không phóng thì không có phần dôi nào để dời → zoom_y vô nghĩa.
    """
    w, h = int(w) // 2 * 2, int(h) // 2 * 2
    if w < 2 or h < 2:
        raise ValueError(f"loc_zoom cần cỡ khung của video (w, h) — nhận {w}×{h}")
    pt = 100 + max(0, int(zoom))

    def _phong(canh):                       # canh × pt/100, làm tròn LÊN số chẵn
        n = -(-canh * pt // 100)
        return n + n % 2

    sw, sh = _phong(w), _phong(h)
    k = max(-100, min(100, int(zoom_y or 0))) / 100
    x, y = (sw - w) // 2, round((sh - h) / 2 * (1 + k))
    loc = f"scale={sw}:{sh}:flags=lanczos,crop={w}:{h}:{x}:{y}"
    if sar:
        # max=: setsar mặc định rút gọn tử/mẫu về ≤ 100 — 3844/3843 thành 1/1, lại lệch gốc.
        loc += f",setsar=sar={sar}:max={max(int(n) for n in str(sar).split('/'))}"
    return loc


def y_sau_zoom(y, h, zoom, zoom_y=0):
    """Toạ độ dọc `y` (pixel gốc, khung cao h) nằm ở đâu SAU bước loc_zoom (phóng rồi cắt
    về khung cũ, dời theo zoom_y). Không phóng thì trả nguyên. Dùng để đặt sub Việt đúng
    lên dải mờ che sub gốc — dải ấy được vẽ TRƯỚC khi phóng nên cũng trôi theo."""
    z = max(0, int(zoom or 0))
    if not z or not h:
        return float(y)
    pt = 100 + z
    sh = -(-int(h) * pt // 100)
    sh += sh % 2
    k = max(-100, min(100, int(zoom_y or 0))) / 100
    yoff = round((sh - int(h)) / 2 * (1 + k))
    return float(y) * sh / int(h) - yoff


def doc_vung(chuoi, w, h):
    """Cờ --vung → dict vùng che. 'y0:y1' = dải phủ HẾT bề ngang (như trước giờ);
    'y0:y1:x0:x1' = thêm mép trái/phải (20/11/2026 — lớp che hẹp hơn bề ngang, chỉnh ở
    khung 🎛 Chỉnh trước). Mép ngang kẹp vào khung hình; phủ hết thì bỏ x0/x1 cho lệnh
    ffmpeg y như cũ. Sai dạng → ValueError."""
    so = [int(x) for x in str(chuoi).split(":")]
    if len(so) not in (2, 4):
        raise ValueError("cần 2 số (y0:y1) hoặc 4 số (y0:y1:x0:x1)")
    vung = {"y0": so[0], "y1": so[1], "w": int(w), "h": int(h)}
    if len(so) == 4:
        x0, x1 = max(0, so[2]), min(int(w), so[3])
        if x1 - x0 < 2:
            raise ValueError(f"mép ngang x0:x1 = {so[2]}:{so[3]} không hợp lệ (khung rộng {w}px)")
        if x0 > 0 or x1 < int(w):
            vung["x0"], vung["x1"] = x0, x1
    return vung


def doc_hinhdan_arg(v: str):
    """--hinhdan "FILE.png:x:y:w" → (Path, x, y, w) hay None. Tách từ PHẢI (đường dẫn Windows
    có "C:")."""
    v = (v or "").strip().strip('"')
    if not v:
        return None
    phan = v.rsplit(":", 3)
    if len(phan) != 4:
        return None
    try:
        x, y, w = (int(float(t)) for t in phan[1:])
    except ValueError:
        return None
    p = Path(phan[0])
    if w < 8 or not p.is_file():
        return None
    return (p, max(0, x), max(0, y), w)


def doc_logo_vitri_arg(v: str):
    """--logo-vitri "X:Y:W" (07/12/2026, khung 🎛 kéo thả logo kênh) → (x, y, w) PHẦN TRĂM
    hay None. x, y = góc trái trên của logo tính theo % bề ngang / chiều cao KHUNG THÀNH
    PHẨM (bản dọc: theo DẢI VIDEO giữa khung), w = bề rộng logo theo % bề ngang. Không
    hợp lệ → None (= góc phải trên như cũ)."""
    v = (v or "").strip().strip('"')
    if not v:
        return None
    phan = v.split(":")
    if len(phan) != 3:
        return None
    try:
        x, y, w = (float(t.replace(",", ".")) for t in phan)
    except ValueError:
        return None
    if not (0 <= x <= 100 and 0 <= y <= 100 and 1 <= w <= 100):
        return None
    return (x, y, w)


def loc_che(vung, bat=""):
    """Chuỗi filter LÀM MỜ vùng che: tách hình, cắt đúng vùng, gblur, dán lại chỗ cũ.
    Không có x0/x1 → cắt cả bề ngang (crop=iw…, overlay=0:…) — đúng chuỗi cũ từng ký tự.
    Có x0/x1 → chỉ mờ khoảng ngang đó; mép trái và bề rộng làm tròn xuống số CHẴN (hình
    yuv420p lấy mẫu màu 2×2 — cạnh lẻ thì ffmpeg tự làm tròn, dải lệch 1px so với chỗ dán)."""
    y0, day = int(vung["y0"]), int(vung["y1"]) - int(vung["y0"])
    sigma = max(10, min(30, day // 4))       # blur đủ tan chữ, theo độ dày dải
    x0, rong = 0, "iw"
    if vung.get("x0") is not None and vung.get("x1") is not None:
        x0 = max(0, int(vung["x0"])) // 2 * 2
        rong = max(2, (int(vung["x1"]) - x0) // 2 * 2)
    return (f"split[goc][mo];"
            f"[mo]crop={rong}:{day}:{x0}:{y0},gblur=sigma={sigma}[dai];"
            f"[goc][dai]overlay={x0}:{y0}{bat}")


_FF_TIME = re.compile(r"\btime=\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)")


def thoi_luong(video) -> float:
    """Thời lượng (giây) của file media theo ffprobe; lỗi → 0."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        return max(0.0, float(r.stdout.strip() or 0))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def chay_ffmpeg(cmd, cwd, tong_s: float = 0.0) -> int:
    """Chạy ffmpeg và đổi dòng -stats (time=hh:mm:ss) thành '⏳ xx.x%  [mm:ss]' in ra stdout
    (06/12/2026, user: tập lớn phải thấy bước ④ đã dựng tới đâu ở bảng web — server đọc % từ
    vài dòng cuối). Dòng stderr khác (cảnh báo, lỗi) in nguyên. tong_s = độ dài ĐẦU RA (giây);
    0 = không biết → chỉ in mốc thời gian. Trả mã thoát."""
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace")
    import time as _t
    moc = 0.0
    for line in p.stderr:                      # text mode: '\r' của -stats cũng tách dòng
        m = _FF_TIME.search(line)
        if m:
            if _t.monotonic() - moc < 1.0:     # mỗi giây một dòng là đủ, khỏi ngập log
                continue
            moc = _t.monotonic()
            s = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            mm, ss = divmod(int(s), 60)
            if tong_s > 0:
                print(f"⏳ {min(100.0, s / tong_s * 100):5.1f}%  [{mm:02d}:{ss:02d}/{int(tong_s) // 60:02d}:{int(tong_s) % 60:02d}] đã dựng",
                      flush=True)
            else:
                print(f"⏳ đã dựng tới [{mm:02d}:{ss:02d}]", flush=True)
        elif line.strip() and not line.startswith(("frame=", "size=")):
            print(line.rstrip(), flush=True)
    return p.wait()


def burn(video, out_path, ass_path=None, audio=None, force_cpu=False, vung=None,
         zoom=0, doc=False, nhac=None, nhac_db=-18.0, logo=None, khung_vien=None,
         goc_db=None, goc_norm=False, tts_db=0.0, che_khoang=None, luuy_ass=None,
         zoom_y=0, den=None, doc_phong=0, cta_ass=None, toc_do=1.0, lat=False, hinhdan=None,
         logo_vitri=None):
    """Dựng video kết quả. Các phần đều tuỳ chọn, bỏ hết cũng chạy:
    `logo_vitri` (07/12/2026, kéo thả logo ở khung 🎛): (x, y, w) PHẦN TRĂM — logo đặt góc
    trái trên tại (x% bề ngang, y% chiều cao) khung thành phẩm, rộng w% bề ngang; bản DỌC
    tính theo DẢI VIDEO (x, y, w theo dải 1080×cao, y cộng thêm đỉnh dải). None = góc
    phải trên rộng 12% như cũ.
    `hinhdan` (06/12/2026, 🏷 hình dán che logo ở khung 🎛): (png, x, y, w) — PNG dán SUỐT CẢ
    BÀI tại (x, y) pixel hình gốc, thu về rộng w; đè SAU che mờ, TRƯỚC phóng/dọc nên che
    được logo gốc và đi theo hình khi phóng; không bị lật khi --lat (hflip đứng đầu chuỗi).
    `lat` (06/12/2026, ↔ Lật ngang ở khung 🎛 Chỉnh trước): hflip — hình soi gương trái↔phải,
    làm ĐẦU chuỗi (trước che mờ: toạ độ dải che user kéo trên khung xem trước đã lật nên
    tính trong hình đã lật); chữ / logo / khung viền vẽ sau nên không bị lật.

    `den` → chỉ dựng `den` giây ĐẦU theo thời gian NGUỒN (bản Short / bản <1h), None = trọn.
    `toc_do` → tăng tốc cả hình lẫn tiếng (setpts + atempo, giữ cao độ), 1.0 = như cũ;
    05/12/2026 user muốn bản dọc chạy 1,15×. Chữ đốt TRƯỚC khi đổi tốc nên vẫn khớp.
    `doc_phong` (% phóng, chỉ khung dọc) → PHÓNG dải video: 100 = vừa bề ngang, không cắt;
    115 mặc định; 178 = dải vuông 1080×1080 cắt hai mép (như bản dọc myvoice) — xem doc_band_cao.
    `cta_ass` → file .ass KHỐI CHỮ tiêu đề + kêu gọi dưới dải (write_ass_cta), vẽ sau dòng lưu ý.

    `ass_path` → vẽ cứng phụ đề (None = không vẽ chữ nào).
    `vung` (dict y0/y1 của timvungsub) → LÀM MỜ dải đó suốt video để che sub
    gốc đốt sẵn, rồi mới vẽ sub Việt đè lên trên dải mờ (None = không che).
    `che_khoang` → [(a, b)…] giây: CHỈ che mờ trong các khoảng này (lúc có
    tiếng gốc, xem timvungsub.khoang_co_tieng); ngoài khoảng hình giữ nguyên
    nét (None/[] = che suốt video).
    `audio` → THAY tiếng bằng file này (None = giữ tiếng gốc).
    `zoom` → PHÓNG TO video nền bấy nhiêu % (20 = to gấp 1.2 lần) rồi cắt về
    ĐÚNG khung cũ (cùng cỡ, cùng tỉ lệ — xem loc_zoom) — mép hình mất bớt, độ
    phân giải không đổi; `zoom_y` dời hình lên/xuống trong phần dôi ra.
    `doc` → dựng KHUNG DỌC 9:16 (1080×1920): video nằm giữa, hai dải trên dưới
    là chính nó phóng to + làm mờ (nếp TikTok/Shorts quen mắt) — chữ vẽ SAU
    nên .ass phải soạn theo khung 1080×1920.
    `nhac` → trộn NHẠC NỀN này dưới tiếng chính, âm lượng `nhac_db` dB (âm là
    nhỏ hơn tiếng chính; nhạc ngắn tự lặp lại cho phủ hết video).
    `goc_db`/`goc_norm` → TIẾNG GỐC của video (kéo thanh âm lượng kiểu CapCut):
    goc_db là mức dB (0 = nguyên mức, âm = nhỏ đi), goc_norm chuẩn hoá tiếng
    gốc về -23 LUFS (EBU R128) TRƯỚC khi áp dB — nguồn to nhỏ thất thường vẫn
    ra một mức đều. Có `audio`: goc_db=None giữ nếp cũ (tiếng gốc TẮT hẳn),
    có số thì TRỘN tiếng gốc dưới giọng đọc ở mức đó (kiểu thuyết minh).
    Không `audio`: chỉnh thẳng tiếng gốc (None + không norm = copy như cũ).
    `tts_db` → GIỌNG ĐỌC (file `audio`) — kênh chỉnh ĐỘC LẬP với tiếng gốc: chỉnh
    thêm bấy nhiêu dB (0 = như cũ; tăng (+) thì tự chặn đỉnh kẻo vỡ tiếng). KHÔNG
    chuẩn hoá độ to giọng đọc (loudnorm −14 LUFS gỡ hẳn 10/11/2026 — giữ mức bước ③).
    `logo` → đóng ảnh PNG này (logo kênh) ở góc phải trên suốt video, rộng
    ~12%% khung; nền trong suốt của PNG giữ nguyên.
    `khung_vien` → đè ảnh PNG KHUNG VIỀN này (lòng trong suốt, vẽ bằng
    kenh_thietke.py) lên TOÀN khung hình suốt video: scale đúng cỡ khung thành
    phẩm rồi overlay 0:0 — nằm TRÊN hình nhưng DƯỚI chữ, nên viền không che mất
    phụ đề; có khung thì logo lùi vào trong thêm để không đè lên dải viền.
    `luuy_ass` → file .ass DÒNG LƯU Ý góc trái trên (write_ass_luuy) — vẽ sau
    phụ đề, trước logo; phải nằm CÙNG thư mục với video kết quả (cwd của ffmpeg)
    và tên không dính ký tự đặc biệt của filtergraph.

    Không vẽ sub, không che mờ, không zoom, không dọc, không logo/khung, không
    dòng lưu ý = hình không đổi pixel nào → -c:v copy (ghép lại tiếng thôi):
    nhanh, không mất chất lượng.

    Thứ tự filter CÓ CHỦ Ý: che mờ trước (toạ độ dải do timvungsub dò trên
    hình GỐC) → zoom → đổi khung dọc → đè khung viền → vẽ chữ → dòng lưu ý →
    đóng logo (khung, chữ, logo vẽ SAU nên không bị phóng/cắt theo, nằm đúng vị
    trí đã ngắm ở ảnh xem thử).

    Mô phỏng burn_subs của video_gansub (NVENC ưu tiên, lỗi tự lùi CPU) nhưng
    thêm được nhánh thay audio nên viết lại cmd ở đây.
    """
    # Tên file dính ký tự ĐẶC BIỆT của filtergraph (' , ; [ ] =) — như dấu '
    # trong "Can't" — thì ffmpeg nuốt/hiểu sai ký tự đó và đi mở một tên khác
    # ("Unable to open … Cant …"). Escape hai tầng của ffmpeg rất dễ trật, nên
    # chép .ass sang tên tạm an toàn cùng thư mục rồi vẽ từ bản đó, xong xoá.
    tmp_ass = None
    if ass_path and re.search(r"[\\'\[\],;:=]", ass_path.name):
        tmp_ass = ass_path.with_name(f"~sub_{os.getpid()}.ass")
        tmp_ass.write_bytes(ass_path.read_bytes())
    # fontsdir: kho font riêng myvideo/fonts (Anton, Bangers…) — không cần cài font.
    sub_vf = (f"subtitles={(tmp_ass or ass_path).name}"
              f"{kieusub.fontsdir_arg(ass_path.parent)}"
              if ass_path else "")
    parts = ["hflip"] if lat else []
    if vung:
        # enable= theo khoảng có tiếng: ngoài khoảng overlay tắt → khung đi
        # thẳng, không mờ. Biểu thức dài (nhiều khoảng) → build_cmd tự chuyển
        # filtergraph sang file script, khỏi vướng trần dòng lệnh Windows.
        bat = (f":enable='{timvungsub.bieu_thuc_enable(che_khoang)}'"
               if che_khoang else "")
        parts.append(loc_che(vung, bat))
    # Cỡ khung + SAR của hình gốc: phóng to cần số cụ thể để cắt về ĐÚNG khung
    # cũ; logo / khung viền cần cỡ khung thành phẩm.
    kw = kh = 0
    sar_goc = ""
    if zoom or logo or khung_vien:
        kw, kh, sar_goc = khung_goc(video)
    n_truoc_zoom = len(parts)           # hình dán chen vào ĐÂY (sau che mờ, trước phóng) — xem build_cmd
    if zoom:
        # Phóng z lần rồi cắt về khung cũ — giữa, hoặc lệch dọc theo zoom_y.
        kw, kh = kw // 2 * 2, kh // 2 * 2
        parts.append(loc_zoom(zoom, zoom_y, kw, kh, sar_goc))
    if doc:
        # Khung DỌC 1080×1920: nền = chính video phóng phủ kín + gblur, video
        # thật đặt GIỮA. Phóng 100%: scale ngang 1080, không cắt mất gì; hơn 100%: phóng
        # tới chiều cao dải (doc_band_cao) rồi cắt 1080 px GIỮA — hai mép mất bớt, hình
        # to hơn trên màn điện thoại (user chốt 05/12/2026: 115%).
        cao = doc_band_cao(doc_phong)
        fg = (f"[chinh]scale=-2:{cao}:flags=lanczos,crop=w='min(iw,{DOC_W})':h={cao}[fg];"
              if cao > DOC_BAND_MIN else f"[chinh]scale={DOC_W}:-2:flags=lanczos[fg];")
        parts.append(
            "split[nen][chinh];"
            f"[nen]scale={DOC_W}:{DOC_H}:force_original_aspect_ratio=increase,"
            f"crop={DOC_W}:{DOC_H},gblur=sigma=28[bg];"
            + fg +
            "[bg][fg]overlay=(W-w)/2:(H-h)/2")
    pre_vf = ",".join(parts)            # che mờ → zoom → dọc (TRƯỚC khung viền + chữ)
    luuy_vf = f"subtitles={Path(luuy_ass).name}" if luuy_ass else ""
    cta_vf = f"subtitles={Path(cta_ass).name}" if cta_ass else ""
    toc = float(toc_do or 1.0)
    nhanh_v = f"setpts=PTS/{toc:g}" if abs(toc - 1.0) > 1e-6 else ""
    nhanh_a = f"atempo={toc:g}" if nhanh_v else ""
    vf = ",".join(parts + [f for f in (sub_vf, luuy_vf, cta_vf, nhanh_v) if f])

    # Logo / khung viền cần cỡ khung THÀNH PHẨM: dọc = 1080×1920 cố định, còn
    # lại là cỡ gốc (phóng to cắt về đúng khung gốc nên không đổi cỡ).
    logo_w = pad = cw = ch = 0
    if logo or khung_vien:
        cw, ch = (1080, 1920) if doc else (kw, kh)
        logo_w = max(48, round(cw * 0.12 / 2) * 2)
        if logo_vitri:
            # Kéo thả ở khung 🎛: bề rộng theo % bề ngang (dọc: % bề ngang dải = DOC_W).
            logo_w = max(8, round(cw * logo_vitri[2] / 100 / 2) * 2)
        pad = max(12, cw // 100)
        if khung_vien:
            # Có khung viền: logo lùi vào trong (~4,5% cạnh ngắn) khỏi đè dải viền.
            pad = max(pad, round(min(cw, ch) * 0.045))

    # Chuỗi filter GIỌNG ĐỌC: KHÔNG chuẩn hoá (loudnorm −14 LUFS gỡ hẳn 10/11/2026 — giữ
    # nguyên mức audio bước ③; anull để chuỗi filter phía sau vẫn hợp lệ), chỉ chỉnh thêm
    # tts_db. Tăng (+dB) thì chặn đỉnh — limiter chỉ cắn khi chạm trần, giảm thì vô hại.
    LOUD = "anull"
    if tts_db:
        LOUD += f",volume={float(tts_db):g}dB"
        if float(tts_db) > 0:
            LOUD += ",alimiter=limit=0.84:level=false"

    # Filtergraph dài quá (che mờ theo hàng trăm khoảng có tiếng) thì ghi ra
    # file và đưa ffmpeg bằng -filter_script / -filter_complex_script — dòng
    # lệnh Windows có trần ~32k ký tự. Ngắn thì đưa thẳng như xưa.
    fc_file = Path(out_path).with_name(f"~fc_{os.getpid()}.txt")

    def _loc_hinh(co_thang: str, co_file: str, graph: str) -> list[str]:
        if len(graph) <= 8000:
            return [co_thang, graph]
        fc_file.write_text(graph, encoding="utf-8")
        return [co_file, str(fc_file)]

    def build_cmd(gpu):
        codec = (["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "19"]
                 if gpu else ["-c:v", "libx264", "-preset", "medium", "-crf", "18"])
        cmd = ["ffmpeg", "-y", "-i", str(Path(video).resolve())]
        ai_tts = ai_nhac = vi_logo = vi_khung = None
        n = 1
        if audio:
            cmd += ["-i", str(Path(audio).resolve())]
            ai_tts, n = n, n + 1
        if nhac:
            # -stream_loop -1: nhạc ngắn tự lặp cho phủ hết video; amix
            # duration=first chốt độ dài theo tiếng chính nên không kéo lê.
            cmd += ["-stream_loop", "-1", "-i", str(Path(nhac).resolve())]
            ai_nhac, n = n, n + 1
        if logo:
            # Ảnh tĩnh chỉ có 1 khung hình — overlay mặc định (eof_action=repeat)
            # giữ khung đó suốt video nên không cần -loop.
            cmd += ["-i", str(Path(logo).resolve())]
            vi_logo, n = n, n + 1
        if khung_vien:
            cmd += ["-i", str(Path(khung_vien).resolve())]
            vi_khung, n = n, n + 1
        vi_hd = None
        if hinhdan:
            cmd += ["-i", str(Path(hinhdan[0]).resolve())]
            vi_hd, n = n, n + 1

        fc, maps, out_a, out_v = [], [], [], []
        # ── Tiếng: TTS (giữ mức bước ③, không loudnorm) ± tiếng gốc ± nhạc ──
        # Chuỗi filter TIẾNG GỐC: chuẩn hoá -23 LUFS (EBU R128) trước — nguồn
        # to nhỏ thất thường vẫn ra một mức — rồi mới áp goc_db dB (kéo kiểu
        # CapCut); tăng (+dB) thì chặn đỉnh -1.5 dBFS như kênh giọng đọc kẻo
        # vỡ tiếng. loudnorm trả mẫu 192kHz nên phải aresample lại.
        goc_af = ",".join((["loudnorm=I=-23:TP=-2:LRA=7"] if goc_norm else [])
                          + ([f"volume={float(goc_db):g}dB"] if goc_db else [])
                          + (["alimiter=limit=0.84:level=false"]
                             if goc_db and float(goc_db) > 0 else [])
                          + ["aresample=48000"])
        mix_goc = ai_tts is not None and goc_db is not None   # gốc LÓT dưới TTS
        loc_goc = ai_tts is None and (goc_norm or bool(goc_db))  # chỉnh thẳng gốc
        if ai_nhac is not None or mix_goc:
            # amix normalize=0: KHÔNG tự hạ tiếng chính xuống — các lớp dưới
            # (tiếng gốc/nhạc) đã tự nhỏ bằng volume dB; duration=first ăn
            # theo độ dài tiếng chính.
            srcs = ["[chinh]"]
            fc.append(f"[{ai_tts}:a]{LOUD},aresample=48000[chinh]"
                      if ai_tts is not None
                      else f"[0:a]{goc_af if loc_goc else 'anull'}[chinh]")
            if mix_goc:
                fc.append(f"[0:a]{goc_af}[goc]")
                srcs.append("[goc]")
            if ai_nhac is not None:
                fc.append(f"[{ai_nhac}:a]volume={float(nhac_db):g}dB[bg]")
                srcs.append("[bg]")
            fc.append("".join(srcs)
                      + f"amix=inputs={len(srcs)}:duration=first:normalize=0"
                      + (f",{nhanh_a}" if nhanh_a else "") + "[aout]")
            maps += ["-map", "[aout]"]
            out_a = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        elif ai_tts is not None:
            # -map (i):a: chỉ lấy audio TTS — tiếng gốc của video TẮT hẳn.
            maps += ["-map", f"{ai_tts}:a"]
            out_a = ["-af", LOUD + (f",{nhanh_a}" if nhanh_a else ""),
                     "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
        elif loc_goc:
            # Giữ tiếng gốc nhưng chuẩn hoá/giảm dB → mã hoá lại MỖI audio;
            # hình không đụng gì vẫn -c:v copy như cũ (nhanh, không mất nét).
            maps += ["-map", "0:a"]
            out_a = ["-af", goc_af + (f",{nhanh_a}" if nhanh_a else ""),
                     "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
        else:
            if vi_logo is not None or vi_khung is not None or vi_hd is not None or nhanh_a:
                # Nhánh logo/khung/hình dán map hình bằng [vout] → ffmpeg TẮT chọn stream
                # tự động, phải map tiếng gốc vào tay kẻo video MẤT TIẾNG.
                maps += ["-map", "0:a?"]
            # Đổi tốc độ thì tiếng gốc cũng phải mã hoá lại (atempo), không copy được.
            out_a = (["-af", nhanh_a, "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
                     if nhanh_a else ["-c:a", "copy"])
        # ── Hình: che mờ → zoom → dọc → [khung viền] → chữ → [lưu ý] → [logo] ─
        # Ảnh PNG là input riêng nên phải đi filter_complex; khung đè TRƯỚC chữ
        # (chữ nằm trên viền), logo đè sau cùng. Nhãn trung gian v0..v3, cuối
        # cùng `null` chỉ để gắn tên [vout] cho -map.
        if vi_logo is not None or vi_khung is not None or vi_hd is not None:
            cur = "[0:v]"
            if vi_hd is not None:
                # 🏷 Hình dán: [hflip, che mờ] → dán PNG tại (x, y) rộng w → [phóng, dọc].
                pre1 = ",".join(parts[:n_truoc_zoom])
                pre2 = ",".join(parts[n_truoc_zoom:])
                if pre1:
                    fc.append(f"{cur}{pre1}[va]")
                    cur = "[va]"
                _png, hx, hy, hw = hinhdan
                fc += [f"[{vi_hd}:v]scale={max(2, int(hw) // 2 * 2)}:-1:flags=lanczos[hd]",
                       f"{cur}[hd]overlay={int(hx)}:{int(hy)}:format=auto[vb]"]
                cur = "[vb]"
                if pre2:
                    fc.append(f"{cur}{pre2}[v0]")
                    cur = "[v0]"
            elif pre_vf:
                fc.append(f"{cur}{pre_vf}[v0]")
                cur = "[v0]"
            if vi_khung is not None:
                fc += [f"[{vi_khung}:v]scale={cw}:{ch}:flags=lanczos[kh]",
                       f"{cur}[kh]overlay=0:0[v1]"]
                cur = "[v1]"
            if sub_vf:
                fc.append(f"{cur}{sub_vf}[v2]")
                cur = "[v2]"
            if luuy_vf:
                fc.append(f"{cur}{luuy_vf}[v2b]")
                cur = "[v2b]"
            if cta_vf:
                fc.append(f"{cur}{cta_vf}[v2c]")
                cur = "[v2c]"
            if vi_logo is not None:
                # Khung dọc: logo vào góc phải trên CỦA DẢI VIDEO (không có viền ở đó
                # nên lề 3% bề ngang), khung ngang: góc phải trên khung như cũ.
                if logo_vitri:
                    # Vị trí kéo thả (07/12/2026): toạ độ TUYỆT ĐỐI góc trái trên. Bản dọc:
                    # x/w theo bề ngang dải (= khung), y theo chiều cao dải + đỉnh dải.
                    px, py, _pw = logo_vitri
                    if doc:
                        dinh = doc_dai_vi_tri(doc_phong)[0]
                        lx = round(DOC_W * px / 100)
                        ly = dinh + round(doc_band_cao(doc_phong) * py / 100)
                    else:
                        lx, ly = round(cw * px / 100), round(ch * py / 100)
                    o_lg = f"{lx}:{ly}"
                else:
                    if doc:
                        le_tr = round(DOC_W * DOC_LE_TRONG)
                        lx, ly = le_tr, doc_dai_vi_tri(doc_phong)[0] + le_tr
                    else:
                        lx = ly = pad
                    o_lg = f"W-w-{lx}:{ly}"
                fc += [f"[{vi_logo}:v]scale={logo_w}:-1[lg]",
                       f"{cur}[lg]overlay={o_lg}[v3]"]
                cur = "[v3]"
            fc.append(f"{cur}{nhanh_v or 'null'}[vout]")
            maps = ["-map", "[vout]"] + maps
            out_v = [*codec, "-pix_fmt", "yuv420p"]
        elif vf:
            if fc:
                # Đã có filter_complex (nhạc nền): dồn luôn chuỗi hình vào đó —
                # trộn -vf với -filter_complex trong một lệnh là ffmpeg từ chối.
                fc.append(f"[0:v]{vf}[vout]")
                maps = ["-map", "[vout]"] + maps
                out_v = [*codec, "-pix_fmt", "yuv420p"]
            else:
                maps = (["-map", "0:v"] + maps) if maps else []
                out_v = [*_loc_hinh("-vf", "-filter_script:v", vf),
                         *codec, "-pix_fmt", "yuv420p"]
        else:
            maps = (["-map", "0:v"] + maps) if maps else []
            out_v = ["-c:v", "copy"]
        if fc:
            cmd += _loc_hinh("-filter_complex", "-filter_complex_script", ";".join(fc))
        cmd += maps + out_v + out_a
        if ai_tts is not None:
            cmd += ["-shortest"]
        if den:
            # Chỉ dựng `den` giây đầu (Short ≤2:50 / bản <1h) — -t là tuỳ chọn ĐẦU RA
            # nên hình, tiếng, nhạc lặp đều dừng đúng một mốc.
            cmd += ["-t", f"{float(den) / toc:.3f}"]      # -t tính theo thời gian ĐẦU RA
        cmd += ["-movflags", "+faststart", "-stats", "-loglevel", "warning",
                str(Path(out_path).resolve())]
        return cmd

    # cwd = thư mục chứa .ass để filter subtitles= chỉ cần TÊN file (đường dẫn
    # Windows có dấu hai chấm, nhét vào filtergraph là hỏng cú pháp).
    cwd = str((ass_path or Path(out_path)).parent)
    if not vf and not logo and not khung_vien:
        print("🎬 Hình giữ nguyên (copy) — chỉ ghép lại tiếng.")
        return subprocess.run(build_cmd(False), cwd=cwd).returncode == 0
    use_gpu = (not force_cpu) and has_nvenc()
    print("🎬 Encode:", "GPU (h264_nvenc)" if use_gpu else "CPU (libx264)")
    # Độ dài ĐẦU RA để quy time= của ffmpeg ra %: nguồn / tốc độ, cắt ở --den nếu có.
    tong_ra = thoi_luong(video) / float(toc_do or 1.0)
    if den:
        tong_ra = min(tong_ra, float(den) / float(toc_do or 1.0)) if tong_ra else float(den) / float(toc_do or 1.0)
    try:
        rc = chay_ffmpeg(build_cmd(use_gpu), cwd, tong_ra)
        if rc != 0 and use_gpu:
            print("   GPU lỗi, chuyển sang CPU (libx264)…")
            rc = chay_ffmpeg(build_cmd(False), cwd, tong_ra)
        return rc == 0
    finally:
        for p in (tmp_ass, fc_file):
            if p is not None:
                try:
                    p.unlink()
                except OSError:
                    pass


def ghep_outro(main_mp4, outro_mp4):
    """Nối OUTRO (kêu gọi đăng ký…) vào cuối video thành phẩm, TẠI CHỖ.

    Cách nối giữ chất lượng: KHÔNG encode lại video chính (đã tốn cả buổi dựng
    và encode thêm lượt nữa là mất chất) — chỉ encode outro (ngắn) sang đúng
    cỡ khung / fps / mẫu tiếng của video chính rồi nối bằng concat demuxer
    -c copy. Outro lệch chuẩn cỡ nào cũng tự scale + pad về khớp.

    Lỗi ở bất kỳ khâu nào chỉ cảnh báo và GIỮ NGUYÊN video chính — thiếu outro
    còn hơn hỏng video. Trả về True nếu đã nối được.
    """
    main_mp4, outro_mp4 = Path(main_mp4), Path(outro_mp4)

    def _probe_json(p):
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(p)],
            capture_output=True, text=True, timeout=60)
        import json as _json
        return _json.loads(r.stdout).get("streams", [])

    try:
        vs = next(s for s in _probe_json(main_mp4) if s["codec_type"] == "video")
        au = next((s for s in _probe_json(main_mp4) if s["codec_type"] == "audio"), None)
        w, h = int(vs["width"]), int(vs["height"])
        fps = vs.get("r_frame_rate") or "30"
        sr = int(au["sample_rate"]) if au else 48000
        ch = int(au.get("channels", 2)) if au else 2
        outro_co_tieng = any(s["codec_type"] == "audio" for s in _probe_json(outro_mp4))
    except Exception as e:
        print(f"⚠️ Không đọc được thông số video để ghép outro ({e}) — bỏ qua outro.")
        return False

    folder = main_mp4.parent
    tmp_outro = folder / f"~outro_{os.getpid()}.mp4"
    tmp_main = folder / f"~main_{os.getpid()}.mp4"
    tmp_out = folder / f"~cat_{os.getpid()}.mp4"
    tmp_list = folder / f"~list_{os.getpid()}.txt"
    try:
        # 1) Encode outro về ĐÚNG chuẩn của video chính (concat copy đòi khớp
        #    codec/cỡ/fps/tiếng từng ly). Outro không có tiếng thì độn im lặng.
        cmd = ["ffmpeg", "-y", "-i", str(outro_mp4)]
        if not outro_co_tieng:
            cmd += ["-f", "lavfi", "-i", f"anullsrc=r={sr}:cl={'stereo' if ch >= 2 else 'mono'}"]
        cmd += ["-filter_complex",
                f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p[v]",
                "-map", "[v]", "-map", f"{0 if outro_co_tieng else 1}:a",
                "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                "-c:a", "aac", "-b:a", "192k", "-ar", str(sr), "-ac", str(ch),
                "-shortest", "-loglevel", "error", str(tmp_outro)]
        if subprocess.run(cmd).returncode != 0:
            print("⚠️ Encode outro lỗi — bỏ qua outro.")
            return False
        # 2) Hardlink video chính sang tên tạm KHÔNG dấu — danh sách concat có
        #    tên dính ' là hỏng (cùng họ lỗi filter subtitles); link cứng không
        #    tốn thêm dung lượng. Link không được (khác ổ/quyền) mới phải copy.
        try:
            os.link(main_mp4, tmp_main)
        except OSError:
            import shutil
            shutil.copyfile(main_mp4, tmp_main)
        tmp_list.write_text(f"file '{tmp_main.name}'\nfile '{tmp_outro.name}'\n",
                            encoding="utf-8")
        # 3) Nối -c copy (không encode lại video chính) rồi thay tại chỗ.
        r = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                            "-i", str(tmp_list), "-c", "copy",
                            "-movflags", "+faststart", "-loglevel", "error",
                            str(tmp_out)], cwd=str(folder))
        if r.returncode != 0 or not tmp_out.is_file():
            print("⚠️ Nối outro lỗi — giữ nguyên video chính.")
            return False
        os.replace(tmp_out, main_mp4)
        print(f"🏷 Đã nối outro: {outro_mp4.name}")
        return True
    finally:
        for p in (tmp_outro, tmp_main, tmp_out, tmp_list):
            try:
                p.unlink()
            except OSError:
                pass


def main():
    parser = argparse.ArgumentParser(
        description="Vẽ cứng phụ đề (kiểu khung bo góc của myvoice) vào video.")
    parser.add_argument("video", help="Video nền (thường là …_x0.7.mp4).")
    parser.add_argument("--srt", default="",
                        help="File SRT cần vẽ cứng. BỎ TRỐNG = không vẽ chữ nào "
                             "(video sạch — dùng khi chỉ muốn thay tiếng).")
    parser.add_argument("--audio", default="",
                        help="Thay tiếng bằng file audio này (vd …_vi_audio.wav). "
                             "Bỏ trống = giữ tiếng gốc.")
    parser.add_argument("--out", default="",
                        help="Video kết quả (mặc định <video>_sub.mp4).")
    parser.add_argument("--max-chars", type=int, default=MAX_LINE_CHARS,
                        help=f"Số ký tự tối đa mỗi dòng hiển thị (mặc định {MAX_LINE_CHARS}).")
    parser.add_argument("--kieu", default=kieusub.MACDINH,
                        help="Kiểu phụ đề — tên file JSON trong kho kieusub_mau "
                             f"(mặc định {kieusub.MACDINH}).")
    parser.add_argument("--font", default="",
                        help="Đè font chữ của kiểu (tên family — xem "
                             "kieusub.danh_sach_font). Bỏ trống = font của kiểu.")
    parser.add_argument("--mau", default="",
                        help="Đè MÀU CHỮ của kiểu (RGB hex, vd FFD700; rỗng = "
                             "màu gốc của kiểu — viền/nền giữ nguyên).")
    parser.add_argument("--mau-vien", default="",
                        help="Đè MÀU VIỀN quanh chữ (RGB hex, vd 00E5FF; rỗng = "
                             "viền gốc). Kiểu không có viền thì không thấy gì.")
    parser.add_argument("--cochu", default="",
                        help="Phóng to/thu nhỏ chữ của kiểu, tính bằng %% "
                             "(50-200; rỗng hoặc 100 = giữ cỡ gốc của kiểu).")
    parser.add_argument("--vitri", default="",
                        help="Đáy dòng chữ cách đáy khung bao nhiêu %% chiều cao "
                             "(0-100; rỗng = tự đặt — ngồi trên dải che nếu có, "
                             "không thì lề mặc định của kiểu).")
    parser.add_argument("--dong", type=int, default=2, choices=[1, 2],
                        help="Số DÒNG tối đa mỗi lần hiện chữ (mặc định 2 — như "
                             "ảnh mẫu của kho kiểu). Câu dài hơn thì tách thành "
                             "nhiều lần hiện nối nhau, giờ chia theo số ký tự.")
    parser.add_argument("--zoom", type=int, default=0,
                        help="PHÓNG TO video nền bấy nhiêu %% (vd 20 = to gấp "
                             "1.2 lần) rồi cắt giữa về đúng khung cũ — mép hình "
                             "mất đều bốn phía, độ phân giải giữ nguyên. "
                             "0 = không phóng. Chữ vẽ SAU zoom nên không bị phóng; "
                             "dải che mờ dò trên hình gốc nên vẫn che đúng chỗ.")
    parser.add_argument("--zoom-y", type=int, default=0,
                        help="Đi kèm --zoom: dời hình theo CHIỀU DỌC trong phần dôi ra "
                             "do phóng, -100…+100 (viết liền --zoom-y=-40 cho số âm). "
                             "0 = cắt giữa; số dương = hình dịch LÊN, số âm = hình dịch "
                             "XUỐNG (đẩy mép dưới, chỗ sub gốc, ra ngoài khung).")
    parser.add_argument("--hinhdan", default="",
                        help="🏷 Hình dán che logo: FILE.png:x:y:w — dán PNG suốt cả bài tại (x, y) "
                             "pixel hình gốc, thu về rộng w px; sau che mờ, trước phóng (khung 🎛 "
                             "Chỉnh trước kéo thả rồi lưu, web tự gửi cờ này).")
    parser.add_argument("--lat", action="store_true",
                        help="↔ LẬT NGANG hình (soi gương trái↔phải, ffmpeg hflip) — làm trước che mờ "
                             "và phóng; chữ, logo, khung viền vẽ sau nên không bị lật. Khung 🎛 Chỉnh "
                             "trước có ô bật/tắt và xem trước ngay.")
    parser.add_argument("--khung", default="ngang", choices=["ngang", "doc"],
                        help="doc = dựng bản DỌC 9:16 (1080×1920, video giữa + "
                             "nền chính nó làm mờ trên dưới — kiểu TikTok/Shorts); "
                             "ra <video>_doc.mp4, chữ tự soạn theo khung dọc. "
                             "Mặc định ngang (giữ khung gốc).")
    parser.add_argument("--nhac", default="",
                        help="Trộn NHẠC NỀN này (mp3/wav…) nhỏ dưới tiếng chính, "
                             "tự lặp cho phủ hết video. Bỏ trống = không nhạc.")
    parser.add_argument("--nhac-db", type=float, default=-18.0,
                        help="Âm lượng nhạc nền, dB so với 0 (mặc định -18 — "
                             "nghe rõ tiếng đọc, nhạc chỉ lót nền; -25 là rất nhỏ).")
    parser.add_argument("--goc-db", type=float, default=None,
                        help="Âm lượng TIẾNG GỐC của video, dB (0 = nguyên mức, "
                             "âm = nhỏ đi, dương = to lên có chặn đỉnh -1.5 dB "
                             "— kéo thanh kiểu CapCut). Có --audio: "
                             "bỏ cờ này = tắt tiếng gốc như cũ, có số = TRỘN "
                             "tiếng gốc dưới giọng đọc ở mức đó (vd -15, kiểu "
                             "thuyết minh). Không --audio: chỉnh thẳng tiếng gốc.")
    parser.add_argument("--goc-norm", action="store_true",
                        help="Chuẩn hoá tiếng gốc về -23 LUFS (EBU R128) TRƯỚC "
                             "khi áp --goc-db — nguồn to nhỏ thất thường vẫn ra "
                             "một mức đều.")
    parser.add_argument("--tts-db", type=float, default=0.0,
                        help="Chỉnh GIỌNG ĐỌC (file --audio) thêm bấy nhiêu dB "
                             "(0 = như cũ; âm = nhỏ đi, dương "
                             "= to lên — tăng thì tự chặn đỉnh -1.5 dB). Kênh "
                             "chỉnh ĐỘC LẬP với --goc-db của tiếng gốc.")
    parser.add_argument("--logo", default="",
                        help="Đóng ảnh PNG này (logo kênh) góc phải trên suốt "
                             "video, rộng ~12%% khung. Bỏ trống = không logo.")
    parser.add_argument("--logo-vitri", default="", metavar="X:Y:W",
                        help="Vị trí + cỡ logo kênh kéo thả ở khung 🎛 Chỉnh trước: X:Y = góc "
                             "trái trên theo %% bề ngang : %% chiều cao khung thành phẩm (bản "
                             "dọc: theo dải video), W = bề rộng theo %% bề ngang. Bỏ trống = "
                             "góc phải trên rộng 12%% như cũ.")
    parser.add_argument("--khung-vien", default="",
                        help="Đè ảnh PNG KHUNG VIỀN này (lòng trong suốt, 16:9) lên "
                             "toàn khung hình suốt video — trên hình, dưới chữ. "
                             "Dựng bản dọc (--khung doc) thì tự lấy <tên>_doc.png "
                             "cạnh file nếu có. Bỏ trống = không khung.")
    parser.add_argument("--luuy", action="append", default=[], metavar="DÒNG",
                        help="Ghi DÒNG LƯU Ý này ở góc trái trên suốt video (chữ "
                             "trắng nét mảnh, nhỏ). Lặp cờ để thêm dòng thứ hai, "
                             "tối đa 3 dòng. Không có cờ = không ghi gì.")
    parser.add_argument("--outro", default="",
                        help="Nối video này vào CUỐI video thành phẩm (outro kêu "
                             "gọi đăng ký) — outro được encode khớp chuẩn rồi nối "
                             "-c copy, KHÔNG encode lại video chính.")
    parser.add_argument("--che-sub-goc", action="store_true",
                        help="Tự dò dải sub gốc đốt sẵn rồi LÀM MỜ dải đó suốt video, "
                             "sub Việt đè lên trên dải mờ. Khung dò: 5 khung bốc "
                             "ngẫu nhiên lúc CÓ GIỌNG NÓI theo <video>.srt của bước "
                             "①, khung nào cũng kiểm có chữ (xem timvungsub.py).")
    parser.add_argument("--vung", default="",
                        help="Ghi đè vùng che bằng tay: 'y0:y1' theo pixel video "
                             "(vd 920:1010) — dùng khi tự dò bị lệch. Thêm mép "
                             "trái:phải 'y0:y1:x0:x1' (vd 920:1010:300:1620) để lớp "
                             "che KHÔNG phủ hết bề ngang.")
    parser.add_argument("--che-khe", type=float, default=timvungsub.KHE_KHONG_CHE,
                        help="Chỉ che mờ LÚC CÓ TIẾNG GỐC (theo <video>.srt của "
                             "bước ①): khe không thoại dài hơn bấy nhiêu giây thì "
                             "KHÔNG che, hình giữ nguyên nét — cảnh võ thuật / "
                             "không thoại thường không có hardsub (mặc định 1). "
                             "0 = che suốt video như cũ.")
    # 05/12/2026 — bản Short / bản <1h cho TikTok, Facebook (web/steps.py xếp sau bước ④):
    parser.add_argument("--den", type=float, default=0.0, metavar="GIÂY",
                        help="chỉ dựng tới mốc này, cắt ở CUỐI CÂU (câu cuối của --srt "
                             "kết thúc trước mốc, +0,25s nghỉ); video ngắn hơn mốc thì "
                             "dựng trọn. 0 = trọn video. Vd 170 (Short ≤2:50), 3300 (<1h).")
    parser.add_argument("--doc-phong", type=int, default=0, metavar="%",
                        help="khung dọc: PHÓNG dải video theo %% — 100 (hoặc 0) = vừa bề ngang "
                             "1080 (dải 1080×608, không cắt), 115 = cao 699 cắt hai mép, tối đa "
                             "178 = dải vuông 1080×1080 (như bản dọc myvoice).")
    parser.add_argument("--cta", default="", metavar="CHỮ",
                        help="chữ DƯỚI dải video (chỉ khung dọc): 'dòng đậm / dòng nhỏ' ngăn bằng "
                             "' / ', vd 'YTB @HaiCauVietSubx / Link full ở bình luận' (rỗng = không vẽ).")
    # --kenh: cờ của bản steps.py trung gian chiều 05/12/2026 (server chưa khởi động lại
    # vẫn gửi) — nhận rồi bỏ qua, kẻo bước dựng bản dọc đổ vì "unrecognized arguments".
    parser.add_argument("--kenh", default="", help=argparse.SUPPRESS)
    parser.add_argument("--toc-do", type=float, default=1.0, metavar="X",
                        help="tăng tốc cả hình lẫn tiếng X lần (1.0 = như cũ, 1.15 = nhanh 15%%; "
                             "giữ cao độ giọng). --den tính theo độ dài ĐẦU RA sau khi tăng tốc.")
    parser.add_argument("--seo-json", default="", metavar="FILE",
                        help="<B>_seo.json để lấy tiêu đề ngắn in TO TRÊN dải video (thiếu = không in).")
    parser.add_argument("--vao-done", action="store_true",
                        help="dựng xong đưa file ra vào DONE/ cùng thư mục (doan.don_vao_done) "
                             "— cho các bước không đi qua chay_doan.py.")
    parser.add_argument("--cpu", action="store_true",
                        help="Ép encode CPU — dùng khi GPU đang bận việc khác.")
    args = parser.parse_args()

    video = Path(args.video)
    ve_sub = bool(args.srt)              # bỏ --srt = không vẽ chữ nào
    doc = args.khung == "doc"
    doc_phong = (args.doc_phong or 0) if doc else 0
    if doc:
        cao = doc_band_cao(doc_phong)
        print(f"📱 Khung DỌC 9:16 (1080×1920) — video giữa, nền chính nó làm mờ"
              + (f"; dải video phóng {doc_phong}% → 1080×{cao}, cắt hai mép"
                 if cao > DOC_BAND_MIN else "; dải video vừa bề ngang (1080×608)") + ".")
    if not video.is_file():
        print(f"❌ Không thấy video: {video}")
        sys.exit(1)
    cues = cue_times = kieu = None
    cues_raw = []
    if ve_sub:
        srt = Path(args.srt)
        if not srt.is_file():
            print(f"❌ Không thấy SRT: {srt}")
            sys.exit(1)
        cues_raw = parse_srt_multiline(srt)
        if not cues_raw:
            print("❌ SRT không có câu nào.")
            sys.exit(1)
    # ✂ --den: mốc cắt ở CUỐI CÂU trước mốc (bản Short / <1h). Video đã ngắn hơn mốc
    # thì không cắt — vẫn dựng (bản dọc cho TikTok cần có dù phim chỉ 40 phút).
    toc_do = float(args.toc_do or 1.0)
    if not (0.5 <= toc_do <= 2.0):
        print(f"⚠️ --toc-do {toc_do:g} ngoài 0,5–2 → giữ 1.")
        toc_do = 1.0
    if abs(toc_do - 1.0) > 1e-6:
        print(f"⏩ Tăng tốc {toc_do:g}× cả hình lẫn tiếng (giữ cao độ giọng).")
    den = None
    if args.den and args.den > 0:
        # Mốc --den là độ dài ĐẦU RA (Short ≤2:50 phải tính SAU khi tăng tốc) → quy ra
        # thời gian nguồn rồi mới tìm cuối câu.
        moc_nguon = args.den * toc_do
        try:
            _dai = float(timvungsub._probe(video)[2])
        except Exception:
            _dai = 0.0
        if _dai and _dai <= moc_nguon:
            print(f"✂ Mốc {args.den / 60:.1f} phút: video chỉ dài {_dai / toc_do / 60:.1f} phút "
                  f"(sau tăng tốc) → dựng trọn, không cắt.")
        else:
            den = diem_cat_cuoi_cau(cues_raw, moc_nguon)
            m, s0 = divmod(den / toc_do, 60)
            print(f"✂ Chỉ dựng tới {int(m)}:{s0:05.2f} đầu ra (mốc {args.den / 60:.1f} phút, "
                  + ("cắt ở cuối câu" if cues_raw and den < moc_nguon else "cắt cứng")
                  + (f", = {den:.1f}s nguồn" if toc_do != 1.0 else "") + ").")
            if cues_raw:
                cues_raw = [c for c in cues_raw if c[0] < den]
    if ve_sub:
        # Font / màu chữ / màu viền / cỡ chữ do người dùng đè lên kiểu (rỗng =
        # giữ của kiểu). Thứ tự bọc y hệt myvoice: font → màu chữ → màu viền →
        # cỡ chữ; ap_cochu phải đứng CUỐI vì nó còn rút trần ký tự/dòng theo
        # tỉ lệ ngược (chữ to hơn thì ít ký tự lọt một dòng hơn).
        kieu = kieusub.ap_cochu(
            kieusub.ap_mau_vien(
                kieusub.ap_mau(kieusub.ap_font(kieusub.lay(args.kieu), args.font),
                               args.mau), args.mau_vien), args.cochu)
        for nhan, gt in (("🔤 Font", args.font), ("🎨 Màu chữ", args.mau),
                         ("🖍 Màu viền", args.mau_vien), ("🔍 Cỡ chữ", args.cochu)):
            if gt:
                print(f"{nhan}: {gt}")
        # Kiểu font to (Hormozi, Arial Black…) mang trần ký tự/dòng RIÊNG nhỏ hơn
        # để chữ không tràn mép — lấy trần chặt hơn giữa kiểu và --max-chars.
        # Khung dọc hẹp bằng 1080/1920 khung ngang → trần rút thêm (doc=True).
        max_chars = kieusub.chon_max_chars(kieu, args.max_chars, doc=doc)
        hien = [c for s0, e0, t in cues_raw
                for c in chia_cue(s0, e0, t, max_chars, args.dong)]
        cues = [t for _s, _e, t in hien]
        cue_times = [(s0, e0) for s0, e0, _t in hien]
        print(f"✂️  {len(cues)} lần hiện chữ (≤{args.dong} dòng/lần) "
              f"từ {len(cues_raw)} câu của: {srt.name}")
    else:
        print("✍️  Không vẽ sub — giữ hình sạch chữ.")

    # Vùng che sub Trung: --vung tay > tự dò (5 khung lúc có giọng nói) > không che.
    vung = None
    if args.vung:
        try:
            _w, _h, _d = timvungsub._probe(video)
            vung = doc_vung(args.vung, _w, _h)
            print(f"🫥 Che vùng chỉ định tay: y {vung['y0']}–{vung['y1']}"
                  + (f", ngang x {vung['x0']}–{vung['x1']} / {_w}px" if "x0" in vung
                     else " (hết bề ngang)"))
        except Exception as e:
            print(f"❌ --vung phải dạng y0:y1 (vd 920:1010) hoặc y0:y1:x0:x1 "
                  f"(vd 920:1010:300:1620): {e}")
            sys.exit(1)
    elif args.che_sub_goc:
        try:
            vung = timvungsub.tim_vung(video)
        except Exception as e:
            print(f"⚠️ Lỗi dò vùng sub ({e}) — burn không che.")
        if vung is None:
            print("🫥 Không thấy dải sub gốc nào — burn bình thường, không che.")
    # Chỉ che lúc có tiếng gốc: khe không thoại > --che-khe giây để nguyên hình.
    che_khoang = None
    if vung and args.che_khe > 0:
        srt_tieng = timvungsub.tim_srt(video)
        if srt_tieng is None:
            print("⚠️ Không có SRT giọng nói cạnh video (bước ①) — che mờ suốt video.")
        else:
            try:
                _dur = timvungsub._probe(video)[2]
            except Exception:
                _dur = 0.0
            che_khoang = timvungsub.khoang_co_tieng(srt_tieng, _dur, khe=args.che_khe)
            if che_khoang:
                _co = sum(b - a for a, b in che_khoang)
                print(f"⏱ Che mờ theo tiếng gốc ({srt_tieng.name}): {len(che_khoang)} "
                      f"khoảng, {_co / 60:.1f}/{_dur / 60:.1f} phút; khe không thoại "
                      f"> {args.che_khe:g}s để nguyên hình.")
            else:
                print(f"⚠️ {srt_tieng.name} không có câu nào — che mờ suốt video.")

    # Phóng nền tính TRƯỚC khối phụ đề: vị trí sub phải biết dải che trôi tới đâu (y_sau_zoom).
    zoom = max(0, min(100, args.zoom or 0))
    zoom_y = max(-100, min(100, args.zoom_y or 0)) if zoom else 0
    if args.lat:
        print("↔ Lật ngang hình (soi gương trái↔phải).")
    hinhdan = doc_hinhdan_arg(args.hinhdan)
    if args.hinhdan and not hinhdan:
        print(f"⚠️ --hinhdan không hợp lệ hoặc không thấy file ({args.hinhdan}) — bỏ qua hình dán.")
    if hinhdan:
        print(f"🏷 Hình dán {Path(hinhdan[0]).name} tại ({hinhdan[1]}, {hinhdan[2]}) rộng {hinhdan[3]}px — suốt cả bài.")
    if zoom:
        print(f"🔎 Phóng to video nền: +{zoom}% ("
              + ("cắt giữa" if not zoom_y else
                 f"hình dịch {'LÊN' if zoom_y > 0 else 'XUỐNG'} {abs(zoom_y)}% phần dôi")
              + ", khung giữ nguyên)")

    out_path = Path(args.out) if args.out else video.with_name(
        video.stem + ("_doc.mp4" if doc else "_sub.mp4"))
    ass_path = None
    if ve_sub:
        # Khung dọc: .ass soạn theo 1080×1920 (chữ vẽ SAU khi đổi khung).
        pw, ph = (1080, 1920) if doc else (kieusub.ASS_PLAY_W, kieusub.ASS_PLAY_H)
        margin_v = kieusub.SUB_MARGIN_V
        # Có dải che thì hạ sub Việt xuống NGỒI TRÊN dải mờ (đáy chữ chạm gần đáy
        # dải); không thì dùng lề mặc định của kho kiểu.
        # Dải che vẽ TRƯỚC bước phóng nền (--zoom/--zoom-y) nên đáy của nó trôi theo —
        # quy đổi bằng y_sau_zoom (05/12/2026: trước đó sub nằm hụt trên dải mờ ~40px
        # khi phóng 15% dịch lên 35%).
        y1_che = y_sau_zoom(vung["y1"], vung["h"], zoom, zoom_y) if vung else 0.0
        if vung and not doc:
            margin_v = max(10, round(ph * (vung["h"] - y1_che) / vung["h"]) + 6)
        if doc:
            # Khung dọc (05/12/2026, user: "sub phải đè lên phần làm mờ ở video dọc"):
            # dải video cao `cao`, đặt giữa khung → đáy dải ở (ph + cao)/2. Dải che sub
            # gốc (toạ độ pixel gốc, chỉ co giãn theo chiều cao vì cắt hai mép không
            # đụng chiều dọc) đổi sang khung dọc: đáy dải che = đỉnh dải + y1 × cao/h.
            # Sub Việt ngồi trên đó như khung ngang. Không có dải che thì ngồi sát đáy
            # dải video. Khối tiêu đề + kêu gọi nằm DƯỚI dải (write_ass_cta), không đụng.
            cao = doc_band_cao(doc_phong)
            dinh_dai, day_dai = (ph - cao) // 2, (ph + cao) // 2
            if vung:
                day_che = dinh_dai + y1_che * cao / vung["h"]
                margin_v = max(10, ph - round(day_che) + 6)
            else:
                margin_v = ph - day_dai + 12
        # --vitri (% chiều cao từ đáy) ĐÈ cả hai mức trên: người dùng đã kéo
        # thanh vị trí trên web thì chữ nằm đúng chỗ đã ngắm, kể cả khi có dải che.
        if args.vitri:
            margin_v = kieusub.vitri_margin(args.vitri, ph, margin_v)
            print(f"↕ Vị trí chữ: cách đáy {args.vitri}% chiều cao ({margin_v}px)")
        ass_path = out_path.with_suffix(".ass")
        kieusub.write_ass_kieu(cues, cue_times, ass_path, kieu,
                               play_w=pw, play_h=ph, margin_v=margin_v)
        print(f"💾 Kiểu phụ đề: {kieu['ten']} ({kieu['id']}) → {ass_path.name}")

    audio = args.audio or None
    if audio:
        if not Path(audio).is_file():
            print(f"❌ Không thấy audio: {audio}")
            sys.exit(1)
        print(f"🔊 Thay tiếng bằng: {Path(audio).name}")

    # Nhạc nền / logo / outro: file chỉ định mà không có thật thì BÁO rồi bỏ
    # qua phần đó — đừng vì thiếu cái phụ mà hỏng cả video chính.
    nhac = args.nhac or None
    if nhac and not Path(nhac).is_file():
        print(f"⚠️ Không thấy nhạc nền: {nhac} — dựng không nhạc.")
        nhac = None
    if nhac:
        print(f"🎵 Nhạc nền: {Path(nhac).name} ({args.nhac_db:g}dB, tự lặp)")
    logo = args.logo or None
    if logo and not Path(logo).is_file():
        print(f"⚠️ Không thấy logo: {logo} — dựng không logo.")
        logo = None
    logo_vitri = doc_logo_vitri_arg(args.logo_vitri) if logo else None
    if logo and args.logo_vitri and not logo_vitri:
        print(f"⚠️ --logo-vitri không hợp lệ ({args.logo_vitri}) — logo về góc phải trên.")
    if logo:
        print(f"🏷 Logo kênh: {Path(logo).name} ("
              + (f"tại {logo_vitri[0]:g}%:{logo_vitri[1]:g}% rộng {logo_vitri[2]:g}% — kéo ở khung 🎛"
                 if logo_vitri else "góc phải trên") + ")")
    khung_vien = args.khung_vien or None
    if khung_vien and not Path(khung_vien).is_file():
        print(f"⚠️ Không thấy khung viền: {khung_vien} — dựng không khung.")
        khung_vien = None
    if khung_vien and doc:
        # Bản dọc 9:16 cần khung vẽ riêng (<tên>_doc.png) — kéo méo bản 16:9
        # thì dải viền dọc dày gấp đôi dải ngang, nhìn lệch ngay.
        p = Path(khung_vien)
        p_doc = p.with_name(p.stem + "_doc" + p.suffix)
        if p_doc.is_file():
            khung_vien = str(p_doc)
        else:
            print(f"⚠️ Không có khung bản dọc {p_doc.name} — bản dọc dựng không khung.")
            khung_vien = None
    if khung_vien:
        print(f"🖼 Khung viền: {Path(khung_vien).name}")
    outro = args.outro or None
    if outro and not Path(outro).is_file():
        print(f"⚠️ Không thấy outro: {outro} — dựng không outro.")
        outro = None
    # ⚠️ Dòng lưu ý góc trái trên: tối đa 3 dòng, dòng trống bỏ qua.
    luuy = [d.strip() for d in args.luuy if d and d.strip()][:3]
    if luuy:
        print("⚠️ Dòng lưu ý góc trái trên: " + " / ".join(luuy))

    # 🔉 Tiếng gốc: trộn dưới giọng đọc (có --audio) hoặc chỉnh thẳng (không).
    goc_db, goc_norm = args.goc_db, bool(args.goc_norm)
    # 🗣 Giọng đọc: kênh chỉnh riêng, chỉ có nghĩa khi --audio.
    tts_db = args.tts_db
    if audio and tts_db:
        print(f"🗣 Giọng đọc: giữ mức gốc (không chuẩn hoá), chỉnh thêm {tts_db:+g}dB")
    if audio and goc_db is not None:
        print(f"🔉 Giữ tiếng gốc dưới giọng đọc: {goc_db:g}dB"
              + (" (chuẩn hoá -23 LUFS trước)" if goc_norm else ""))
    elif not audio and (goc_norm or goc_db):
        print("🔉 Tiếng gốc: " + " rồi ".join(
            (["chuẩn hoá -23 LUFS"] if goc_norm else [])
            + ([f"chỉnh {goc_db:g}dB"] if goc_db else [])))

    # Bỏ hết thì file ra y hệt file vào — chặn sớm cho đỡ tốn công.
    # (goc_db=0/goc_norm tắt mà không có gì khác cũng tính là "bỏ hết".)
    if not any((ve_sub, vung, audio, zoom, doc, nhac, logo, khung_vien, outro,
                goc_norm, goc_db, luuy, args.lat, hinhdan)):
        print("❌ Không vẽ sub, không che mờ, không thay tiếng, không zoom, không lật, "
              "không khung dọc, không nhạc/logo/khung viền/outro, không chỉnh "
              "tiếng gốc, không dòng lưu ý — chẳng có gì để làm.")
        sys.exit(1)

    # File .ass của dòng lưu ý: tên tạm AN TOÀN cho filtergraph, nằm cạnh video
    # kết quả (= cwd của ffmpeg trong burn), cùng khung toạ độ với .ass phụ đề
    # (dọc 1080×1920, ngang theo kho kiểu). Dựng xong là xoá.
    luuy_ass = None
    if luuy:
        lw, lh = (1080, 1920) if doc else (kieusub.ASS_PLAY_W, kieusub.ASS_PLAY_H)
        goc_luuy = None
        if doc:                     # vào góc trái trên của dải video
            le_tr = round(DOC_W * DOC_LE_TRONG)
            goc_luuy = (le_tr, doc_dai_vi_tri(doc_phong)[0] + le_tr)
        luuy_ass = write_ass_luuy(
            luuy, out_path.with_name(f"~luuy_{os.getpid()}.ass"), lw, lh,
            co_khung=bool(khung_vien), goc=goc_luuy)
    # 📣 Chữ quanh dải video — chỉ khung dọc (khung ngang là bản YouTube chính):
    # TIÊU ĐỀ SEO to rõ TRÊN dải, chữ --cta ("đậm / nhỏ") DƯỚI dải.
    cta_ass = None
    cta = (args.cta or "").strip()
    if doc and (cta or args.seo_json):
        tieude = tieude_tu_seo(args.seo_json)
        if not tieude and args.seo_json:
            print(f"ℹ️ Chưa có tiêu đề SEO ({Path(args.seo_json).name}) — không có tiêu đề trên dải.")
        if tieude or cta:
            dinh_dai, day_dai = doc_dai_vi_tri(doc_phong)
            cta_ass = write_ass_cta(cta, out_path.with_name(f"~cta_{os.getpid()}.ass"),
                                    DOC_W, DOC_H, tieude=tieude, dinh_dai=dinh_dai, day_dai=day_dai)
            print(f"📣 Trên dải: «{tieude or '—'}» · dưới dải: {cta or '—'}")
    elif cta:
        print("ℹ️ --cta chỉ vẽ trên khung dọc — bỏ qua.")
    try:
        ok = burn(video, out_path, ass_path=ass_path, audio=audio,
                  force_cpu=args.cpu, vung=vung, zoom=zoom, doc=doc,
                  nhac=nhac, nhac_db=args.nhac_db, logo=logo, khung_vien=khung_vien,
                  goc_db=goc_db, goc_norm=goc_norm,
                  tts_db=tts_db, che_khoang=che_khoang, luuy_ass=luuy_ass,
                  zoom_y=zoom_y, den=den, doc_phong=doc_phong, cta_ass=cta_ass,
                  toc_do=toc_do, lat=bool(args.lat), hinhdan=hinhdan, logo_vitri=logo_vitri)
    finally:
        for _p in (luuy_ass, cta_ass):
            if _p is not None:
                try:
                    _p.unlink()
                except OSError:
                    pass
    if not ok:
        print("❌ ffmpeg lỗi khi vẽ phụ đề.")
        sys.exit(1)
    if outro:
        ghep_outro(out_path, outro)
    size = out_path.stat().st_size / 1024 / 1024
    print(f"\n✅ Xong: {out_path}  ({size:.1f} MB)")
    if args.vao_done:
        # Tên ra "<gốc>_short.mp4" / "<gốc>_1h.mp4" → DONE/ cạnh _sub.mp4 (bản thử để nguyên).
        if out_path.name.startswith(video.stem) and out_path.parent == video.parent:
            import doan  # noqa: E402  (cùng thư mục myvideo/)
            doan.don_vao_done(str(video.with_suffix("")), out_path.name[len(video.stem):])
        else:
            print(f"ℹ️ --vao-done: {out_path.name} không cùng gốc với {video.name} — để nguyên chỗ.")


if __name__ == "__main__":
    main()
