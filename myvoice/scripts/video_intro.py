# -*- coding: utf-8 -*-
"""Intro kênh ghép vào ĐẦU video ngang (09/12/2026).

Kho: myvoice/intro/*.mp4 — user bỏ file intro vào đây (bản đầu: intro_mimi_audio_20261209_170944
từ Downloads/Intro_MimiAudio, chép thành intro.mp4, 1920×1080 30 fps, 11,2 s, có tiếng).
Nhiều file thì lấy file MỚI NHẤT (mtime) — đổi intro chỉ cần bỏ file mới vào, không sửa code.

Ghép ở ĐÂU: ngay trong lượt ffmpeg dựng video ngang (video_khung.build_video(intro=…)) bằng
bộ lọc concat — không mã hoá lại video đã dựng, không thêm lượt ffmpeg; intro được scale/pad về
đúng khung 1920×1080 và đổi mẫu tiếng về cùng sample rate / số kênh với giọng đọc. Video gốc cho
bản dọc (YOUTUBE_goc.mp4) tách ra TRƯỚC chỗ ghép nên KHÔNG có intro (bản dọc tự có khung riêng).
Ô bật/tắt: "🎬 Ghép intro" (ngang_intro) ở Cài đặt video ngang web + GUI — 12/12/2026 mặc định
TẮT (user chốt: intro tắt, outro bật). Outro ghép CUỐI: scripts/video_outro.py (kho myvoice/outro/),
cùng một bộ lọc concat (loc_ghep_dau_cuoi) nên bật cả hai cũng chỉ một lượt ffmpeg.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent      # myvoice/
INTRO_DIR = BASE_DIR / "intro"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def tim_intro(thu_muc: Path | None = None) -> Path | None:
    """File intro mới nhất trong kho (None = không có / thư mục chưa tạo)."""
    d = Path(thu_muc) if thu_muc else INTRO_DIR
    try:
        files = [p for p in d.glob("*.mp4") if p.is_file() and p.stat().st_size > 0]
    except OSError:
        return None
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def _probe(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,sample_rate,channels,width,height,r_frame_rate",
         "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe lỗi {path.name}: {(r.stderr or '')[-300:]}")
    return json.loads(r.stdout or "{}")


def thong_so(path: Path) -> dict:
    """{'dur', 'sr', 'ch', 'w', 'h', 'fps'} của một file media (thiếu luồng → 0)."""
    info = _probe(Path(path))
    out = {"dur": float((info.get("format") or {}).get("duration") or 0.0),
           "sr": 0, "ch": 0, "w": 0, "h": 0, "fps": 0.0}
    for st in info.get("streams") or []:
        if st.get("codec_type") == "audio" and not out["sr"]:
            out["sr"] = int(st.get("sample_rate") or 0)
            out["ch"] = int(st.get("channels") or 0)
        elif st.get("codec_type") == "video" and not out["w"]:
            out["w"], out["h"] = int(st.get("width") or 0), int(st.get("height") or 0)
            try:
                a, b = str(st.get("r_frame_rate") or "0/1").split("/")
                out["fps"] = float(a) / float(b) if float(b) else 0.0
            except ValueError:
                pass
    return out


def chon_am_thanh(giong: dict, intro: dict) -> tuple[int, str]:
    """Sample rate + layout chung cho concat: lấy mức CAO hơn của hai bên để không
    hạ chất lượng bên nào (giọng 24 kHz mono + intro 44,1 kHz stereo → 44100 stereo)."""
    sr = max(int(giong.get("sr") or 0), int(intro.get("sr") or 0)) or 48000
    ch = max(int(giong.get("ch") or 0), int(intro.get("ch") or 0)) or 1
    return sr, ("mono" if ch <= 1 else "stereo")


def _loc_clip(vi: int, nhan: str, cw: int, ch: int, aud: str, fps_loc: str) -> str:
    """Chuẩn hoá một clip ghép (intro / outro, input vi) về khung cw×ch + mẫu tiếng chung →
    [<nhan>v] + [<nhan>a]."""
    return (
        f"[{vi}:v]scale={cw}:{ch}:force_original_aspect_ratio=decrease,"
        f"pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=yuv420p{fps_loc},"
        f"setpts=PTS-STARTPTS[{nhan}v];"
        f"[{vi}:a]{aud},asetpts=PTS-STARTPTS[{nhan}a];"
    )


def loc_ghep_dau_cuoi(vi_intro: int | None, vi_outro: int | None, nhan_video: str,
                      nhan_audio: str, cw: int, ch: int, audio_dur: float, sr: int,
                      layout: str, fps: float = 0.0) -> str:
    """Đoạn filter_complex nối intro (input vi_intro) vào TRƯỚC và/hoặc outro (input vi_outro,
    scripts/video_outro.py — 12/12/2026) vào SAU video chính, một bộ lọc concat duy nhất.

    nhan_video / nhan_audio: nhãn [..] của video + audio chính đã dựng xong (video chính
    có thể lặp vô hạn nên cắt đúng audio_dur bằng trim). Ra [out] (video) + [outa] (audio).
    fps > 0 → ép intro/outro về cùng fps với video chính (tránh mp4 lẫn hai nhịp khung hình).
    Cả hai None → ValueError (bên gọi map thẳng, không cần concat).
    """
    if vi_intro is None and vi_outro is None:
        raise ValueError("loc_ghep_dau_cuoi: cần ít nhất intro hoặc outro")
    fps_loc = f",fps={fps:g}" if fps and fps > 0 else ""
    aud = f"aresample={sr},aformat=sample_fmts=fltp:sample_rates={sr}:channel_layouts={layout}"
    filt, thu_tu = "", []
    if vi_intro is not None:
        filt += _loc_clip(vi_intro, "i", cw, ch, aud, fps_loc)
        thu_tu.append("[iv][ia]")
    filt += (f"{nhan_video}trim=duration={audio_dur:.6f},setpts=PTS-STARTPTS[mv];"
             f"{nhan_audio}{aud},atrim=duration={audio_dur:.6f},asetpts=PTS-STARTPTS[ma];")
    thu_tu.append("[mv][ma]")
    if vi_outro is not None:
        filt += _loc_clip(vi_outro, "o", cw, ch, aud, fps_loc)
        thu_tu.append("[ov][oa]")
    return filt + "".join(thu_tu) + f"concat=n={len(thu_tu)}:v=1:a=1[out][outa]"


def loc_ghep(vi_intro: int, nhan_video: str, nhan_audio: str, cw: int, ch: int,
             audio_dur: float, sr: int, layout: str, fps: float = 0.0) -> str:
    """Chỉ intro ghép đầu (bản cũ 09/12/2026) — gọi loc_ghep_dau_cuoi không outro."""
    return loc_ghep_dau_cuoi(vi_intro, None, nhan_video, nhan_audio, cw, ch, audio_dur,
                             sr, layout, fps)


if __name__ == "__main__":
    p = tim_intro()
    print("Intro:", p if p else "(không có file nào trong intro/)")
    if p:
        print(json.dumps(thong_so(p), ensure_ascii=False))
