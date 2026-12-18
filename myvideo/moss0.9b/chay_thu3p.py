"""Dựng bản thử 3 phút bằng MOSS 0.9B — chạy đúng các lệnh ①②③④ web đang dùng cho
🧪 thử 3 phút (cùng cài đặt web_settings.json), chỉ đổi nơi đọc/ghi sang
moss0.9b/thu3p/. ① thấy sẵn video_thu3p_x0.8_words.json (do moss_words.py ghi)
nên KHÔNG gọi Whisper, chỉ cắt câu + làm chậm video.

    python chay_thu3p.py "<thư mục thu3p của video trong output>"
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MYVIDEO = HERE.parent
sys.path.insert(0, str(MYVIDEO))

from web import server, steps  # noqa: E402


def main():
    thu_goc = Path(sys.argv[1]).resolve()
    clip_goc = next(p for p in thu_goc.glob("*_thu3p.mp4"))
    ra = HERE / "thu3p"
    clip_moi = ra / "clip_thu3p.mp4"
    s = server.load_settings()
    base = steps.base_for(str(clip_goc), s["speed"])
    for st in steps._steps_for(steps.ORDER, str(clip_goc), base, s):
        argv = [a.replace(str(clip_goc), str(clip_moi)).replace(str(thu_goc), str(ra))
                for a in st.argv]
        argv = [str(clip_moi) if a.endswith("_thu3p.mp4") and "thu3p" in a else a for a in argv]
        assert not any(str(thu_goc) in a for a in argv), argv
        print(f"\n===== {st.label} =====", flush=True)
        r = subprocess.run(argv, cwd=st.cwd, env=st.env or None)
        if r.returncode:
            sys.exit(f"❌ {st.label} lỗi (mã {r.returncode})")
    print("\n✅ Xong — xem thu3p/video_thu3p_x0.8_sub.mp4")


if __name__ == "__main__":
    main()
