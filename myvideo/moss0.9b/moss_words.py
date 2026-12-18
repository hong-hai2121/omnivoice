"""Nhận diện bằng MOSS-Transcribe-Diarize 0.9B (OpenMOSS, Apache-2.0) cho bước ① myvideo
(video_chamlai_srt.py --model moss — MẶC ĐỊNH từ 13/12/2026, thay Whisper large-v3),
ghi ra _words.json đúng định dạng của Whisper: [[start, end, chữ, hết_vế], ...].

Mọi thứ của MOSS nằm gọn trong myvideo/moss0.9b/:
  repo/      mã nguồn MOSS clone từ GitHub (không pip install — chỉ thêm vào sys.path;
             venv chính đã đủ thư viện: transformers 5.x, librosa, av, soundfile…)
  hf_cache/  model tải từ Hugging Face (HF_HOME trỏ vào đây, không lẫn cache chung)
  thu3p/     bản thử 3 phút đầu tiên dùng để so với Whisper (xem SO_SANH.md)

Chạy thành TIẾN TRÌNH RIÊNG (video_chamlai_srt gọi subprocess): xong là thoát, VRAM
trả lại ngay cho các bước sau — không phải nhả model bằng tay như Whisper.

MOSS chỉ trả mốc giờ theo ĐOẠN ([start][S01]chữ…[end]), không có mốc từng chữ →
chia đều thời gian đoạn cho từng chữ (dấu câu dính vào chữ đứng trước, không chiếm
thời gian); chữ cuối đoạn mang hết_vế = 1 và được thêm dấu chấm nếu thiếu (MOSS
không chấm cuối lượt nói → build_subs sẽ dồn 4–5 câu vào một dòng, lần thử 1 dính).

Audio dài chia KHÚC ~5 phút, cắt ở chỗ lặng nhất quanh mốc: MOSS nhận tối đa ~90 phút
mỗi lượt, mà phim 85 phút làm chậm ×0.7 đã 2 tiếng; khúc ngắn cũng giữ VRAM thấp
(3 phút 45 giây audio: đỉnh 3,4 GB trên card 8 GB dùng chung với Chrome).

    python moss_words.py audio_16k.wav out_words.json [--lang zh|en] [--so-khuc sổ.json]
        sổ khúc mặc định <out>_moss_khuc.json: xong khúc nào ghi khúc đó, dừng giữa
        chừng thì lần sau nghe tiếp từ khúc dở; xong cả bài thì sổ tự bỏ.
    python moss_words.py --tu-segments out_words.json [--lang zh|en]   # dựng lại, không nhận diện
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("HF_HOME", os.path.join(HERE, "hf_cache"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
sys.path.insert(0, os.path.join(HERE, "repo"))

MODEL_ID = "OpenMOSS-Team/MOSS-Transcribe-Diarize"
SR = 16000
KHUC = 300.0          # giây mỗi khúc (theo audio đã làm chậm)
KHUC_TIM = 30.0       # tìm chỗ lặng trong ±30 s quanh mốc cắt
# Trần token MỖI LƯỢT gọi MOSS. Đo phim 《我家超市…》 (thoại dày): khúc 5 phút cần ~3.000–
# 4.500 token. Chạm trần thì nghe tiếp phần còn lại (bi_cut), nên trần chỉ quyết định số lượt.
TOKEN_LUOT = 4096
PHIEN_BAN_SO = 1       # đổi cách nghe/cắt khúc thì tăng số này → sổ khúc cũ bị bỏ
# Chặn câu lặp + kiểm lỗ hổng (14/12/2026, sau vụ cụt đuôi khúc).
LAP_TOI_THIEU = 4      # một câu giống hệt lặp liền ≥ 4 lần = MOSS kẹt
LO_TOI_THIEU = 20.0    # quãng ≥ 20 s không có câu nào thì đem soi VAD
TIENG_TOI_THIEU = 6.0  # …và VAD thấy ≥ 6 s tiếng người trong đó → nghe lại
_MOC_CUOI = re.compile(r"\[\d+(?:\.\d+)?\]\s*$")


def bi_cut(res, tran):
    """Bản ghi MOSS bị cụt? — dùng hết trần token, hoặc không kết thúc bằng mốc giờ đóng câu."""
    text = (res.get("text") or "").strip()
    return bool(text) and (int(res.get("generated_tokens") or 0) >= tran - 1
                           or not _MOC_CUOI.search(text))
# Dấu câu Trung → dạng words.json của Whisper đang dùng (phẩy/hỏi/than ASCII, chấm 。).
_DOI_DAU = {"，": ",", "？": "?", "！": "!", "；": ";", "：": ":"}
_DAU = set(",.?!;:。、…—\"'“”‘’()（）《》「」『』·~-")
_LATIN = re.compile(r"[A-Za-z0-9]+")
_DAU_HET = ".?!。…"


def tach_chu(text, lang="zh"):
    """Chuỗi đoạn → token. Trung: mỗi chữ Hán một token, cụm Latin/số một token, dấu
    câu dán vào token trước. Anh: tách theo khoảng trắng (giữ nguyên don't, U.S.)."""
    text = text.strip()
    if lang == "en":
        return text.split()
    text = "".join(_DOI_DAU.get(c, c) for c in text)
    out, i = [], 0
    while i < len(text):
        c = text[i]
        m = _LATIN.match(text, i)
        if m:
            out.append(m.group())
            i = m.end()
            continue
        if c.isspace():
            i += 1
            continue
        if c in _DAU:
            if out:
                out[-1] += c
            i += 1
            continue
        out.append(c)
        i += 1
    return out


def _nang(tok, lang):
    """Trọng số thời gian của token: chữ Hán 1; từ Latin theo số chữ cái."""
    so = len(re.sub(r"[^A-Za-z0-9]", "", tok))
    if lang == "en":
        return max(1, so)
    return max(1, so // 3) if so else 1


def doan_sang_chu(segments, lang="zh"):
    words = []
    for s in segments:
        toks = tach_chu(s["text"], lang)
        if not toks:
            continue
        if toks[-1][-1] not in _DAU_HET:
            toks[-1] = toks[-1].rstrip(",;:，；：") + ("." if lang == "en" else "。")
        a, b = float(s["start"]), float(s["end"])
        if b <= a:
            b = a + 0.25 * len(toks)
        nang = [_nang(t, lang) for t in toks]
        tong, t, cong = sum(nang), a, 0
        for k, (tok, n) in enumerate(zip(toks, nang)):
            cong += n
            e = a + (b - a) * cong / tong
            words.append([round(t, 3), round(e, 3), tok, 1 if k == len(toks) - 1 else 0])
            t = e
    return words


def moc_cat(audio):
    """Chia audio thành các khúc ~KHUC giây, cắt ở cửa sổ 0,2 s nhỏ tiếng nhất trong
    ±KHUC_TIM quanh mỗi mốc. Trả [(đầu, cuối)] theo mẫu."""
    import numpy as np
    n = len(audio)
    if n <= (KHUC + KHUC_TIM) * SR:
        return [(0, n)]
    win = int(0.2 * SR)
    moc, dau = [], 0
    while n - dau > (KHUC + KHUC_TIM) * SR:
        a = dau + int((KHUC - KHUC_TIM) * SR)
        b = min(n - win, dau + int((KHUC + KHUC_TIM) * SR))
        doan = audio[a:b]
        k = len(doan) // win
        nl = (doan[:k * win].reshape(k, win) ** 2).mean(axis=1)
        cat = a + int(np.argmin(nl)) * win + win // 2
        moc.append((dau, cat))
        dau = cat
    moc.append((dau, n))
    return moc


def nap_model():
    import torch
    from transformers import AutoModelForCausalLM, AutoProcessor
    from moss_transcribe_diarize.inference_utils import resolve_device

    device = resolve_device("auto")
    dtype = torch.bfloat16 if device.type == "cuda" else torch.float32
    kw = dict(trust_remote_code=True)
    try:
        # Model đã có trong hf_cache → không hỏi mạng (mạng chập chờn không chặn ①).
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID, dtype="auto", attn_implementation="sdpa", local_files_only=True, **kw)
        processor = AutoProcessor.from_pretrained(MODEL_ID, local_files_only=True, **kw)
    except Exception:
        print("⬇ Chưa có model MOSS trong moss0.9b/hf_cache — tải từ Hugging Face (~1,8 GB)...",
              flush=True)
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID, dtype="auto", attn_implementation="sdpa", **kw)
        processor = AutoProcessor.from_pretrained(MODEL_ID, **kw)
    model = model.to(dtype=dtype).to(device).eval()
    return model, processor, device, dtype


def _chuan(text):
    """Chữ của câu, bỏ dấu câu/khoảng trắng — để so hai câu có lặp nhau không."""
    return re.sub(r"[\W_]+", "", text or "")


def bo_lap(segs, toi_thieu=LAP_TOI_THIEU):
    """MOSS (phần giải mã là mô hình ngôn ngữ) đôi khi kẹt, viết một câu lặp đi lặp lại.
    Chuỗi ≥ toi_thieu câu GIỐNG HỆT liền nhau → giữ câu đầu; câu ≤ 2 chữ (嗯/好/哈哈 —
    lặp thật là chuyện thường) phải lặp thêm 2 lần nữa mới tính.
    Trả (câu còn lại, [(đầu, cuối)] quãng bị lặp chiếm — để nghe lại)."""
    out, lap, i = [], [], 0
    while i < len(segs):
        k = _chuan(segs[i]["text"])
        j = i + 1
        while k and j < len(segs) and _chuan(segs[j]["text"]) == k:
            j += 1
        out.append(segs[i])
        if j - i >= (toi_thieu if len(k) > 2 else toi_thieu + 2):
            lap.append((segs[i]["end"], segs[j - 1]["end"]))
        else:
            out.extend(segs[i + 1:j])
        i = j
    return out, lap


def quang_trong(segs, tong, toi_thieu=LO_TOI_THIEU):
    """Các quãng ≥ toi_thieu giây không có câu nào: đầu bài, giữa hai câu, cuối bài."""
    out, phu = [], 0.0
    for s in sorted(segs, key=lambda x: x["start"]):
        if s["start"] - phu >= toi_thieu:
            out.append((phu, s["start"]))
        phu = max(phu, s["end"])
    if tong - phu >= toi_thieu:
        out.append((phu, tong))
    return out


def tieng_noi(audio, a, b):
    """Các khoảng có tiếng người (giây) trong quãng a–b giây — Silero VAD có sẵn trong
    faster-whisper (CPU, chỉ chạy trên quãng trống nên vài giây cho cả phim)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    ia = int(a * SR)
    ts = get_speech_timestamps(audio[ia:int(b * SR)],
                               VadOptions(min_silence_duration_ms=500, speech_pad_ms=200))
    return [(a + t["start"] / SR, a + t["end"] / SR) for t in ts]


def lo_hong(segs, tong, nghe_tieng, lap=()):
    """Quãng cần nghe lại: quãng trống ≥ LO_TOI_THIEU s mà VAD thấy ≥ TIENG_TOI_THIEU s
    tiếng người (thu gọn về phần có tiếng), cộng các quãng câu lặp ≥ 1 s chưa nằm trong đó.
    Bắt được MỌI kiểu mất lời — MOSS chạm trần, MOSS kết thúc êm mà bỏ sót, lặp câu…"""
    out = []
    for a, b in quang_trong(segs, tong):
        t = nghe_tieng(a, b)
        if sum(e - s for s, e in t) >= TIENG_TOI_THIEU:
            out.append((round(max(a, t[0][0] - 0.5), 3), round(min(b, t[-1][1] + 0.5), 3)))
    for a, b in lap:
        if b - a >= 1 and not any(x <= a and b <= y for x, y in out):
            out.append((a, b))
    return sorted(out)


def doc_so_khuc(path, dau_so):
    """Các khúc đã xong theo sổ — [] nếu không có sổ, sổ hỏng, hay sổ của audio/mốc cắt/
    cách nghe khác (đổi TOKEN_LUOT, đổi phiên bản → nghe lại từ đầu cho chắc)."""
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            so = json.load(f)
    except (OSError, ValueError):
        return []
    if any(so.get(k) != v for k, v in dau_so.items()):
        print("ℹ Sổ khúc MOSS cũ không khớp audio/mốc cắt/cách nghe hiện tại — nghe lại từ đầu",
              flush=True)
        return []
    return list(so.get("xong") or [])


def ghi_so_khuc(path, dau_so, xong):
    """Ghi sổ qua file tạm rồi đổi tên — tắt máy đúng lúc ghi cũng không để lại sổ cụt."""
    if not path:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(dau_so, xong=xong), f, ensure_ascii=False)
    os.replace(tmp, path)


def _mm(giay):
    giay = int(giay)
    return f"{giay // 3600}:{giay // 60 % 60:02d}:{giay % 60:02d}" if giay >= 3600 \
        else f"{giay // 60}:{giay % 60:02d}"


def nhan_dien(audio_path, lang="zh", so_khuc=None, chi_khuc=0):
    """chi_khuc=N (15/12/2026, myvoice lọc thể loại từ đoạn 1): chỉ nghe N khúc đầu rồi trả về,
    không kiểm lỗ hổng; main() GIỮ sổ khúc nên lượt nghe cả bài sau đó nối tiếp từ khúc N+1."""
    import tempfile

    import soundfile as sf
    import torch
    from moss_transcribe_diarize import parse_transcript
    from moss_transcribe_diarize.inference_utils import (
        DEFAULT_PROMPT, generate_transcription, load_audio_item)

    t0 = time.time()
    model, processor, device, dtype = nap_model()
    print(f"⏱ Nạp model MOSS 0.9B: {time.time() - t0:.1f} s ({device.type})", flush=True)
    audio = load_audio_item(audio_path, sampling_rate=SR)
    khuc = moc_cat(audio)
    tong = len(audio) / SR
    tam = tempfile.mkdtemp(prefix="moss_")
    raws, segs, cac_lap, dem = [], [], [], [0]

    def goi(dau, b):
        # Ghi quãng ra wav tạm: process_audio_info của MOSS làm `item.get("audio") or …`
        # — mảng numpy ở đó báo lỗi "truth value is ambiguous".
        dem[0] += 1
        wav = os.path.join(tam, f"luot{dem[0]:04d}.wav")
        sf.write(wav, audio[dau:b], SR)
        msgs = [{"role": "user", "content": [
            {"type": "audio", "audio": wav},
            {"type": "text", "text": DEFAULT_PROMPT}]}]
        try:
            return generate_transcription(model, processor, msgs, max_new_tokens=TOKEN_LUOT,
                                          do_sample=False, device=device, dtype=dtype)
        finally:
            os.remove(wav)

    def nghe(a, b, nhan):
        """Nghe audio[a:b] (mẫu). Có thể phải gọi nhiều LƯỢT: MOSS viết hết TOKEN_LUOT
        token mà chưa tới cuối quãng (thoại dày — mỗi câu kèm 2 mốc giờ + mã người nói,
        tốn token) thì bản ghi cụt giữa câu → nghe tiếp từ cuối câu trọn vẹn cuối cùng.
        14/12/2026: bản đầu chỉ cho ~2.400 token/khúc và không nghe tiếp → phim 《我家超市
        连通了大唐》 mất 1–2,5 phút cuối ở 22/33 khúc (phút 25:50 youtube không sub, không giọng)."""
        dau, luot, ra = a, 0, []
        while True:
            luot += 1
            lech = dau / SR
            res = goi(dau, b)
            raws.append(f"# {nhan} lượt {luot} từ {lech:.2f}s\n{res['text']}")
            moi = [dict(start=round(s.start + lech, 3), end=round(s.end + lech, 3),
                        speaker=s.speaker, text=s.text) for s in parse_transcript(res["text"])]
            moi = [s for s in moi if s["start"] < b / SR]       # mốc ảo vượt cuối quãng
            moi, lap = bo_lap(moi)
            for x, y in lap:
                print(f"🔁 MOSS {nhan}: một câu lặp ≥ {LAP_TOI_THIEU} lần ({_mm(x)}–{_mm(y)}) "
                      "— giữ 1 câu, kiểm lại quãng đó sau", flush=True)
            cac_lap.extend(lap)
            ra += moi
            if not bi_cut(res, TOKEN_LUOT):
                break
            tiep = int(max((s["end"] for s in moi), default=0) * SR)
            if tiep <= dau + SR:
                print(f"⚠️ MOSS {nhan}: hết {TOKEN_LUOT} token mà không ra câu trọn nào — "
                      f"bỏ phần còn lại ({(b - dau) / SR:.0f} s)", flush=True)
                break
            if b - tiep < SR:
                break
            print(f"↪ MOSS {nhan}: bản ghi chạm trần {TOKEN_LUOT} token ở {_mm(tiep / SR)} "
                  f"— nghe tiếp {(b - tiep) / SR:.0f} s còn lại", flush=True)
            dau = tiep
        return ra, luot

    # Sổ khúc: xong khúc nào ghi ngay khúc đó — dừng/tắt máy giữa chừng thì lần sau chỉ
    # nghe tiếp từ khúc dở (14/12/2026, user: phim 30 tiếng dừng giữa chừng không phải
    # làm lại). Sổ chỉ dùng lại khi CÙNG audio (số mẫu), CÙNG mốc cắt, CÙNG cách nghe;
    # nhận diện xong cả bài thì main() bỏ sổ đi (kết quả đã nằm trong _moss_segments.json).
    dau_so = dict(phien_ban=PHIEN_BAN_SO, token_luot=TOKEN_LUOT, so_mau=len(audio),
                  khuc=[[int(a), int(b)] for a, b in khuc])
    xong = doc_so_khuc(so_khuc, dau_so)
    if xong:
        print(f"♻ Sổ khúc MOSS: {len(xong)}/{len(khuc)} khúc đã nhận diện lần trước — nghe tiếp "
              f"từ khúc {len(xong) + 1}", flush=True)
    t0 = time.time()
    for i, (a, b) in enumerate(khuc, 1):
        if chi_khuc and i > chi_khuc:
            break
        if i <= len(xong):
            segs += xong[i - 1]["segs"]
            raws.extend(xong[i - 1]["raws"])
            cac_lap.extend(tuple(x) for x in xong[i - 1]["lap"])
            continue
        r0, l0 = len(raws), len(cac_lap)
        moi, luot = nghe(a, b, f"khúc {i}")
        segs += moi
        xong.append(dict(segs=moi, raws=raws[r0:], lap=cac_lap[l0:]))
        ghi_so_khuc(so_khuc, dau_so, xong)
        print(f"🎙 MOSS khúc {i}/{len(khuc)} ({a / SR / 60:.1f}–{b / SR / 60:.1f} phút): "
              f"{len(moi)} đoạn{f' · {luot} lượt' if luot > 1 else ''} · {time.time() - t0:.0f} s",
              flush=True)
    segs.sort(key=lambda s: s["start"])
    if chi_khuc:
        return "\n\n".join(raws), segs

    # Kiểm lỗ hổng: chỗ có tiếng người mà không có câu nào → nghe lại riêng quãng đó;
    # vẫn trống thì báo ⚠️ (thường là bài hát/nhạc nền có lời — xem lại sub ở đó).
    try:
        def vad(x, y):
            return tieng_noi(audio, x, y)
        lo = lo_hong(segs, tong, vad, cac_lap)
        if lo:
            print(f"🔎 Kiểm lỗ hổng: {len(lo)} quãng có tiếng người mà chưa có câu — nghe lại",
                  flush=True)
        for k, (a, b) in enumerate(lo, 1):
            moi, _ = nghe(int(a * SR), int(b * SR), f"quãng trống {k}/{len(lo)}")
            moi = [s for s in moi if s["start"] >= a - 0.3 and s["end"] <= b + 0.3]
            segs += moi
            print(f"🔎 Quãng trống {k}/{len(lo)} ({_mm(a)}–{_mm(b)}): thêm {len(moi)} câu",
                  flush=True)
        if lo:
            segs.sort(key=lambda s: s["start"])
            con = lo_hong(segs, tong, vad)
            for a, b in con:
                print(f"⚠️ Vẫn trống dù có tiếng người: {_mm(a)}–{_mm(b)} ({b - a:.0f} s, giờ "
                      "theo audio nhận diện) — có thể là bài hát/nhạc nền; xem lại sub ở đó",
                      flush=True)
            if not con:
                print("✅ Kiểm lỗ hổng: đã lấp hết", flush=True)
        else:
            print("✅ Kiểm lỗ hổng: không quãng nào có tiếng người mà thiếu câu", flush=True)
    except Exception as e:  # VAD hỏng không được làm hỏng cả bước nhận diện
        print(f"⚠️ Không kiểm được lỗ hổng ({type(e).__name__}: {e})", flush=True)

    giay = time.time() - t0
    if device.type == "cuda":
        print(f"🎮 VRAM đỉnh {torch.cuda.max_memory_allocated() / 2**30:.2f} GB")
    print(f"⏱ Nhận diện {tong / 60:.1f} phút audio mất {giay:.0f} s — {len(segs)} đoạn")
    return "\n\n".join(raws), segs


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    lang = "zh"
    if "--lang" in args:
        k = args.index("--lang")
        lang = args[k + 1]
        del args[k:k + 2]
    so_khuc = None
    if "--so-khuc" in args:
        k = args.index("--so-khuc")
        so_khuc = args[k + 1]
        del args[k:k + 2]
    chi_khuc = 0
    if "--chi-khuc" in args:
        k = args.index("--chi-khuc")
        chi_khuc = int(args[k + 1])
        del args[k:k + 2]
    audio, out = args[0], args[1]
    base = os.path.splitext(out)[0]
    so_khuc = so_khuc or base + "_moss_khuc.json"
    if audio == "--tu-segments":
        with open(base + "_moss_segments.json", encoding="utf-8") as f:
            segs = json.load(f)
    else:
        raw, segs = nhan_dien(audio, lang, so_khuc, chi_khuc)
        with open(base + "_moss_raw.txt", "w", encoding="utf-8") as f:
            f.write(raw)
        with open(base + "_moss_segments.json", "w", encoding="utf-8") as f:
            json.dump(segs, f, ensure_ascii=False, indent=1)
        # Xong cả bài: sổ khúc (bộ nhớ đệm của chính lượt này) hết việc — để lại thì lần
        # 🔁 nhận diện lại sau sẽ dùng nhầm kết quả cũ thay vì nghe lại.
        if not chi_khuc and os.path.isfile(so_khuc):
            os.remove(so_khuc)
    words = doan_sang_chu(segs, lang)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(words, f, ensure_ascii=False)
    print(f"💾 {len(words)} chữ → {out}")
    return 0 if words or chi_khuc else 1      # khúc đầu toàn nhạc dạo: không phải lỗi


if __name__ == "__main__":
    sys.exit(main())
