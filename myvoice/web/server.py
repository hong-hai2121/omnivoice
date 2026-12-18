"""Bảng điều khiển web cho myvoice — FastAPI + HTMX.

Chạy:  myvoice\\chay_web.bat      (hoặc)
       venv\\Scripts\\python.exe -m myvoice.web.server

Server này điều khiển máy thật (ffmpeg, GPU, Firefox, xoá file) nên CHỈ nghe
trên 127.0.0.1 — không có chế độ mở ra mạng LAN. Vẫn giữ một token trong cookie
để trang web lạ đang mở trong cùng trình duyệt không gọi được vào đây.

Nhật ký chạy in thẳng ra cửa sổ console của server. Riêng hàng đợi ĐĂNG có thêm
vài dòng cuối ngay trong khối hàng đợi trên trang, và /api/nhatky-dang để GUI
(tiến trình khác) chiếu sang ô Nhật ký của nó.

Từ 05/11/2026 mọi dòng nhật ký còn được chép ra tệp web/nhatky/hangdoi_<ngày>.log
(jobs.bat_nhat_ky_tep, bật trong main()) — console chỉ nằm trong RAM, mẻ chạy đêm xong
ô ⏻ tắt máy là mất hết. Xem lại ở trang /nhatky (nút 📜 Nhật ký trên khối hàng đợi).
"""

from __future__ import annotations

import json
import mimetypes
import os
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                               RedirectResponse, Response)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

if __package__ in (None, ""):        # chạy thẳng file: python web/server.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    __package__ = "myvoice.web"

from . import core, gemini_test, gptcli_test, power, steps as steps_mod  # noqa: E402
from .jobs import (NHATKY_GIU_NGAY, bat_nhat_ky_tep, cac_ngay_nhat_ky,  # noqa: E402
                   capture as log_capture, doc_nhat_ky, fb_log, fb_runner,
                   log, runner, thu_muc_nhat_ky, upload_log, upload_runner)

vct = core.vct                       # 🎛 scripts/video_chinhtruoc.py (core đã vá sys.path)
WEB_DIR = core.WEB_DIR
TOKEN_FILE = WEB_DIR / "token.txt"
COOKIE = "mv_token"


def _token() -> str:
    """Token cố định giữa các lần chạy (đổi = xoá web/token.txt)."""
    try:
        t = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if t:
            return t
    except OSError:
        pass
    t = secrets.token_urlsafe(9)
    TOKEN_FILE.write_text(t, encoding="utf-8")
    return t


TOKEN = _token()

async def _tat_viec_khi_server_tat() -> None:
    """Server tắt êm (Ctrl+C ở chế độ --console, uvicorn shutdown) → dừng cả ba hàng đợi: kill
    CẢ CÂY việc đang chạy (jobs._terminate taskkill /T) để runner đang giữ OmniVoice / Whisper
    trên VRAM không sống sót sau khi app tắt (user chốt 09/11/2026: tắt app = trả VRAM).
    Launcher chay.py đóng server bằng TerminateProcess nên hook này KHÔNG chạy ở đó — bên đó
    tự taskkill /T cả cây (chay._tat_cay).
    Việc dở vẫn được nối lại khi mở web lần sau (cờ pending trong manifest, không phải RAM)."""
    for r in (runner, upload_runner, fb_runner):
        try:
            r.stop_all()
        except Exception as e:  # noqa: BLE001 — đang tắt, không để một hàng đợi lỗi chặn hàng khác
            log(f"⚠️ Không dừng được hàng đợi lúc tắt server: {e}")


app = FastAPI(title="myvoice — bảng điều khiển", on_shutdown=[_tat_viec_khi_server_tat])
app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))


def _asset_v() -> str:
    """Dấu phiên bản gắn vào URL của app.css/app.js — xem base.html.

    StaticFiles không gửi Cache-Control, nên trình duyệt tự đoán và có thể lấy
    lại bản trong cache mà không thèm hỏi server: sửa app.js xong mở trang vẫn
    chạy code cũ, nút bấm không ăn gì, mà nhìn HTML thì thấy đúng nút mới nên
    rất khó đoán ra. Lấy mtime làm phiên bản: file đổi là URL đổi là tải lại.
    """
    try:
        d = WEB_DIR / "static"
        return str(int(max((d / n).stat().st_mtime for n in ("app.css", "app.js"))))
    except Exception:
        return "0"


templates.env.globals["asset_v"] = _asset_v
templates.env.globals["viec_tap"] = lambda: runner.viec_tap()      # nhãn đang chạy / chờ ở bảng tập


# ── Bảo vệ bằng token ───────────────────────────────────────────────────────
@app.middleware("http")
async def require_token(request: Request, call_next):
    if request.url.path.startswith("/static") or request.url.path == "/api/ping":
        return await call_next(request)
    given = request.query_params.get("token") or request.cookies.get(COOKIE, "")
    if not secrets.compare_digest(given, TOKEN):
        return HTMLResponse(
            "<h1>Cần token</h1><p>Mở bằng đường dẫn có <code>?token=…</code> "
            "in ở cửa sổ console lúc khởi động server.</p>", status_code=401)
    if request.headers.get("x-ajax"):
        response = await _ajax(request, call_next)
    else:
        response = await call_next(request)
    if request.query_params.get("token"):     # ghi nhớ để lần sau khỏi kèm token
        response.set_cookie(COOKIE, TOKEN, max_age=30 * 86400, httponly=True,
                            samesite="lax")
    return response


async def _ajax(request: Request, call_next):
    """Lượt bấm gửi bằng fetch (app.js, header X-Ajax) — trang KHÔNG tải lại (03/10/2026).

    Các route POST vẫn viết theo kiểu cũ (làm việc → chuyển hướng về trang vừa bấm)
    để còn đường lui khi không có JS. Ở đây đổi cú chuyển hướng đó thành JSON
    {"ok", "notes", "location"}: notes là các dòng log() của chính request này —
    trang hiện thành thông báo nổi thay cho việc phải nhìn cửa sổ console."""
    notes: list[str] = []
    tok = log_capture.set(notes)
    try:
        response = await call_next(request)
    finally:
        log_capture.reset(tok)
    if response.status_code in (301, 302, 303, 307, 308):
        return JSONResponse({"ok": True, "notes": notes,
                             "location": response.headers.get("location", "")})
    if notes:          # route trả JSON/HTML riêng: dòng nhật ký đi kèm qua header
        response.headers["X-Notes"] = quote(json.dumps(notes, ensure_ascii=False))
    return response


def _page(request: Request, name: str, **ctx) -> HTMLResponse:
    ctx.setdefault("active", "")
    ctx.setdefault("on_home", False)
    # Hàng đợi ĐĂNG chạy song song với hàng đợi chính nên trang nào cũng cần thấy.
    ctx.setdefault("qu", upload_runner.state())
    ctx.setdefault("ulog", upload_log.tail(8))
    ctx.setdefault("upct", upload_log.percent)
    # Hàng đợi Facebook chạy song song với hai hàng trên → trang nào cũng thấy.
    ctx.setdefault("qf", fb_runner.state())
    ctx.setdefault("flog", fb_log.tail(8))
    ctx.setdefault("slots", core.upload_slots_text())
    # Ô "⏻ Xong hết thì tắt máy" / "🌙 cho máy ngủ" nằm trong khối hàng đợi → trang
    # nào có khối đó cũng cần trạng thái này.
    ctx.setdefault("shutq", power.watcher.state())
    # Đồng hồ 📊 VRAM cũng nằm trong khối hàng đợi — đưa vào từ lượt tải đầu,
    # khỏi đợi htmx làm mới 2 giây sau mới hiện (có cache 5s nên không tốn gì).
    ctx.setdefault("vram", _vram())
    # Ô Nguồn dùng chung mọi trang: vẽ sẵn nội dung đang nhập dở (core.load_src_draft).
    ctx.setdefault("src_draft", core.load_src_draft())
    return templates.TemplateResponse(request, name, ctx)


# ── Context dùng chung ──────────────────────────────────────────────────────
# ── Nhận diện server ─────────────────────────────────────────────────────────
# Launcher (chay.py / nút 🌐 trong GUI) gọi route này để chắc cái đang nghe ở cổng
# là myvoice chứ không phải chương trình khác (xem _is_myvoice). Không cần token.
@app.get("/api/ping")
def api_ping():
    return JSONResponse({"app": "myvoice"})


@app.get("/gemini-extension", response_class=HTMLResponse)
def gemini_extension_setup(request: Request):
    """Tab 🧩 Extension: hướng dẫn cài + mã kết nối + thử kết nối / gửi thử (gemini_test)."""
    from gemini_backend import DEFAULT_TOKEN, EXTENSION_DIR, connection_token
    token = connection_token()
    return _page(request, "gemini_extension.html", active="ext",
                 extension_dir=str(EXTENSION_DIR), connection_token=token,
                 token_is_default=(token == DEFAULT_TOKEN),
                 sample_text=gemini_test.SAMPLE_TEXT)


@app.get("/api/gemini-test")
def api_gemini_test():
    """Trạng thái + nhật ký lượt thử extension (tab 🧩 hỏi mỗi giây khi đang chạy)."""
    return gemini_test.tester.state()


@app.post("/api/gemini-test/chay")
async def api_gemini_test_start(request: Request):
    """Bắt đầu một lượt thử: mode=check (chỉ kết nối + mở tab) hoặc send (gửi `text`)."""
    form = await request.form()
    mode = str(form.get("mode") or "")
    try:
        gemini_test.tester.start(mode, str(form.get("text") or ""),
                                 full_prefix=bool(form.get("full_prefix")))
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except RuntimeError as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    log(f"🧩 Thử Chrome Extension Gemini ({mode}) — xem tab Extension.")
    return {"ok": True}


# Tab 🤖 CLI dịch — GPT CLI (codex) và Gemini CLI (agy) GỘP MỘT TAB (26/11/2026): một
# template, đầu trang có ô chọn CÁCH DỊCH MẶC ĐỊNH và nút chuyển xem CLI nào. Phần tính
# toán nằm ở scripts/cli_tab.py, dùng chung với web myvideo.
#   /cli        — mở CLI đang là cách dịch mặc định (không phải CLI thì GPT)
#   /gpt-cli    — xem GPT CLI      /gemini-cli — xem Gemini CLI
_CLI_URL = {"gpt": "/gpt-cli", "gemini": "/gemini-cli"}


def _nha(value) -> str:
    import cli_tab
    return cli_tab.chuan_nha(value)


@app.get("/cli", response_class=HTMLResponse)
def cli_setup(request: Request):
    import cli_tab
    return gpt_cli_setup(request, nha=cli_tab.nha_mac_dinh())


@app.get("/gemini-cli", response_class=HTMLResponse)
def gemini_cli_setup(request: Request):
    return gpt_cli_setup(request, nha="gemini")


@app.get("/gpt-cli", response_class=HTMLResponse)
def gpt_cli_setup(request: Request, nha: str = "gpt"):
    """Tab 🤖 CLI dịch: ⓪ cách dịch mặc định + chuyển GPT ↔ Gemini · ① thẻ trạng thái (app.js
    đổ từ /api/gptcli-info) · ② model (+ mức cố gắng với GPT) dùng cho MỌI lệnh dịch (tự lưu →
    /gpt-cli/luu) · ③ nhắn thử và đợi trả lời (gptcli_test)."""
    import cli_tab
    return _page(request, "gpt_cli.html", active="cli", cli_js="/static/cli_tab.js",
                 sample_text=gptcli_test.SAMPLE_TEXT, **cli_tab.ngu_canh(nha))


@app.get("/api/gptcli-info")
def api_gptcli_info(nha: str = "gpt"):
    """Thẻ trạng thái đầu tab: binary · đăng nhập · model/mức sẽ dùng · cách dịch đang chọn.
    KHÔNG gọi model (~1–2 s) — đọc lúc mở trang và sau mỗi lần ô cài đặt tự lưu."""
    import cli_tab
    return cli_tab.thong_tin(nha)


@app.get("/api/gptcli-login")
def api_gptcli_login_state():
    """Khối đăng nhập Gemini CLI: trạng thái phiên (link, giây còn lại, lượt, lỗi) + profile Chrome."""
    import cli_tab
    return cli_tab.dang_nhap_trang_thai()


@app.post("/api/gptcli-login")
async def api_gptcli_login(request: Request):
    """Nút 🔄 Đổi tài khoản. form.viec trống/bat_dau: đăng xuất CLI (form nha) rồi mở đăng nhập
    lại (cli_tab.doi_tai_khoan — Gemini: phiên trên web; GPT: cửa sổ console). viec khác
    (ma / mo / lam_moi / huy): điều khiển phiên Gemini (cli_tab.dang_nhap_viec). Trả 200 kể cả
    khi lỗi (ok=False + error) để JS hiện lên thẻ."""
    import cli_tab
    form = await request.form()
    viec = str(form.get("viec") or "bat_dau")
    if viec == "bat_dau":
        kq = cli_tab.doi_tai_khoan(form.get("nha"))
        log(f"🔄 {kq['ten']}: {kq.get('message') or kq.get('error')}")
    else:
        kq = cli_tab.dang_nhap_viec(form)
        if viec != "ma" or not kq["ok"]:
            log(f"🔄 Gemini CLI ({viec}): {kq.get('message') or kq.get('error')}")
    return kq


@app.post("/gpt-cli/luu")
async def gpt_cli_save(request: Request):
    """Ô cài đặt của tab CLI (tự lưu khi đổi): model / mức cố gắng của CLI đang xem, và ô
    CÁCH DỊCH MẶC ĐỊNH (mac_dinh) — xem cli_tab.luu."""
    import cli_tab
    nha, tom_tat = cli_tab.luu(await request.form())
    log(f"💾 Tab CLI: {tom_tat}.")
    return _saved(request, _CLI_URL[nha], f"✓ Đã lưu — {tom_tat}")


@app.get("/api/gptcli-test")
def api_gptcli_test(nha: str = "gpt"):
    """Trạng thái + nhật ký lượt thử GPT CLI (tab 🤖 hỏi mỗi giây khi đang chạy)."""
    return gptcli_test.testers[_nha(nha)].state()


@app.post("/api/gptcli-test/chay")
async def api_gptcli_test_start(request: Request):
    """Bắt đầu một lượt thử: mode=check (tìm codex + đăng nhập + lệnh ngắn) hoặc send (gửi `text`)."""
    form = await request.form()
    mode = str(form.get("mode") or "")
    nha = _nha(form.get("nha"))
    try:
        gptcli_test.testers[nha].start(mode, str(form.get("text") or ""),
                                       full_prefix=bool(form.get("full_prefix")))
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except RuntimeError as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    log(f"🤖 Thử {'Gemini' if nha == 'gemini' else 'GPT'} CLI ({mode}) — xem tab CLI dịch.")
    return {"ok": True}


# Trang Home gom cả bốn khối (giống view "Home (đầy đủ)" bên GUI) nên bốn hàm
# này là NGUỒN DUY NHẤT: sửa một chỗ, cả Home lẫn trang riêng cùng đổi.
def _script_ctx() -> dict:
    _, tts_err = core.tts_settings()
    return {"pipe": core.load_pipeline(), "tts_error": tts_err,
            "next_episode": core.next_episode(), "prefix": core.load_prefix(),
            "skip_episodes": core.load_skip_episodes(),
            "shutdown_delay": core.gui.SHUTDOWN_DELAY_MIN,
            # Link/file đã chạy lần trước — ô Nguồn hiện thành nút bấm lại.
            "src_history": core.source_history()}


def _kieusubs() -> list[dict]:
    """Kho kiểu phụ đề (scripts/kieusub.py) — lỗi cũng không được sập trang."""
    try:
        import kieusub
        return kieusub.danh_sach_web()
    except Exception:
        return []


def _sub_fonts() -> list[dict]:
    """Danh sách font chọn được (kèm ảnh xem trước) — lỗi thì trả rỗng."""
    try:
        import kieusub
        return kieusub.danh_sach_font_web()
    except Exception:
        return []


def _voice_ctx() -> dict:
    web = core.load_web_settings()
    out_wav = web.get("output") or str(core.OUTPUT_DIR / "output.wav")
    voices = core.list_voices()
    # Chưa chọn giọng bao giờ (hoặc giọng đã lưu không còn trong myvoice/voice/)
    # → lấy giọng có ★. Đổi ★ sang giọng khác là mặc định đi theo, khỏi sửa file.
    names = {v["name"] for v in voices}
    saved = str(web.get("voice", ""))
    starred = next((v["name"] for v in voices if v["fav"]), "")
    opts = core.load_options()
    hu = core.gui.hu
    vn = core.gui.vn
    vn_tt = vn.trang_thai()
    return {
        "opts": opts, "web": web, "voices": voices,
        "current_voice": (saved if saved in names
                          else starred or (voices[0]["name"] if voices else "")),
        # 11/11/2026: chế độ 🗣 VieNeu (phương án thứ 2, chạy CPU trong phần mềm) — 25 giọng
        # dựng sẵn (danh sách tĩnh, model nạp lúc chạy); vieneu_loi = cần gì khi chưa dùng được.
        "vieneu_voices": list(vn.GIONG_DUNG_SAN),
        "current_vieneu_voice": core.giong_vieneu_hop_le(web.get("vieneu_voice")),
        "vieneu_san_sang": vn_tt["san_sang"],
        "vieneu_mo_ta": vn_tt["mo_ta"],
        "effects": core.list_effects(),
        # 🎚 Mẫu giọng cài sẵn (02/11/2026): bảng hu.MAU_GIONG (chung GUI + app Thử giọng)
        # → ô <select> điền tông + 4 bộ lọc; mau_hien_tai = mẫu khớp đúng số đang lưu.
        "mau_giong": hu.MAU_GIONG,
        "mau_giong_mota": [(t, hu.MAU_MO_TA.get(t, "")) for t in hu.mau_ten()],
        "mau_hien_tai": hu.mau_khop(opts.get("pitch"), opts),
        "mau_tuy_chinh": hu.MAU_TUY_CHINH,
        # Ô "Nguồn clip ngang" = cụm checkbox tick được nhiều thư mục con (01/11/2026);
        # ngang_chon = tên đã lưu (thư mục đã xoá vẫn hiện "(không thấy)" để bỏ tick).
        "ngang_sources": core.list_ngang_sources(),
        "ngang_chon": core.ngang_source_list(opts.get("ngang_source")),
        # 18/11/2026: ghép random không lấy trùng clip các lần dựng trước — hiện cạnh tên
        # thư mục "còn x/y" = số clip CHƯA lấy / tổng số clip.
        "ngang_dem": core.dem_ngang_sources(),
        "effect_none": core.EFFECT_NONE,
        "sub_modes": [core.SUB_MODE_SRT, core.SUB_MODE_BURN],
        # Kho kiểu phụ đề (scripts/kieusub_mau, dùng chung myvideo) — thẻ ảnh
        # chọn kiểu khi "vẽ cứng vào hình"; ảnh nằm ở static/kieusub.
        "kieusubs": _kieusubs(),
        "sub_fonts": _sub_fonts(),
        "input_txt": core.default_input_path(web.get("input") or ""),
        "output_wav": out_wav, "has_audio": Path(out_wav).exists(),
        "nghethu": _nghethu_nhan(),       # 🎧 mẫu nghe thử đang lưu (rỗng = chưa có)
        "voice_dir": str(core.VOICE_DIR),
    }


def _recog_ctx() -> dict:
    # tu_nguon: ô tick nhanh 🎞 phía trên bảng tập (_batch_bang.html) — Home lấy từ opts.
    return {"rows": core.episode_rows(), "step_labels": core.STEP_LABELS,
            "tu_nguon": bool(core.load_options().get("ngang_tu_nguon"))}


def _upload_ctx() -> dict:
    """Khối "Đăng YouTube": cài đặt + danh sách chọn + tập đang chờ đăng.

    Tên kênh lấy từ CACHE, không gọi API ở đây — mở trang mà đi gọi mạng thì trang
    chậm theo đường truyền, mà thông tin này chỉ để xem.
    """
    chan_note = ""
    try:
        import dang_video_youtube as yt
        data = yt.load_video_cache()
        entry = data["channels"].get(data.get("current"))
        if entry:
            ch = entry["channel"]
            slot = core.next_publish_slot_text()
            chan_note = (f"Kênh: {ch['title']} · {ch['video_count']} video"
                         + (f" · khung giờ trống kế tiếp {slot}" if slot else ""))
    except Exception:
        pass
    return {"up": core.upload_settings(), "up_choices": core.upload_choices(),
            "pending": core.episodes_pending_upload(), "chan_note": chan_note,
            "backend": core.upload_backend(), "backends": core.UPLOAD_BACKENDS,
            "td": core.trinhduyet_status()}


def _thumb_ctx(tap: str = "") -> dict:
    rows = core.episode_rows()
    chosen = tap or (rows[0]["episode"] if rows else "")
    title = ""
    folder = core.episode_folder(chosen) if chosen else None
    if folder:
        blocks = core.seo_blocks(folder, chosen)
        if blocks:                      # gợi ý sẵn tiêu đề SEO của tập đang chọn
            title = blocks["title"]
    web = core.load_web_settings()
    return {"rows": rows, "chosen": chosen, "suggested": title,
            "photos": core.list_photos(), "episode_number": core.thumbnail_episode(),
            "thumb_photo": web.get("thumb_photo", ""),
            "thumb_doc": bool(web.get("thumb_doc", True)),
            "pixabay": core.pixabay_cau_hinh(),   # 🌐 ảnh mèo Pixabay (09/12/2026)
            "bocuc": core.bocuc_cau_hinh()}       # 🤖 AI bố cục tiêu đề (09/12/2026)


# ── Trang chủ: Home — MỌI nút chức năng (view "🏠 Home (đầy đủ)" bên GUI) ───
@app.get("/", response_class=HTMLResponse)
def page_home(request: Request):
    # Gộp bằng dict (không phải **a, **b) vì các phần dùng chung khoá "rows".
    # KHÔNG gọi _recog_ctx: bảng tập + khối "chạy cho những tập đã tick" (đưa lại về
    # Home 03/10/2026, ngay dưới ô Nguồn) dùng chung "rows" mà _thumb_ctx đã quét —
    # gọi thêm thì episode_rows() bị quét hai lần mỗi lần mở Home.
    ctx = {**_script_ctx(), **_voice_ctx(), **_thumb_ctx(), **_upload_ctx(),
           "step_labels": core.STEP_LABELS}
    # Khối Đăng Facebook: danh sách tập chưa đăng Page + lịch đang chờ (đọc đĩa +
    # cache, không gọi mạng).
    ctx["fb"] = _fb_ctx()
    return _page(request, "home.html", active="home", q=runner.state(),
                 on_home=True, **ctx)


# ── Trang Tạo kịch bản (view "script" bên GUI) ──────────────────────────────
@app.get("/kichban", response_class=HTMLResponse)
def page_script(request: Request):
    return _page(request, "script.html", active="script", q=runner.state(),
                 **_script_ctx())


def _save_pipe_from_form(form) -> dict:
    """Nhớ cài đặt quy trình mỗi lần bấm chạy — y như GUI (_save_pipe_settings).

    KHÔNG đụng hai khoá "shutdown"/"sleep": đó là ô ⏻/🌙 của GUI Tkinter (ghi ra
    file này), còn ô ⏻/🌙 “xong hết thì tắt máy / cho máy ngủ” của trang web nhớ
    riêng ở web_settings.json khoá power_mode (power.py, 08/11/2026) — ghi đè hai
    khoá kia mỗi lần chạy là âm thầm tắt cài đặt ⏻/🌙 của GUI.
    """
    pipe = core.load_pipeline()
    if form.get("gemini_backend") in ("firefox", "extension", "cli", "gemini_cli"):
        pipe["gemini_backend"] = form["gemini_backend"]
    for k in ("model", "speed"):
        if form.get(k):
            pipe[k] = str(form[k])
    _nho_bili_quality(pipe, form)
    # KHÔNG đụng khoá "upload": ô tick đó nằm ở khối "Đăng YouTube", không có trên
    # form này. Checkbox vắng mặt bị hiểu là tắt → mỗi lần bấm chạy ở khối 1 sẽ âm
    # thầm tắt chế độ tự đăng.
    for k in ("auto2", "auto3", "auto_tts", "seo"):
        pipe[k] = k in form
    core.save_pipeline(pipe)
    return pipe


def _save_model_speed(form) -> dict:
    """Chỉ model + tốc độ. Dùng cho form hàng loạt — form đó KHÔNG có các ô ⛓,
    gọi _save_pipe_from_form sẽ tắt sạch chúng."""
    pipe = core.load_pipeline()
    if form.get("gemini_backend") in ("firefox", "extension", "cli", "gemini_cli"):
        pipe["gemini_backend"] = form["gemini_backend"]
    for k in ("model", "speed"):
        if form.get(k):
            pipe[k] = str(form[k])
    _nho_bili_quality(pipe, form)
    core.save_pipeline(pipe)
    return pipe


def _nho_bili_quality(pipe: dict, form) -> None:
    """Ô "Tải Bilibili" (mức video khi tải link Bilibili qua Bili23) + ô "Bỏ qua video dài
    hơn" (phút, 11/12/2026). Form không có ô (bản cũ còn mở, nút gửi thiếu ô) thì GIỮ giá
    trị đang lưu."""
    if form.get("bili_quality"):
        pipe["bili_quality"] = core.gui.chuan_bili_quality(form["bili_quality"])
    if form.get("toi_da_phut") is not None and str(form.get("toi_da_phut")).strip() != "":
        pipe["toi_da_phut"] = core.gui.chuan_toi_da_phut(form["toi_da_phut"])
    # Ô tick không gửi gì khi bỏ tick → ô ẩn co_loc_the_loai báo form này CÓ ô đó.
    if form.get("co_loc_the_loai"):
        pipe["loc_the_loai"] = bool(form.get("loc_the_loai"))


def _upload_ready() -> bool:
    """Kiểm tra TRƯỚC khi xếp việc: đủ thư viện + đã đăng nhập YouTube.

    Dùng cho các nút ĐĂNG NGAY (⑤ và “⬆ Đăng ngay các tập chưa đăng”): người dùng
    đang ngồi đó bấm, hỏng thì báo liền. Đồng thời đọc lại kênh: vừa nói rõ sẽ đăng
    lên kênh nào (một Gmail có thể nhiều kênh), vừa nạp cache các giờ đã hẹn để xếp
    khung giờ đăng (ô ⏰) không bị trùng.

    KHÔNG dùng làm chốt cho chuỗi tự động — xem _auto_upload_wanted.
    """
    if core.upload_backend() == "studio":
        # Đăng qua Chrome thật: không cần token API, chỉ cần profile YouTube đã liên kết
        # (TikTok thiếu thì runner tự bỏ qua phần TikTok, báo rõ trong nhật ký).
        td = core.trinhduyet_status()
        yt = td.get("youtube") or {}
        if not yt.get("ok"):
            upload_runner.note("⛔ Chưa đăng qua trình duyệt được: "
                               f"{yt.get('ly_do') or 'chưa đọc được cấu hình TRINHDUYET'}")
            return False
        tt = td.get("tiktok") or {}
        upload_runner.note(f"🌐 Đăng qua Chrome thật — YouTube: profile '{yt.get('profile')}'"
                           + (f" · TikTok: profile '{tt.get('profile')}'" if tt.get("ok")
                              else " · TikTok: chưa liên kết (bỏ qua)"))
        return True
    chan, err = core.refresh_channel()
    if err:
        upload_runner.note(f"⛔ Chưa đăng YouTube được: {err}")
        return False
    slot = core.next_publish_slot_text()
    upload_runner.note(
        f"⬆ Sẽ đăng lên kênh: {chan['title']} ({chan['id']}) — {chan['video_count']} video."
        + (f" Khung giờ trống kế tiếp: {slot}." if slot else ""))
    return True


def _auto_upload_wanted(chain: list[str]) -> bool:
    """Dựng xong video thì có NỐI việc đăng vào hàng đợi đăng không?

    Chỉ hỏi hai điều: ô “⬆ tự động đăng” có bật không, và chuỗi này có bước 'tts'
    không (việc đăng móc vào bước dựng video).

    KHÔNG chặn theo tình trạng đăng nhập như trước. Lý do: mẻ chạy đêm mất hàng
    GIỜ, mà chốt đăng nhập lại kiểm ngay lúc bấm nút — chỉ cần một lần mạng chập
    hay token vừa hết hạn là cả mẻ mất luôn phần đăng, hàng đợi rỗng, máy tắt theo
    lịch, sáng ra video nằm im trong thư mục mà nhật ký báo “xong” hết. Đăng nhập
    hỏng thật thì run_upload.py phát hiện ĐÚNG LÚC đăng và việc đó báo lỗi đỏ ở
    hàng đợi đăng — thấy được, chứ không âm thầm biến mất.
    """
    if not (bool(core.load_pipeline().get("upload")) and "tts" in chain):
        return False
    if core.upload_backend() == "studio":
        yt = core.trinhduyet_status().get("youtube") or {}
        if not yt.get("ok"):
            upload_runner.note("⚠️ Tự động đăng đang BẬT (qua trình duyệt) nhưng "
                               f"{yt.get('ly_do') or 'chưa cấu hình'} → vẫn xếp việc đăng; "
                               "tới lúc đó còn thiếu thì việc đăng báo ở đây.")
        return True
    ok, err = core.upload_check()
    if not ok:
        upload_runner.note(
            f"⚠️ Tự động đăng đang BẬT nhưng hiện chưa đăng nhập YouTube được: {err} "
            "→ vẫn xếp việc đăng sau khi dựng xong; tới lúc đó còn hỏng thì việc "
            "đăng sẽ báo lỗi ở đây (không bỏ qua im lặng).")
    return True


# Chuỗi chính ①→②→③→giọng. Mỗi nấc có một ô "⛓ tự động chạy tiếp"; ô tắt thì
# chuỗi DỪNG ở đó, y như GUI. SEO + thumbnail là tuỳ chọn đi kèm bước ② (var_seo).
_STAGES = ["recognize", "translate", "input", "tts"]
_GATES = {"translate": "auto2", "input": "auto3", "tts": "auto_tts"}


def _chain_from(start: str, pipe: dict) -> list[str]:
    steps: list[str] = []
    begin = _STAGES.index(start) if start in _STAGES else 0
    for i, name in enumerate(_STAGES[begin:]):
        if i > 0 and not pipe.get(_GATES[name]):
            break
        steps.append(name)
    if pipe.get("seo") and "translate" in steps:
        pos = steps.index("input") + 1 if "input" in steps else len(steps)
        steps[pos:pos] = ["seo", "thumbnail"]
    return steps


@app.post("/kichban/chay")
async def run_script(request: Request):
    form = await request.form()
    start = str(form.get("start", "recognize"))
    if start in _CHE_NAP:
        # Các nút cạnh 📂 ở ô Nguồn đi chung _run_resume (xem _CHE_NAP): ⏩ nạp file máy &
        # chạy ngay (17/10/2026), ⏬ nạp link & tải hết (08/12/2026), 📥 nạp chưa chạy và
        # ▶ chạy các tập đã nạp (09/12/2026).
        _save_pipe_from_form(form)
        return _run_resume(request, form, che=_CHE_NAP[start])
    if start not in _STAGES:
        start = "recognize"

    lines = [s.strip() for s in str(form.get("sources", "")).splitlines() if s.strip()]
    if not lines:
        # Chưa có gì để chạy thì KHÔNG lưu gì cả — nếu lưu, một lần bấm nhầm sẽ
        # tắt hết các ô ⛓ đang bật.
        log("⚠️ Chưa nhập link hoặc đường dẫn file nào.")
        return _back(request, "/kichban")

    core.remember_sources(lines)      # để lần sau bấm lại, khỏi đi tìm/gõ lại
    pipe = _save_pipe_from_form(form)
    chain = _chain_from(start, pipe)
    force = bool(form.get("force"))
    upload = _auto_upload_wanted(chain)
    # Số tập do runner cấp lúc đến lượt: nguồn cũ → tập cũ, nguồn mới → số kế tiếp.
    steps_mod.cleanup_tmp()
    queued: list[str] = []
    for src in lines:
        built, err = steps_mod.build_steps(chain, source=src, force=force, upload=upload)
        if err:
            log(f"⛔ {err}")
            break
        runner.enqueue(steps_mod.title_for(src, "", chain), built)
        queued.append(src)
    core.drop_from_src_draft(queued)      # đã xếp hàng → rời ô Nguồn, khỏi chạy trùng
    return _back(request, "/kichban")


@app.post("/kichban/luu")
async def save_pipe_only(request: Request):
    """Nút 💾 của khối Tạo kịch bản: chỉ lưu, không xếp việc nào vào hàng đợi."""
    _save_pipe_from_form(await request.form())
    log("💾 Đã lưu cài đặt quy trình (model · tốc độ · các ô ⛓).")
    return _saved(request, "/kichban")


# ── 📂 Thêm từ máy: hộp chọn file CỦA WINDOWS (08/12/2026, user: "ấn là mở cửa sổ lên cho
# tôi chọn, mở đi đâu cũng được" — bỏ bảng liệt kê thư mục tải về tự vẽ trong trang). Trình
# duyệt không cho trang biết đường dẫn thật của file đã chọn mà quy trình cần đường dẫn thật,
# nên SERVER (chạy ngay trên máy này) mở hộp Open qua tiến trình con web/chon_tep.py — như
# web myvideo — mở sẵn ở Downloads, rồi trả đường dẫn về cho trang.
CHON_TEP_SCRIPT = WEB_DIR / "chon_tep.py"
_CHON_TEP_LOCK = threading.Lock()       # mỗi lúc chỉ MỘT hộp chọn


def _hoi_chon_tep() -> list[str]:
    """Mở hộp chọn file và CHỜ người dùng chọn xong → đường dẫn đã chọn ([] = Cancel).
    Không đặt timeout: chọn file bao lâu là việc của người dùng."""
    thu_muc = core.gui.TAI_VE_DIR if core.gui.TAI_VE_DIR.is_dir() else Path.home()
    r = subprocess.run(
        [sys.executable, str(CHON_TEP_SCRIPT), str(thu_muc)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=core.subprocess_env(),
        creationflags=0x08000000 if sys.platform == "win32" else 0)
    if r.returncode != 0:
        dong_cuoi = (r.stderr or "").strip().splitlines()[-1:]
        raise RuntimeError(dong_cuoi[0] if dong_cuoi else f"mã thoát {r.returncode}")
    ds = json.loads(r.stdout or "[]")
    return [p for p in ds if isinstance(p, str) and Path(p).is_file()]


@app.post("/api/chon-tep")
def api_chon_tep():
    """Nút 📂 Thêm từ máy → {"files": [{path, name, episode, xong, buoc}]} (kèm dấu đã-làm
    của từng file như bảng chọn cũ). So TRÙNG với các dòng đang có trong ô Nguồn là việc
    của trang. `def` thường (không async): chạy ở luồng phụ, chờ hộp chọn bao lâu cũng
    không khoá các yêu cầu khác."""
    if not _CHON_TEP_LOCK.acquire(blocking=False):
        return JSONResponse({"error": "Hộp chọn file đang mở sẵn rồi — tìm nó trên thanh "
                                      "tác vụ, chọn xong hoặc bấm Cancel."})
    try:
        ds = _hoi_chon_tep()
    except Exception as e:                      # noqa: BLE001 — báo lên trang
        return JSONResponse({"error": f"Không mở được hộp chọn file: {e}"})
    finally:
        _CHON_TEP_LOCK.release()
    prog = core.source_progress() if ds else {}
    return JSONResponse({"files": [{"path": p, "name": Path(p).name, **core._danh_dau(p, prog)}
                                   for p in ds]})


# ── Popup ✍️ dịch tay đoạn (trống): bấm nhãn "n trống" ở cột Dịch (app.js) ────
def _episode_folder_or_none(tap: str):
    tap = str(tap or "").strip()
    return core.episode_folder(tap) if tap.isdecimal() else None


@app.get("/api/doan-trong")
def api_blank_paragraphs(tap: str = ""):
    """Các đoạn còn (trống) của 1 tập kèm nguồn tiếng Trung — nội dung popup."""
    folder = _episode_folder_or_none(tap)
    if folder is None:
        return JSONResponse({"loi": f"Không tìm thấy thư mục tập {tap} trong kịch_bản/."},
                            status_code=404)
    out = core.blank_detail(folder)
    out.update({"tap": str(tap).strip().zfill(2), "ten": folder.name})
    return JSONResponse(out)


@app.post("/api/doan-trong/luu")
async def api_save_manual_translation(request: Request):
    """💾 Lưu trong popup: ghi bản dịch tay của MỘT đoạn vào gemini_result.docx
    (server sao lưu file cũ cạnh đó). JSON vào: {tap, doan, text}; JSON ra: xem
    core.save_manual_translation. Trả JSON chứ không redirect vì gọi bằng fetch."""
    try:
        data = await request.json()
    except Exception:
        data = {}
    if not isinstance(data, dict) or not data:
        return JSONResponse({"ok": False, "loi": "Dữ liệu gửi lên không hợp lệ (cần JSON "
                                                 "{tap, doan, text})."}, status_code=400)
    tap = str(data.get("tap", "")).strip()
    folder = _episode_folder_or_none(tap)
    if folder is None:
        return JSONResponse({"ok": False, "loi": f"Không tìm thấy thư mục tập {tap}."},
                            status_code=404)
    r = core.save_manual_translation(folder, data.get("doan", 0), str(data.get("text") or ""))
    if r.get("ok"):
        con = (f" — còn trống {r['trong']}" if r["trong"] else " — tập này hết đoạn trống.")
        log(f"✍️ Tập {tap.zfill(2)}: đoạn {r['doan']} dịch TAY ({r['ky_tu']} ký tự) → "
            f"gemini_result.docx{con}")
        for note in r.get("canh_bao") or ():
            log(f"⚠️ Tập {tap.zfill(2)}: đoạn {r['doan']} {note} — đã ghi, hãy kiểm lại.")
    else:
        log(f"⛔ Tập {tap.zfill(2)}: không lưu được bản dịch tay — {r.get('loi', '')}")
    return JSONResponse(r, status_code=200 if r.get("ok") else 400)


# ── Popup 🔴 xem đoạn TÔ ĐỎ: bấm nhãn "n đỏ" ở cột Dịch (app.js) ───────────────
@app.get("/api/doan-do")
def api_red_paragraphs(tap: str = "", tatca: int = 0):
    """Các đoạn đang TÔ ĐỎ (dịch được nhờ câu nhắc / chat mới, cần kiểm) của 1 tập kèm
    tiếng Trung và tiếng Việt — nội dung popup. tatca=1 → MỌI đoạn của tập (bấm dấu ✅
    ở cột Dịch để xem đầy đủ, 15/09/2026)."""
    folder = _episode_folder_or_none(tap)
    if folder is None:
        return JSONResponse({"loi": f"Không tìm thấy thư mục tập {tap} trong kịch_bản/."},
                            status_code=404)
    out = core.red_detail(folder, tatca=bool(tatca))
    out.update({"tap": str(tap).strip().zfill(2), "ten": folder.name})
    return JSONResponse(out)


@app.post("/api/doan-do/luu")
async def api_review_red_paragraph(request: Request):
    """✔ Đã kiểm / 💾 Lưu bản sửa trong popup "n đỏ": bỏ màu đỏ đoạn đó, ghi bản sửa
    nếu có (server sao lưu file cũ cạnh đó). JSON vào: {tap, doan, text?}; JSON ra:
    xem core.review_red_segment."""
    try:
        data = await request.json()
    except Exception:
        data = {}
    if not isinstance(data, dict) or not data:
        return JSONResponse({"ok": False, "loi": "Dữ liệu gửi lên không hợp lệ (cần JSON "
                                                 "{tap, doan, text})."}, status_code=400)
    tap = str(data.get("tap", "")).strip()
    folder = _episode_folder_or_none(tap)
    if folder is None:
        return JSONResponse({"ok": False, "loi": f"Không tìm thấy thư mục tập {tap}."},
                            status_code=404)
    r = core.review_red_segment(folder, data.get("doan", 0), str(data.get("text") or ""))
    if r.get("ok"):
        viec = (f"SỬA ({r['ky_tu']} ký tự) + bỏ đỏ" if r.get("sua") else "đã kiểm, bỏ đỏ")
        con = (f" — còn đỏ {r['do']}" if r["do"] else " — tập này hết đoạn đỏ.")
        log(f"🔴 Tập {tap.zfill(2)}: đoạn {r['doan']} {viec} → gemini_result.docx{con}")
        for note in r.get("canh_bao") or ():
            log(f"⚠️ Tập {tap.zfill(2)}: đoạn {r['doan']} {note} — đã ghi, hãy kiểm lại.")
    else:
        log(f"⛔ Tập {tap.zfill(2)}: không ghi được đoạn đỏ — {r.get('loi', '')}")
    return JSONResponse(r, status_code=200 if r.get("ok") else 400)


@app.get("/api/nguon")
def api_src_draft():
    """Nội dung ô Nguồn dùng chung (core.load_src_draft) — trang/tab vừa được mở lên
    hỏi lại để khớp với chỗ khác vừa gõ."""
    return JSONResponse(core.load_src_draft(), headers={"Cache-Control": "no-store"})


@app.post("/api/nguon")
def api_src_draft_save(text: str = Form("")):
    """app.js gửi nội dung ô Nguồn về mỗi lần gõ (gom lại sau ~0,4 s)."""
    return JSONResponse(core.save_src_draft(text))


@app.post("/kichban/xoalichsu")
def clear_source_history():
    """Nút 🗑 ở hàng “Gần đây”: quên các nguồn đã chạy, KHÔNG đụng ô đang nhập.

    Trả JSON chứ không redirect: khối Nguồn nằm trong form chạy chung nên nút này
    là type=button gọi ngầm bằng fetch (nếu để submit thì nó thành nút mặc định
    của form — bấm Enter ở ô “Số tập” hoá ra xoá lịch sử). Xem app.js.
    """
    core.clear_source_history()
    log("🗑 Đã xoá danh sách nguồn gần đây.")
    return JSONResponse({"ok": True})


@app.post("/kichban/reset")
def reset_pipeline():
    core.save_pipeline(dict(core.PIPE_DEFAULTS))
    log("↺ Đã đặt lại cài đặt quy trình về mặc định.")
    return RedirectResponse("/kichban", status_code=303)


@app.post("/kichban/tapboqua")
def save_skip(request: Request, skip: str = Form("")):
    nums = core.save_skip_episodes(skip)
    text = ", ".join(map(str, nums)) or "(không có)"
    log(f"⏭ Tập bỏ qua: {text}")
    # Mẩu trả về nhắc lại danh sách ĐÃ CHUẨN HOÁ — ô nhập vẫn giữ nguyên chữ vừa
    # gõ (không tải lại trang) nên đây là chỗ cho thấy server hiểu thành gì.
    return _saved(request, "/kichban", f"✓ Đã lưu: {text}")



# ── Trang Giọng nói (view "voice" bên GUI: TTS + video) ─────────────────────
@app.get("/giongnoi", response_class=HTMLResponse)
def page_voice(request: Request):
    return _page(request, "voice.html", active="voice", q=runner.state(),
                 **_voice_ctx())


@app.post("/giongnoi")
async def run_voice(request: Request):
    """Một form, nhiều nút: Chạy · Dựng lại ngang/dọc/tiktok. Bấm nút nào cũng LƯU
    cài đặt trước rồi mới chạy — đúng thói quen của GUI."""
    form = await request.form()
    _save_voice_from_form(form)

    action = str(form.get("action", "run"))
    rebuild = action if action in ("ngang", "doc", "tiktok") else ""
    built, err = steps_mod.tts_steps(
        input_txt=str(form.get("input_txt", "")),
        output_wav=str(form.get("output_wav", "")),
        from_gemini=bool(form.get("from_gemini")) and not rebuild,
        reuse=bool(form.get("reuse")),
        rebuild=rebuild)
    if err:
        log(f"⛔ {err}")
    else:
        runner.enqueue(built[0].label, built)
    return _back(request, "/giongnoi")


@app.post("/giongnoi/dalay-reset")
async def reset_clip_da_lay(request: Request):
    """Nút ↺ "Lấy lại từ đầu" cạnh ô Nguồn clip ngang (18/11/2026): lưu form rồi xoá dấu
    "đã lấy" của các thư mục đang tick (không tick = cả kho). Chỉ sửa sổ clip_da_lay.json,
    không xoá file video; lần dựng sau bốc ngẫu nhiên lại từ tất cả clip của nguồn đó."""
    form = await request.form()
    _save_voice_from_form(form)
    chon = core.ngang_source_list(form.getlist("ngang_source"))
    ten = " + ".join(chon) or "cả kho videongang"
    try:
        n = core.dat_lai_ngang_da_lay(chon)
        log(f"↺ Nguồn clip ngang {ten}: đã xoá {n} dấu «đã lấy» → lần dựng sau lấy lại từ đầu.")
    except OSError as e:
        log(f"⛔ Không ghi được sổ clip đã lấy: {e}")
    return _back(request, "/giongnoi")


@app.post("/giongnoi/luu")
async def save_voice_only(request: Request):
    """Nút 💾 của khối Giọng nói & video: chỉ lưu, không tạo giọng."""
    _save_voice_from_form(await request.form())
    log("💾 Đã lưu cài đặt giọng nói + video.")
    return _saved(request, "/giongnoi")


@app.get("/giongnoi/kieusub-xemtruoc")
def kieusub_xemtruoc(kieu: str = "hopbo", font: str = "", mau: str = "",
                     vitri: str = "", khung: str = "", cochu: str = "",
                     dong: int = 2, mauvien: str = "", bengang: str = ""):
    """Ảnh xem thử TỔ HỢP kiểu + font + màu chữ/viền + cỡ chữ + số dòng (+ vị trí).

    khung=ngang → khung 16:9 nguyên vẹn để thấy VỊ TRÍ chữ trên màn hình
    (vitri = % chiều cao từ đáy). cochu = % phóng to/thu nhỏ chữ, dong = số
    dòng mỗi lần hiện chữ, bengang = % bề ngang dòng chữ (đổi chỗ xuống dòng).
    Render bằng đúng libass sẽ burn; mỗi tổ hợp chỉ render một lần (cache
    xt_* trong static/kieusub) nên lần đầu ~1-3 giây, các lần sau tức thì."""
    try:
        import kieusub
        p = kieusub.ve_xemtruoc(kieu, font, mau, vitri,
                                ca_khung=(khung == "ngang"),
                                cochu=cochu, dong=dong, mau_vien=mauvien,
                                bengang=bengang)
    except Exception:
        p = None
    if not p:
        return JSONResponse({"error": "không vẽ được ảnh xem thử"}, status_code=404)
    return FileResponse(str(p))


@app.get("/giongnoi/khungdoc-xemtruoc")
def khungdoc_xemtruoc(kieu: int = 1, lam_moi: int = 0):
    """Ảnh xem trước BỐ CỤC DỌC (scripts/video_doc_khung.py) theo kiểu bìa: khung hình thật của tập gần
    nhất + bìa + tiêu đề mẫu. Ô video theo ô ✂ che_chu_trung đang lưu (file cache riêng). Vẽ một lần rồi
    cache ở static/khungdoc (vẽ lại khi code bố cục đổi); lam_moi=1 vẽ lại."""
    try:
        import video_bia
        import video_doc_khung as vdk
        if kieu not in video_bia.KIEU:
            kieu = 1
        che = bool(core.load_options().get("che_chu_trung", False))
        p = vdk.xem_truoc(kieu, core.WEB_DIR / "static" / "khungdoc" / f"xt_bia{kieu}{'_che' if che else ''}.jpg",
                          force=bool(lam_moi), log=log, che=che)
    except Exception as e:
        log(f"⚠️ Không vẽ được xem trước khung dọc: {e}")
        p = None
    if not p:
        return JSONResponse({"error": "không vẽ được ảnh xem trước khung dọc"}, status_code=404)
    return FileResponse(str(p))


@app.get("/giongnoi/nghe")
def play_audio(file: str = ""):
    """Phát audio ngay trong trình duyệt — bản web của nút “🔊 Nghe thử”.
    Chỉ mở file nằm trong myvoice/ (chặn đọc lung tung ngoài dự án)."""
    try:
        path = Path(file).resolve()
        # kịch_bản là liên kết sang E:\Myvoice (16/12/2026) nên đường thật của nó nằm ngoài myvoice/.
        if not any(path.is_relative_to(goc.resolve()) for goc in (core.BASE_DIR, core.SCRIPT_DIR)):
            raise ValueError(path)
    except (ValueError, OSError):
        return JSONResponse({"error": "đường dẫn không hợp lệ"}, status_code=400)
    if not path.is_file():
        return JSONResponse({"error": "chưa có file"}, status_code=404)
    return FileResponse(str(path))


def _nghethu_nhan() -> str:
    """Dòng 'Mẫu: tập 164 · 31 s' cạnh nút 🎧 lúc mở trang (chỉ đọc mau_goc.json)."""
    try:
        import taogiong_nghethu as nt
        return nt.nhan_mau(nt.doc_mau())
    except Exception:
        return ""


@app.post("/giongnoi/nghethu")
def voice_preview(pitch: str = Form(""), vang_truong_do: str = Form(""),
                  vang_cuong_do: str = Form(""), thieu_nien: str = Form(""),
                  sang_giong: str = Form(""), am_luong_db: str = Form(""),
                  mode: str = Form(""), voice: str = Form(""),
                  vieneu_voice: str = Form(""), instruct: str = Form("")):
    """🎧 Nghe thử (06/11/2026): áp tông + bộ lọc + âm lượng ĐANG HIỆN trên
    form (chưa cần lưu, route này không ghi cài đặt) lên mẫu ~30 s giọng gốc của một
    tập rồi trả đường phát. Mẫu + cách chọn tập: scripts/taogiong_nghethu.py.

    `def` thường (không async) để FastAPI chạy ở luồng phụ — ffmpeg mất 1–3 giây."""
    import taogiong_nghethu as nt
    hu = core.gui.hu
    fx = dict(vang_truong_do=vang_truong_do, vang_cuong_do=vang_cuong_do,
              thieu_nien=thieu_nien, sang_giong=sang_giong)
    try:
        kq = nt.nghe_thu(pitch=pitch, fx=fx, am_luong=am_luong_db, log=log)
    except nt.ChuaCoMau as e:
        return JSONResponse({"ok": False, "loi": str(e)})
    except Exception as e:
        log(f"⚠️ Nghe thử lỗi: {e}")
        return JSONResponse({"ok": False, "loi": f"Không dựng được bản nghe thử: {e}"},
                            status_code=500)
    mau = kq["mau"]
    ghi_chu = []
    # Mẫu đọc bằng giọng khác giọng đang chọn trên form (chỉ biết với tập tạo từ 06/11/2026).
    g = mau.get("giong") or {}
    dang_chon = {"vieneu": vieneu_voice, "clone": voice, "design": instruct}.get(mode, "")
    if g.get("che_do") and mode and (g.get("che_do") != mode
                                     or str(g.get("giong") or "") != str(dang_chon or "")):
        ghi_chu.append(f"Mẫu đọc bằng giọng “{nt.ten_giong(g) or g.get('che_do')}”, khác giọng "
                       "đang chọn — tạo giọng tập đầu bằng giọng mới thì mẫu đổi theo.")
    # Clone: mức Sáng giọng còn EQ giọng mẫu lúc SINH câu — phần đó mẫu giữ ở mức cũ.
    sang = hu.parse_fx(sang_giong)
    if g.get("che_do") == "clone" and sang != int(mau.get("sang_goc") or 0):
        ghi_chu.append(f"Mẫu sinh lúc Sáng giọng {int(mau.get('sang_goc') or 0)}; bài thật ở mức "
                       f"{sang} còn EQ cả giọng mẫu nên sẽ khác đôi chút.")
    return JSONResponse({
        "ok": True,
        "url": "/giongnoi/nghe?file=" + quote(str(kq["file"])),
        "mau": nt.nhan_mau(mau), "mo_ta": kq["mo_ta"], "ghi_chu": ghi_chu,
        "van_ban": mau.get("van_ban", ""),
    })


@app.post("/giongnoi/yeuthich/{kind}")
def toggle_favorite(kind: str, request: Request, name: str = Form("")):
    """Nút ☆/★ cạnh giọng mẫu và hiệu ứng."""
    if kind == "voice":
        on = core.toggle_voice_favorite(name)
    elif kind == "effect":
        on = core.toggle_effect_favorite(name)
    else:
        return JSONResponse({"error": "loại không hợp lệ"}, status_code=400)
    log(f"{'★' if on else '☆'} {name}")
    return _back(request, "/giongnoi")


@app.post("/giongnoi/xoaketqua")
def clear_output(confirm: str = Form("")):
    """Bản web của nút “🗑 Xóa output”: mọi thứ vào THÙNG RÁC Windows (khôi phục
    được), file trong kịch_bản/ được tạo lại bản rỗng. Đòi tick xác nhận."""
    if not confirm:
        log("⚠️ Chưa tick xác nhận → không xoá gì.")
        return RedirectResponse("/giongnoi", status_code=303)

    out_items = list(core.OUTPUT_DIR.iterdir()) if core.OUTPUT_DIR.exists() else []
    kb_files = [p for p in core.SCRIPT_DIR.iterdir() if p.is_file()] \
        if core.SCRIPT_DIR.exists() else []
    ep_dirs = core.gui.episode_dirs()
    if not (out_items or kb_files or ep_dirs):
        log("Không có gì để xoá.")
        return RedirectResponse("/giongnoi", status_code=303)

    bin_ = core.gui.App._send_to_recycle_bin
    out_ok, out_fail = bin_(out_items)
    ep_ok, ep_fail = bin_(ep_dirs)
    kb_ok, kb_fail = bin_(kb_files)

    emptied = 0
    for p in kb_files:
        if p.exists():          # chưa vào được Thùng rác → GIỮ NGUYÊN, không ghi đè
            log(f"Giữ nguyên (chưa vào Thùng rác được): {p.name}")
            continue
        try:
            if p.suffix.lower() == ".docx":
                from docx import Document
                Document().save(str(p))
            else:
                p.write_text("", encoding="utf-8")
            emptied += 1
        except Exception as e:
            log(f"Không tạo lại được {p.name}: {e}")

    log(f"🗑 Vào Thùng rác: {out_ok} mục output, {ep_ok} thư mục tập, {kb_ok} file "
        f"kịch_bản; tạo lại {emptied} bản rỗng; lỗi {out_fail + ep_fail + kb_fail}.")
    return RedirectResponse("/giongnoi", status_code=303)


# ── Trang Nhận diện (view "recog" bên GUI: bảng tập + 5 nút hàng loạt) ──────
# Số ①–⑤ theo thứ tự quy trình (04/10/2026, SEO gộp vào ②): ① nhận diện → ② dịch +
# SEO → ③ thumbnail → ④ giọng + video → ⑤ đăng.
_BATCH_BUTTONS = {
    "recognize": ("① Nhận diện các link rồi ngưng", ["recognize"]),
    # ② gửi luôn SEO (03/10/2026): xong nút này là hết việc cần Gemini/màn hình sáng,
    # các bước sau (giọng, video) chạy lúc màn hình tắt được.
    "translate": ("② Dịch + input.docx + SEO", ["translate", "input", "seo"]),
    "thumbnail": ("③ Tạo thumbnail (ngang + dọc)", ["thumbnail"]),
    "tts":       ("④ Tạo giọng + video", ["tts"]),
    "upload":    ("⑤ Đăng YouTube", ["upload"]),
}
# Tập "đủ điều kiện" cho từng nút khi KHÔNG tick tập nào — giống cách GUI lọc.
_BATCH_READY = {
    "translate": lambda s: s["recognize"] and not all(
        s[k] for k in ("translate", "input", "seo")),
    "thumbnail": lambda s: s["seo"] and not s["thumbnail"],
    "tts":       lambda s: s["input"] and not s["video_ngang"],
    "upload":    lambda s: s["video_ngang"] and s["seo"] and not s["upload"],
}


@app.post("/nhandien/luu")
async def save_recog_only(request: Request):
    """Nút 💾 của khối chạy hàng loạt (chỉ có model + tốc độ để nhớ)."""
    _save_model_speed(await request.form())
    log("💾 Đã lưu model + tốc độ nhận diện.")
    return _saved(request, "/nhandien")


@app.get("/nhandien", response_class=HTMLResponse)
def page_recog(request: Request):
    return _page(request, "recog.html", active="recog", q=runner.state(),
                 pipe=core.load_pipeline(), **_recog_ctx())


@app.get("/partials/recog-table", response_class=HTMLResponse)
def partial_recog_table(request: Request, form: str = ""):
    """form: id form của ô tick tập — Home truyền "homebatch" (xem _batch_chay.html)."""
    return templates.TemplateResponse(
        request, "_recog_table.html",
        {"rows": core.episode_rows(), "step_labels": core.STEP_LABELS,
         "bform": form if form.isalnum() else ""})


# ── 🎛 Chỉnh trước VIDEO NGUỒN theo tập (08/12/2026) ─────────────────────────
# User: "sau khi tải (⏬) có thể ấn xem trước mỗi video và chèn icon che đi vào video gốc, các
# icon giống bên myvideo; chỉnh phóng to và lật". Nút 🎛 ở từng dòng bảng tập (hiện khi video
# nguồn đã có trên máy) nạp khung xem trước vào #chinhtruoc (dưới bảng): phát thẳng file
# nguồn, kéo thanh phóng, tick lật, chọn mẫu hình dán rồi kéo/đổi cỡ trên hình; 💾 ghi RIÊNG
# cho tập (scripts/video_chinhtruoc.py → chinh_truoc.json), lúc dựng video ngang (🎞 bật)
# gui.run_tts đọc bản riêng đè số chung của ô 🔎 / ↔. Mẫu hình dán ở myvoice/hinhdan/.
_CT_CACHE: dict[str, tuple[float, int, int]] = {}


def _ct_kich_thuoc(p: Path) -> tuple[int, int]:
    """(w, h) của video nguồn — ffprobe một lần, nhớ theo mtime."""
    try:
        mt = p.stat().st_mtime
    except OSError:
        return 0, 0
    k = str(p)
    c = _CT_CACHE.get(k)
    if c and c[0] == mt:
        return c[1], c[2]
    try:
        import video_khung
        w, h = video_khung.get_resolution(p)
    except Exception as e:                       # noqa: BLE001
        log(f"⚠️ Không đọc được kích thước {p.name}: {e}")
        return 0, 0
    _CT_CACHE[k] = (mt, w, h)
    return w, h


def _ct_muc(ep: str, zoom_chung=120, lat_chung=False, che_chung=False) -> dict | None:
    """Dữ liệu khung 🎛 của tập: video nguồn + cỡ + bản ghi riêng + cài đặt HIỆU LỰC (riêng >
    📌 mặc định > chung, hình dán mặc định dời theo cỡ video); None kèm lý do qua log."""
    p, ly_do = core.nguon_video_cua_so_tap(ep)
    if not p:
        return {"loi": ly_do}
    w, h = _ct_kich_thuoc(p)
    if not w or not h:
        return {"loi": f"không đọc được kích thước video {p.name} (file hỏng / tải dở?)"}
    folder = core.episode_folder(ep)
    return {"src": str(p), "ten": p.name, "w": w, "h": h, "rieng": vct.doc(ep),
            "hieu_luc": vct.hieu_luc(ep, zoom_chung, lat_chung, (w, h), che_chung=che_chung),
            "tap_ten": folder.name if folder else "", "loi": ""}


def _hinhdan_mau_web() -> list[dict]:
    return [{"ten": m["ten"], "w": m["w"], "h": m["h"], "doc": m["doc"],
             "url": "/hinhdan/tep?f=" + quote(m["ten"]) + f"&v={int(m['path'].stat().st_mtime)}"}
            for m in vct.mau_hinhdan()]


@app.get("/partials/chinhtruoc", response_class=HTMLResponse)
def partial_chinhtruoc(request: Request, ep: str = ""):
    ep = vct.chuan_ep(ep)
    opts = core.load_options()
    zoom_chung = vct.doc_zoom(opts.get("ngang_nguon_zoom"), 120)
    lat_chung = bool(opts.get("ngang_nguon_lat"))
    che_chung = bool(opts.get("che_chu_trung", False))      # ô ✂ chung ở khối 4 Video ngang
    m = _ct_muc(ep, zoom_chung, lat_chung, che_chung) if ep else {"loi": "chưa chọn tập"}
    # 📌 Ba bộ mặc định theo hình dáng video nguồn: dọc chuẩn / vuông / ngang (12/12/2026).
    loai = vct.loai_khung((m.get("w"), m.get("h")))
    md = vct.doc_mac_dinh(loai)                   # {} = chưa lưu
    zoom_chung, lat_chung = vct.chung_theo_loai(loai, zoom_chung, lat_chung)
    return templates.TemplateResponse(request, "_chinhtruoc.html", {
        "ep": ep, "m": m, "loai": loai, "ten_loai": vct.TEN_LOAI, "bo_md": vct.bo_mac_dinh(),
        "zoom_chung": zoom_chung, "lat_chung": lat_chung, "md": md,
        # Nền để so "(= mặc định)": 📌 mặc định nếu có, không thì ô chung.
        "nen_zoom": vct.doc_zoom(md.get("zoom"), zoom_chung),
        "nen_lat": bool(md["lat"]) if "lat" in md else lat_chung,
        "tu_nguon": bool(opts.get("ngang_tu_nguon")),
        "hd_mau": _hinhdan_mau_web(), "hd_ten": vct.ten_kenh(),
        "bia": _ct_bia(ep, m.get("w"), m.get("h"), (m.get("hieu_luc") or {}).get("zoom", 100),
                       bool((m.get("hieu_luc") or {}).get("che"))),
        "doc_zoom": vct.DOC_ZOOM,
        # ✂ Che chữ Trung (12/12/2026): ô chung + tỉ lệ mép bị cắt để khung mô phỏng đúng ffmpeg.
        "che_chung": che_chung, **_ct_che_so(),
    })


def _ct_che_so() -> dict:
    """Tỉ lệ mép trên / dưới ô ✂ Che chữ Trung cắt bỏ (video_khung) cho khung 🎛 mô phỏng."""
    try:
        import video_khung as vk
        return {"che_tren": float(vk.CAT_TREN_MIN), "che_duoi": float(vk.CAT_DUOI_MIN)}
    except Exception:                            # noqa: BLE001 — thiếu module vẫn mở được khung
        return {"che_tren": 0.08, "che_duoi": 0.13}


@app.post("/chinhtruoc/tu-nguon")
def chinhtruoc_tu_nguon(bat: str = Form("")):
    """Ô tick nhanh 🎞 "Lấy video tải xuống làm video nguồn" phía trên bảng tập (12/12/2026 —
    user: "copy thêm 1 nút lên trên Chọn tập trong kịch_bản/ để dễ tick"): ghi thẳng khoá
    ngang_tu_nguon chung, cùng một cài đặt với ô ở khối 4 Video ngang."""
    if bat not in ("0", "1"):
        return JSONResponse({"error": "thiếu bat=0/1"}, status_code=400)
    core.save_options({"ngang_tu_nguon": bat == "1"})
    log("🎞 “Lấy video tải xuống làm video nguồn”: " + ("BẬT" if bat == "1" else "TẮT")
        + " (ô tick nhanh trên bảng tập).")
    return JSONResponse({"ok": True, "tu_nguon": bool(core.load_options().get("ngang_tu_nguon"))})


def _ct_bia(ep, w, h, zoom=100, che=False) -> dict | None:
    """Video nguồn hẹp hơn 16:9 → {kieu, ten, mo, o: ô video ở mức phóng đang hiện, doc, o_max, v} cho
    khung 🎛 (ô nở theo mức phóng — khung tự đổi bìa khi kéo 🔎); None khi video kín khung. Kiểu bìa
    theo số tập (scripts/video_bia.py) nên khung hiện đúng kiểu lúc dựng."""
    try:
        import video_bia
        import video_khung as vk
        if not vk.nguon_hep(w or 0, h or 0):
            return None
        kieu, doc = video_bia.kieu_cua_tap(ep), vk.nguon_doc(w, h)
        return {"kieu": kieu, "ten": video_bia.KIEU[kieu]["ten"], "mo": video_bia.lot_video_mo(kieu),
                "o": vk.o_bia_doc(w, h, (zoom or 100) / 100, che=che), "doc": doc,
                "o_max": vk.BIA_DOC_O_MAX if doc else vk.CANVAS_W,
                "v": int(Path(video_bia.__file__).stat().st_mtime)}
    except Exception as e:                       # noqa: BLE001
        log(f"⚠️ Không đọc được bìa hai bên: {e}")
        return None


@app.get("/chinhtruoc/bia")
def chinhtruoc_bia(o: int = 0, kieu: int = 1):
    """PNG bìa hai bên kiểu `kieu` (ô giữa rộng `o` px) — khung 🎛 đè lên video nguồn cho giống bản dựng.
    Hai bên không còn chỗ thì trả ảnh trong suốt."""
    import io

    from PIL import Image

    import video_bia
    if kieu not in video_bia.KIEU:
        return JSONResponse({"error": "không có kiểu bìa này"}, status_code=404)
    bia = video_bia.ve_ngang(kieu, max(200, min(o, video_bia.W)) // 2 * 2) or Image.new("RGBA", (2, 2))
    buf = io.BytesIO()
    bia.save(buf, "PNG", compress_level=1)
    return Response(buf.getvalue(), media_type="image/png")


@app.get("/chinhtruoc/nguon")
def chinhtruoc_nguon(ep: str = ""):
    """Phát THẲNG file video nguồn của tập (FileResponse có Range → tua được)."""
    p, ly_do = core.nguon_video_cua_so_tap(ep)
    if not p:
        return JSONResponse({"error": ly_do}, status_code=404)
    return FileResponse(str(p), media_type=mimetypes.guess_type(p.name)[0] or "video/mp4")


@app.post("/chinhtruoc/luu")
def chinhtruoc_luu(ep: str = Form(""), zoom: str = Form(""), lat: str = Form(""),
                   hd_mau: str = Form(""), hd_x: str = Form("0"), hd_y: str = Form("0"),
                   hd_w: str = Form("0"), bat_tu_nguon: str = Form(""), cat_dau: str = Form(""),
                   che: str = Form("")):
    """💾 Lưu cho tập này: phóng %, lật (1/0), ✂ che chữ Trung (1/0, rỗng = không ghi), ✂ cat_dau
    (giây bỏ đầu video nguồn, rỗng = không ghi), hình dán (hd_mau = tên PNG; "khong" = không dán riêng tập này). bat_tu_nguon = "1" →
    bật luôn ô 🎞 chung (không bật thì chỉnh trước vô dụng)."""
    ep = vct.chuan_ep(ep)
    if not ep:
        return JSONResponse({"error": "số tập không hợp lệ"}, status_code=400)
    p, _ = core.nguon_video_cua_so_tap(ep)
    hd = {"mau": hd_mau, "x": hd_x, "y": hd_y, "w": hd_w} if hd_mau and hd_mau != "khong" else None
    if hd and not vct.hinhdan_path(hd_mau):
        return JSONResponse({"error": f"không thấy mẫu hình dán {hd_mau}"}, status_code=400)
    r = vct.luu(ep, zoom=zoom or None, lat=(lat == "1") if lat in ("0", "1") else None,
                hinhdan=hd, hinhdan_tat=(hd_mau == "khong"), src=p.name if p else "",
                cat_dau=cat_dau or None, che=(che == "1") if che in ("0", "1") else None)
    da_bat = False
    if bat_tu_nguon == "1" and not core.load_options().get("ngang_tu_nguon"):
        core.save_options({"ngang_tu_nguon": True})
        da_bat = True
        log("🎞 Đã bật “Lấy video tải xuống làm video nguồn” (từ khung 🎛 Chỉnh trước).")
    hd_r = vct.doc_hinhdan(r.get("hinhdan"))
    log(f"🎛 Tập {ep}: lưu chỉnh trước riêng — phóng {r.get('zoom', '(chung)')}%"
        + (", ↔ lật" if r.get("lat") else ", không lật" if "lat" in r else "")
        + (", ✂ che chữ Trung" if r.get("che") else ", không che chữ" if "che" in r else "")
        + (f", ✂ bỏ {r['cat_dau']:g}s đầu" if r.get("cat_dau") else ", không bỏ giây đầu" if "cat_dau" in r else "")
        + (f", hình dán {hd_r['mau']} tại ({hd_r['x']}, {hd_r['y']}) rộng {hd_r['w']}px" if hd_r
           else ", không dán" if isinstance(r.get("hinhdan"), dict) else "")
        + " — áp vào lượt dựng video ngang kế tiếp của tập (🎞 phải bật).")
    return JSONResponse({"ok": True, "ep": ep, "rieng": r, "da_bat_tu_nguon": da_bat,
                         "tu_nguon": bool(core.load_options().get("ngang_tu_nguon"))})


@app.post("/chinhtruoc/macdinh")
def chinhtruoc_macdinh(zoom: str = Form(""), lat: str = Form(""), hd_mau: str = Form(""),
                       hd_x: str = Form("0"), hd_y: str = Form("0"), hd_w: str = Form("0"),
                       kw: str = Form("0"), kh: str = Form("0"), bat_tu_nguon: str = Form(""),
                       cat_dau: str = Form(""), che: str = Form("")):
    """📌 Lưu cài đặt đang hiện làm MẶC ĐỊNH cho mọi tập chưa có bản riêng (09/12/2026, user:
    "lưu cài đặt hiện tại, video sau mở lên là áp dụng, có chỉnh gì chỉnh sau rồi lưu riêng").
    kw×kh = cỡ video đang mở → hình dán dời theo tỷ lệ sang video cỡ khác."""
    hd = {"mau": hd_mau, "x": hd_x, "y": hd_y, "w": hd_w} if hd_mau and hd_mau != "khong" else None
    if hd and not vct.hinhdan_path(hd_mau):
        return JSONResponse({"error": f"không thấy mẫu hình dán {hd_mau}"}, status_code=400)
    try:
        kich_thuoc = (int(float(kw)), int(float(kh)))
    except ValueError:
        kich_thuoc = None
    md = vct.luu_mac_dinh(zoom=zoom or None, lat=(lat == "1") if lat in ("0", "1") else None,
                          hinhdan=hd, hinhdan_tat=(hd_mau == "khong"), kich_thuoc=kich_thuoc,
                          cat_dau=cat_dau or None, che=(che == "1") if che in ("0", "1") else None)
    da_bat = False
    if bat_tu_nguon == "1" and not core.load_options().get("ngang_tu_nguon"):
        core.save_options({"ngang_tu_nguon": True})
        da_bat = True
        log("🎞 Đã bật “Lấy video tải xuống làm video nguồn” (từ khung 🎛 Chỉnh trước).")
    hd_r = vct.doc_hinhdan(md.get("hinhdan"))
    loai = vct.loai_khung(kich_thuoc)
    log(f"📌 Chỉnh trước MẶC ĐỊNH video {vct.TEN_LOAI[loai]} cho mọi tập chưa chỉnh riêng: phóng {md.get('zoom', '(chung)')}%"
        + (", ↔ lật" if md.get("lat") else ", không lật" if "lat" in md else "")
        + (", ✂ che chữ Trung" if md.get("che") else ", không che chữ" if "che" in md else "")
        + (f", ✂ bỏ {md['cat_dau']:g}s đầu" if md.get("cat_dau") else ", không bỏ giây đầu" if "cat_dau" in md else "")
        + (f", hình dán {hd_r['mau']} tại ({hd_r['x']}, {hd_r['y']}) rộng {hd_r['w']}px" if hd_r
           else ", không dán" if isinstance(md.get("hinhdan"), dict) else "") + ".")
    return JSONResponse({"ok": True, "mac_dinh": md, "loai": loai, "da_bat_tu_nguon": da_bat})


@app.post("/chinhtruoc/bo")
def chinhtruoc_bo(ep: str = Form("")):
    """Xoá bản ghi riêng của tập (không còn nút trên khung từ 09/12/2026; giữ cho script/test)."""
    ep = vct.chuan_ep(ep)
    co = vct.bo(ep) if ep else False
    log(f"↺ Tập {ep}: " + ("đã bỏ chỉnh trước riêng → theo cài đặt chung." if co
                           else "không có chỉnh trước riêng."))
    return JSONResponse({"ok": True, "ep": ep, "co": co})


@app.get("/hinhdan/tep")
def hinhdan_tep(f: str = ""):
    """Ảnh mẫu hình dán (chỉ nhận TÊN FILE trong myvoice/hinhdan/)."""
    p = vct.hinhdan_path(f)
    if not p:
        return JSONResponse({"error": "không thấy mẫu"}, status_code=404)
    return FileResponse(str(p), media_type="image/png")


@app.post("/hinhdan/tao")
def hinhdan_tao(ten: str = Form("")):
    """🎨 Vẽ lại bộ mẫu (cùng bộ vẽ myvideo/hinhdan_thietke.py) với tên kênh gõ ở khung."""
    try:
        ds = vct.ve_mau(ten, force=True)
    except Exception as e:                       # noqa: BLE001
        return JSONResponse({"error": f"Không vẽ được: {e}"}, status_code=500)
    log(f"🎨 Đã vẽ lại {len(ds)} mẫu hình dán với tên “{vct.ten_kenh()}” → {vct.HINHDAN_DIR}")
    return JSONResponse({"ok": True, "ten": vct.ten_kenh(), "mau": [p.name for p in ds]})


# ── Xoá tập (16/10/2026): CHỈ đưa vào Thùng rác Windows, confirm ở trình duyệt ─
def _ly_do_khong_xoa_duoc() -> str:
    """Lý do KHÔNG xoá được lúc này ("" = xoá được). Hàng đợi nào đang chạy thì
    file của tập có thể đang được ghi/đọc (dựng video, đăng YouTube/Facebook)."""
    if runner.busy():
        return ("Hàng đợi chính đang chạy — dừng hết trước rồi hãy xoá "
                "(file của tập có thể đang được ghi).")
    if upload_runner.busy():
        return "Đang đăng YouTube — chờ xong rồi hãy xoá (video của tập đang được đọc)."
    if fb_runner.busy():
        return "Đang đăng Facebook — chờ xong rồi hãy xoá (video của tập đang được đọc)."
    return ""


@app.post("/tap/xoa")
def delete_episode(tap: str = Form("")):
    """Nút 🗑 từng dòng ở bảng tập: đưa NGUYÊN thư mục của tập trong kịch_bản/
    vào Thùng rác Windows (mọi file đã làm: dịch, giọng, video, thumbnail —
    khôi phục được). Manifest GIỮ NGUYÊN để số tập không bị cấp lại cho nguồn
    khác (sổ Facebook/YouTube tra theo số tập)."""
    ly_do = _ly_do_khong_xoa_duoc()
    if ly_do:
        log(f"⚠️ {ly_do}")
        return RedirectResponse("/nhandien", status_code=303)
    folder = core.episode_folder(tap.strip())
    if not folder:
        # Dòng ⏳ đã nạp chưa chạy (chưa có thư mục): chỉ bỏ mục đã nạp khỏi manifest,
        # không có file nào để xoá; link vẫn ở "Gần đây", dán lại là nạp lại.
        if core.drop_pending(tap.strip()):
            log(f"↩ Tập {tap}: đã bỏ link đã nạp (chưa chạy bước nào) khỏi bảng tập.")
        else:
            log(f"⚠️ Không thấy thư mục của tập {tap} trong kịch_bản/.")
        return RedirectResponse("/nhandien", status_code=303)
    ok, fail = core.gui.App._send_to_recycle_bin([folder])
    if fail:
        log(f"⚠️ Tập {tap}: KHÔNG đưa được “{folder.name}” vào Thùng rác — giữ nguyên.")
    else:
        log(f"🗑 Tập {tap}: đã đưa thư mục “{folder.name}” vào Thùng rác — "
            "khôi phục: mở Thùng rác Windows.")
    return RedirectResponse("/nhandien", status_code=303)


@app.post("/tap/vanlam")
def keep_episode(tap: str = Form("")):
    """Bấm nhãn 🚫 ở bảng tập: AI loại tập nhưng người dùng vẫn muốn làm → đánh dấu
    để ⏩ chạy tiếp, không hỏi AI lại. Chỉ đánh dấu, không xếp việc nào."""
    folder = core.episode_folder(tap.strip())
    if not folder:
        log(f"⚠️ Không thấy thư mục của tập {tap} trong kịch_bản/.")
    else:
        core.loc_the_loai.giu_lai(folder)
        log(f"✅ Tập {tap}: đánh dấu VẪN LÀM — bấm ⏩ Chạy tiếp để nhận diện toàn bộ và làm tiếp.")
    return RedirectResponse("/nhandien", status_code=303)


@app.post("/tap/xoa-tatca")
def delete_all_episodes():
    """Nút 🗑 Xoá hết ở bảng tập: đưa MỌI thư mục tập trong kịch_bản/ vào Thùng
    rác Windows. File rời trong kịch_bản/ (input.docx…) và output/ KHÔNG bị đụng
    — dọn cả những thứ đó thì dùng 🗑 Xóa output ở trang Giọng nói."""
    ly_do = _ly_do_khong_xoa_duoc()
    if ly_do:
        log(f"⚠️ {ly_do}")
        return RedirectResponse("/nhandien", status_code=303)
    ep_dirs = core.gui.episode_dirs()
    bo = core.drop_pending()            # dòng ⏳ đã nạp chưa chạy: chỉ bỏ mục manifest
    if bo:
        log(f"↩ Đã bỏ {bo} link đã nạp (chưa chạy) khỏi bảng tập.")
    if not ep_dirs:
        if not bo:
            log("Không có tập nào trong kịch_bản/ để xoá.")
        return RedirectResponse("/nhandien", status_code=303)
    ok, fail = core.gui.App._send_to_recycle_bin(ep_dirs)
    log(f"🗑 Đã đưa {ok} thư mục tập vào Thùng rác"
        + (f", {fail} thư mục KHÔNG xoá được" if fail else "")
        + " — khôi phục: mở Thùng rác Windows.")
    return RedirectResponse("/nhandien", status_code=303)


@app.get("/api/tap/xoa-rac")
def xem_rac():
    """Số liệu cho hộp xác nhận của nút 🧹 Xoá rác. Không xoá gì."""
    lam, bo = core.tap_don_rac()
    return {"ly_do": _ly_do_khong_xoa_duoc(), "tap": [t["tap"] for t in lam],
            "giu": sum(len(t["giu"]) for t in lam), "con_dang": [t["tap"] for t in lam if t["con_dang"]],
            "gb": round(sum(core.xoa_rac_tap.dung_luong(t["rac"]) for t in lam) / 1024 ** 3, 2),
            "bo": [[ep, ly_do] for ep, ly_do in bo]}


@app.post("/tap/xoa-rac")
def delete_junk():
    """Nút 🧹 Xoá rác (17/12/2026): tập đã dựng xong chỉ giữ video thành phẩm, còn lại vào Thùng rác
    (scripts/xoa_rac_tap.py). Tập đang làm dở không đụng."""
    ly_do = _ly_do_khong_xoa_duoc()
    if ly_do:
        log(f"⚠️ {ly_do}")
        return RedirectResponse("/nhandien", status_code=303)
    lam, bo = core.tap_don_rac()
    xong = loi = 0
    for t in lam:
        try:
            ok, fail = core.xoa_rac_tap.don(t["folder"], t["con_dang"], log)
        except OSError as e:
            log(f"⚠️ Tập {t['tap']}: không dọn được ({e}).")
            ok, fail = 0, 1
        xong, loi = xong + ok, loi + fail
    if lam:
        log(f"🧹 Đã xoá rác {len(lam)} tập: {xong} mục vào Thùng rác"
            + (f", {loi} mục KHÔNG xoá được" if loi else "") + " — video thành phẩm giữ nguyên.")
    else:
        log("🧹 Không có rác để xoá.")
    if bo:
        log(f"ℹ️ Không đụng {len(bo)} tập chưa dựng xong video: {', '.join(ep for ep, _ in bo)}.")
    return RedirectResponse("/nhandien", status_code=303)


# Giá trị start/action của các nút nạp-chạy → chế độ của _run_resume (09/12/2026):
#   resume      ⏩ Nạp file máy & chạy ngay — chỉ cho nguồn CÓ SẴN trên máy (ô có link → từ chối)
#   tai_truoc   ⏬ Nạp link & tải hết — CHỈ tải (đóng Bili23 sau đợt), KHÔNG xếp việc chạy
#   nap         📥 Nạp vào bảng, chưa chạy
#   chay_da_nap ▶ Chạy các tập đã nạp — bỏ qua ô Nguồn, xếp tập đã tick (không tick = mọi tập còn việc)
_CHE_NAP = {"resume": "chay", "tai_truoc": "tai", "nap": "nap", "chay_da_nap": "da_nap"}


def _la_link(src: str) -> bool:
    return str(src or "").strip().lower().startswith(("http://", "https://"))


def _run_resume(request: Request, form, che: str = "chay") -> RedirectResponse:
    """Nút ⏩ Chạy tiếp: chạy ĐÚNG các bước còn thiếu của từng tập, TUẦN TỰ TỪNG TẬP
    (09/11/2026, user chốt): mỗi tập MỘT việc chạy trọn các bước còn thiếu (tải → nhận
    diện → dịch → input.docx → SEO → thumbnail → giọng + video → đăng) rồi mới sang tập
    sau (_xep_tung_tap). Lịch sử: 04/10–08/11 xếp theo ĐỢT (mọi tập cùng một bước rồi mới
    sang bước sau) để gom lượt cần màn hình sáng của Gemini extension; từ 02/11 driver
    extension tự đánh thức màn hình lúc gửi nên không còn lý do gom, và user muốn tập nào
    xong là xong hẳn (máy sập giữa đêm không mất cả mẻ dở dang).

    17/10/2026: link/file đang nằm trong ô Nguồn được NẠP trước (core.register_sources
    — ghi manifest với số tập đã cấp, cờ pending) rồi xếp như mọi tập thiếu đủ bước.
    Trước đây ⏩ chỉ dò thư mục tập, vừa dán link mà bấm ⏩ thì báo "không còn bước
    nào cần chạy" — phải bấm 🎙 (chuỗi theo ô ⛓) mới chạy. Link đã nạp nằm trong
    manifest nên tắt server giữa chừng không mất, mở lại bấm ⏩ là chạy tiếp.

    che (09/12/2026, user: "⏬ sẽ không chạy; thêm nút nạp link local chưa chạy, đợi chỉnh xong
    có nút chạy mới chạy; ⏩ chỉ sáng khi dùng video gốc có sẵn của máy") — xem _CHE_NAP:
      "chay"   ⏩: nạp nguồn trong ô (chỉ file máy; có link → từ chối, bảo dùng ⏬) rồi xếp
               TUẦN TỰ từng tập các bước còn thiếu như trước.
      "tai"    ⏬: nạp link rồi CHỈ xếp việc TẢI của mọi tập có link (mỗi tập một việc, đóng
               Bili23 sau đợt) — KHÔNG xếp việc chạy; tải xong user 🎛 chỉnh trước rồi bấm ▶.
               Link hỏng (mã 76) lộ ngay, hàng đợi tạm dừng, đổi link rồi bấm ⏬ lại.
      "nap"    📥: chỉ nạp vào bảng tập (dòng ⏳ đã nạp), không xếp việc nào.
      "da_nap" ▶: bỏ qua ô Nguồn, xếp tập đã tick (không tick = mọi tập còn việc) chạy trọn
               các bước còn thiếu (tập có link chưa tải thì tải ở đầu việc)."""
    che = che if che in _CHE_NAP.values() else "chay"
    lines = [] if che == "da_nap" else list(dict.fromkeys(
        s.strip() for s in str(form.get("sources", "")).splitlines() if s.strip()))
    if che == "chay" and any(_la_link(s) for s in lines):
        so_link = sum(1 for s in lines if _la_link(s))
        log(f"⛔ ⏩ chỉ dành cho video CÓ SẴN trên máy — ô Nguồn đang có {so_link} link tải về. "
            "Bấm ⏬ Nạp link & tải hết (chỉ tải), tải xong 🎛 chỉnh trước từng tập, rồi ▶ Chạy các tập đã nạp.")
        return _back(request, "/nhandien")
    nap: list[tuple[str, str, bool]] = []
    if lines:
        core.remember_sources(lines)
        nap = core.register_sources(lines)
        moi = [(s, ep) for s, ep, is_new in nap if is_new]
        cu = [ep for _, ep, is_new in nap if not is_new]
        if moi:
            log(f"📥 Đã nạp {len(moi)} nguồn vào bảng tập: " + " · ".join(
                f"tập {ep} ← {core._src_label(s)}" for s, ep in moi))
        if cu:
            log(f"ℹ️ {len(cu)} nguồn đã có tập từ trước → chạy tiếp tập cũ: "
                + ", ".join(f"tập {ep}" for ep in cu))
        # Chỉ rời ô Nguồn những dòng ĐÃ nằm trong manifest (save_manifest lỗi chỉ
        # cảnh báo) — link chưa ghi được thì ở lại ô, không mất.
        da_ghi = core.gui.load_manifest()
        con = [s for s in lines if core.gui.norm_source(s) not in da_ghi]
        if con:
            log(f"⛔ {len(con)} nguồn chưa ghi được vào manifest — giữ lại trong ô Nguồn.")
            nap = [t for t in nap if t[0] not in con]
        core.drop_from_src_draft([s for s in lines if s not in con])
    if che == "nap":
        if nap:
            so_link = sum(1 for s, _, _ in nap if _la_link(s))
            log(f"📥 Đã nạp {len(nap)} nguồn vào bảng tập, CHƯA chạy gì. "
                + (f"{so_link} link cần ⏬ tải về trước thì nút 🎛 mới sáng; " if so_link else "")
                + "🎛 chỉnh trước từng tập (phóng · lật · hình dán) xong bấm ▶ Chạy các tập đã nạp.")
        else:
            log("ℹ️ Ô Nguồn trống — không có gì để nạp.")
        return _back(request, "/nhandien")
    picked = [str(e) for e in form.getlist("tap")]
    rows = core.episode_rows()
    if picked:
        # Có tick tập thì chạy các tập đó + các nguồn vừa nạp (dán link rồi bấm ⏩
        # là muốn link đó chạy, dù đang tick tập khác).
        chon = set(picked) | {ep for _, ep, _ in nap}
        targets = [r for r in rows if r["episode"] in chon]
        if not targets:
            log("⚠️ Không tìm thấy các tập đã chọn — làm mới bảng tập rồi chọn lại.")
            return _back(request, "/nhandien")
    else:
        # Dò cả tập đã dựng đủ video: lượt đăng có thể bị dừng trước khi có biên nhận.
        targets = rows

    # Tôn trọng ô '⬆ tự động đăng' của quy trình: bật thì dựng xong video là nối
    # việc đăng, y như chuỗi ①→③. (Mỗi tập thiếu một kiểu nên chốt 'tts' xét lại
    # theo từng tập ở dưới; ở đây chỉ hỏi ô tick.)
    upload_on = _auto_upload_wanted(["tts"])

    steps_mod.cleanup_tmp()
    queued = 0
    blocked = 0
    deferred_posts = 0
    fb_ban = core.facebook_ban()        # đọc một lần cho cả vòng
    fb_auto = core.facebook_auto()
    options = core.load_options()
    on_channel = core.episodes_on_channel() if upload_on else set()
    # Tập đã có việc ĐANG CHẠY/CHỜ trong hàng đợi chính thì không xếp thêm: bấm ⏩
    # hai lần (hay ⏩ ở ô Nguồn rồi ⏩ ở khối tập) không nhân đôi việc.
    dang_cho = runner.queued_episodes()
    loc = core.loc_the_loai_bat()
    bi_loai = [r["episode"] for r in targets if r.get("ngoai_nhom") and (loc or r.get("bo_tay"))]
    if bi_loai:
        log(f"🚫 Bỏ qua {len(bi_loai)} tập không được duyệt: {', '.join(sorted(bi_loai, key=int))} "
            "— xem lý do ở trang 🚦 Duyệt truyện; vẫn muốn làm thì bấm nhãn 🚫 rồi ⏩.")
        targets = [r for r in targets if r["episode"] not in bi_loai]
    da_xep = 0
    da_dang_thieu_doc: list[str] = []
    viec = []                           # (dòng tập, bước đầu: nhận diện/dịch/input/SEO, bước sau: thumbnail/tts)
    for r in sorted(targets, key=lambda r: int(r["episode"])):
        missing = core.missing_steps(
            r["steps"], fb_ban, options=options,
            upload=upload_on and int(r["episode"]) not in on_channel)
        if not missing:
            continue
        if r["episode"] in dang_cho:
            log(f"⏳ Tập {r['episode']}: đã có việc trong hàng đợi — không xếp thêm.")
            da_xep += 1
            continue
        # 16/12/2026: bật lại video dọc thì tập ĐÃ ĐĂNG từ hồi tắt thiếu bản dọc — không tick thì
        # không tự dựng bù (chỉ làm cho tập sau); muốn có thì tick đúng tập đó.
        s = r["steps"]
        if (not picked and missing == ["tts"] and s.get("upload") and s.get("audio")
                and s.get("video_ngang") and not s.get("doc_cho_seo")):
            da_dang_thieu_doc.append(r["episode"])
            continue
        post = [k for k in missing if k in core.POST_STEPS]
        if post and len(post) == len(missing):
            # Không tick tập: tiếp tục đăng chính/Facebook theo ô tự động đăng.
            # Short lẻ của tập cũ vẫn cần chọn tập rõ ràng để tránh đăng hàng loạt.
            allowed_post = [k for k in post if picked or k == "upload"
                            or (k == "facebook" and fb_auto)]
            if not allowed_post:
                deferred_posts += 1
                continue
            if "upload" in allowed_post:
                steps_mod.queue_upload(r["episode"])
                queued += 1
            if "short" in allowed_post:
                steps_mod.queue_short(r["episode"])
                queued += 1
            if "facebook" in allowed_post:
                steps_mod.queue_facebook(r["episode"])
                queued += 1
            continue
        if "recognize" in missing and not r["source"]:
            log(f"⚠️ Tập {r['episode']}: chưa có bản nhận diện mà không rõ link gốc "
                "→ dán lại link vào ô nhận diện để chạy tập này.")
            blocked += 1
            continue
        viec.append((r, [k for k in missing if k in core.FRONT_STEPS],
                     [k for k in missing if k not in core.FRONT_STEPS]))

    if da_dang_thieu_doc:
        log(f"ℹ️ {len(da_dang_thieu_doc)} tập đã đăng chưa có video dọc/TikTok — không tự dựng bù: "
            f"{', '.join(da_dang_thieu_doc)}. Muốn làm thì tick tập đó rồi ▶.")

    def _xep_dong_bili23() -> None:
        """Việc nhẹ "Đóng app Bili23 (nếu bộ tải tự mở)" (08/11/2026, user yêu cầu) — luôn
        nằm SAU việc tải cuối cùng: việc cũ cùng tên còn chờ thì bỏ đi rồi xếp lại ở cuối
        (bấm ⏩ thêm tập giữa mẻ không làm app đóng rồi phải mở lại). Script tự kiểm: chỉ đóng
        đúng tiến trình bộ tải đã mở, còn task đang tải (myvideo/tay) thì để lượt sau."""
        for j in runner.state()["pending"]:
            if j["title"] == steps_mod.DONG_BILI23_TITLE:
                runner.remove(j["id"])
        runner.enqueue(steps_mod.DONG_BILI23_TITLE, [steps_mod.dong_bili23_step()], light=True)

    def _ten(keys: list[str]) -> str:
        return " → ".join(steps_mod.SINGLE_STEPS.get(k, k) for k in keys)

    def _xep_tung_tap() -> None:
        """TUẦN TỰ TỪNG TẬP (08/11/2026 cho GPT CLI/Firefox; 09/11/2026 cho MỌI cách dịch):
        mỗi tập MỘT việc chạy trọn các bước còn thiếu (tải → nhận diện → dịch → input → SEO →
        thumbnail → giọng + video, dựng xong là nối việc đăng của tập đó) rồi mới sang tập sau.
        Một việc = một lần gọi runner nên bước sau tự thấy kết quả bước trước, không cần
        --require; tập hỏng ở bước nào thì runner dừng tập đó, hàng đợi sang tập kế."""
        nonlocal queued, blocked
        co_link = False                 # có tập ĐÃ XẾP mà phải tải link → cần đóng Bili23 ở cuối
        if che == "tai":
            # ⏬ CHỈ TẢI (09/12/2026 — user: "⏬ sẽ không chạy"): mỗi tập có link một việc chỉ
            # tải (bước "tai" của runner — đã có file thì bộ tải bỏ qua ngay), đóng Bili23 sau
            # đợt, KHÔNG xếp việc chạy. Link hỏng → mã 76 → hàng đợi tạm dừng; app Bili23 lỗi
            # (75) chỉ tạm dừng. Tải xong 🎛 chỉnh trước từng tập rồi ▶ Chạy các tập đã nạp.
            can_tai = [r for r, front, _ in viec if "recognize" in front and _la_link(r["source"])]
            for r in can_tai:
                step, err = steps_mod.resume_step(
                    ["tai"], r["source"], r["episode"],
                    label=f"Tập {r['episode']} — Tải video/audio",
                    # Link hỏng (76) hay video quá dài (74): bỏ luôn việc còn lại của tập.
                    on_fail_codes=(steps_mod.LINK_HONG_CODE, steps_mod.QUA_DAI_CODE))
                if err:
                    log(f"⛔ {err}")
                    blocked += 1
                    continue
                # tat_may=False: ⏬ không bao giờ kích hoạt ô ⏻/🌙 (13/12/2026, power.py).
                runner.enqueue(f"⏬ Tải tập {r['episode']}", [step], episodes=[r["episode"]],
                               tat_may=False)
                queued += 1
            if can_tai:
                _xep_dong_bili23()      # đóng app ngay sau đợt tải
            else:
                log("ℹ️ ⏬ Không có tập nào cần tải (video đã có trên máy hoặc nguồn là file) "
                    "— 🎛 chỉnh trước rồi bấm ▶ Chạy các tập đã nạp.")
            return
        for r, front, back in viec:
            keys = list(front) + list(back)
            tai = "recognize" in front and _la_link(r["source"])
            if tai:
                keys.insert(0, "tai")
            step, err = steps_mod.resume_step(
                keys, r["source"], r["episode"], upload=upload_on,
                label=f"Tập {r['episode']} — {_ten(keys)}")
            if err:
                log(f"⛔ {err}")
                blocked += 1
                continue
            runner.enqueue(f"⏩ Tập {r['episode']} · {_ten(keys)}", [step],
                           episodes=[r["episode"]])
            queued += 1
            co_link = co_link or tai
        if co_link:
            _xep_dong_bili23()      # sau tập CUỐI — giữa các tập còn cần app

    if viec:
        if che == "tai":
            so_tai = sum(1 for r, front, _ in viec
                         if "recognize" in front and _la_link(r["source"]))
            if so_tai:
                log(f"🧭 ⏬ CHỈ TẢI: tải video/audio của {so_tai} tập có link rồi đóng Bili23 — KHÔNG "
                    "chạy gì thêm. Tải xong: 🎛 từng tập ở bảng (phóng · lật · hình dán) → 💾 → "
                    "▶ Chạy các tập đã nạp. Link hỏng → hàng đợi tạm dừng, đổi link rồi bấm ⏬ lại.")
        else:
            log(f"🧭 {'▶' if che == 'da_nap' else '⏩'} chạy TUẦN TỰ từng tập ({len(viec)} tập): xong "
                "trọn các bước của tập này mới sang tập sau; tập đã dựng đủ mà chưa đăng thì xếp đăng "
                "ngay (hàng đợi đăng riêng).")
        _xep_tung_tap()
    if not queued and che == "tai":
        if not viec and not blocked:
            log("ℹ️ ⏬ Không có tập nào còn việc để tải.")
    elif not queued:
        if blocked:
            log("⚠️ Có tập còn thiếu bước nhưng chưa xếp chạy được — xem lý do ở trên.")
        elif da_xep:
            log(f"ℹ️ {da_xep} tập còn việc đều đã nằm trong hàng đợi — chờ chạy xong.")
        elif deferred_posts:
            log(f"ℹ️ Còn {deferred_posts} tập chỉ thiếu bước đăng Short/Facebook "
                "— tick các tập muốn đăng rồi bấm Chạy tiếp.")
        else:
            log("✅ Không còn bước nào cần chạy theo cài đặt hiện tại.")
    return _back(request, "/nhandien")


def _run_retranslate(request: Request, form) -> RedirectResponse:
    """Nút 🔁 Dịch lại đoạn (Trống): mỗi tập MỘT việc chạy scripts/dich_lai_trong.py —
    gửi từng đoạn "(trống)" của gemini_result.docx lên Gemini đúng một lần rồi ghi
    lại để người dùng kiểm. Không tick tập nào → mọi tập đang có đoạn trống."""
    picked = [str(e) for e in form.getlist("tap")]
    rows = core.episode_rows()
    if picked:
        targets = [r for r in rows if r["episode"] in picked]
    else:
        targets = [r for r in rows if r["trong"]]
        log(f"ℹ️ Không tick tập nào → dịch lại đoạn trống của {len(targets)} tập.")

    queued = 0
    for r in sorted(targets, key=lambda r: int(r["episode"])):
        if not r["trong"]:
            log(f"✅ Tập {r['episode']}: không có đoạn trống — bỏ qua.")
            continue
        runner.enqueue(f"Tập {r['episode']} — 🔁 dịch lại {len(r['trong'])} đoạn trống",
                       steps_mod.retranslate_steps(r["episode"], r["trong"]))
        queued += 1
    if not queued:
        log("✅ Không tập nào còn đoạn (trống) trong gemini_result.docx.")
    return _back(request, "/nhandien")


@app.post("/nhandien")
async def run_recog(request: Request):
    form = await request.form()
    action = str(form.get("action", ""))
    if action in _CHE_NAP:
        _save_model_speed(form)      # nhớ model + tốc độ như các nút khác
        return _run_resume(request, form, che=_CHE_NAP[action])
    if action == "retranslate":
        _save_model_speed(form)
        steps_mod.cleanup_tmp()
        return _run_retranslate(request, form)
    if action not in _BATCH_BUTTONS:
        # vd nút "③ Gửi SEO" (action=seo) / "🚀 ②→④" (action=full) đã bỏ 04/10/2026,
        # còn trên trang mở từ trước
        log("⚠️ Nút này đã đổi — tải lại trang (F5) rồi bấm lại.")
        return _back(request, "/nhandien")

    _save_model_speed(form)
    label, chain = _BATCH_BUTTONS[action]
    force = bool(form.get("force"))
    steps_mod.cleanup_tmp()

    if action == "recognize":
        lines = [s.strip() for s in str(form.get("sources", "")).splitlines() if s.strip()]
        if not lines:
            log("⚠️ Chưa nhập link hoặc file nào để nhận diện.")
            return _back(request, "/nhandien")
        queued: list[str] = []
        for src in lines:
            built, err = steps_mod.build_steps(chain, source=src, force=force)
            if err:
                log(f"⛔ {err}")
                break
            runner.enqueue(steps_mod.title_for(src, "", chain), built)
            queued.append(src)
        core.drop_from_src_draft(queued)  # đã xếp hàng → rời ô Nguồn, khỏi chạy trùng
        return _back(request, "/nhandien")

    if action == "upload" and not _upload_ready():
        return _back(request, "/nhandien")

    picked = [str(e) for e in form.getlist("tap")]
    lines = list(dict.fromkeys(s.strip() for s in str(form.get("sources", "")).splitlines()
                               if s.strip()))
    if action == "translate" and not picked and lines:
        # ② ngay dưới ô Nguồn ở Home: ưu tiên nguồn vừa nhập khi chưa tick tập.
        # Nhận diện là điều kiện để dịch; dùng lại bản đã có, kể cả khi yêu cầu
        # làm lại bước ②. Runner tự tìm tập cũ theo manifest lúc đến lượt chạy.
        core.remember_sources(lines)
        log(f"ℹ️ Chạy {len(lines)} nguồn trong ô Nguồn cho “{label}” "
            "— tự nhận diện nếu chưa có bản tiếng Trung.")
        queued: list[str] = []
        for src in lines:
            prereq, err = steps_mod.build_steps(["recognize"], source=src)
            if not err:
                built, err = steps_mod.build_steps(chain, source=src, force=force)
            if err:
                log(f"⛔ {err}")
                break
            runner.enqueue(steps_mod.title_for(src, "", chain), prereq + built)
            queued.append(src)
        core.drop_from_src_draft(queued)
        return _back(request, "/nhandien")

    rows = core.episode_rows()
    if picked:
        targets = [r for r in rows if r["episode"] in picked]
    else:
        ready = _BATCH_READY[action]
        targets = [r for r in rows if ready(r["steps"])]
        log(f"ℹ️ Không tick tập nào → chạy {len(targets)} tập đủ điều kiện cho “{label}”.")

    if action == "upload":
        # Loại tập mà KÊNH đã có (đăng tay từ trước, không có youtube_upload.json).
        on_channel = core.episodes_on_channel()
        skipped = [r["episode"] for r in targets if int(r["episode"]) in on_channel]
        targets = [r for r in targets if int(r["episode"]) not in on_channel]
        if skipped:
            upload_runner.note(f"♻ Bỏ qua {len(skipped)} tập kênh đã có: "
                               f"{', '.join(skipped)}.")

    if not targets:
        log(f"⚠️ Không có tập nào để chạy “{label}”.")
        return _back(request, "/nhandien")

    # Nút ④ dựng video hàng loạt cũng phải TÔN TRỌNG ô '⬆ tự động đăng', y như chuỗi
    # ①→③ và nút ⏩ chạy tiếp. Trước đây chỗ này quên truyền upload= nên bấm ④ là mẻ
    # đó KHÔNG BAO GIỜ tự đăng dù ô tick đang bật — dựng xong, hàng đợi rỗng, máy tắt.
    upload = _auto_upload_wanted(chain)

    for r in sorted(targets, key=lambda r: int(r["episode"])):
        # Đăng đi hàng đợi RIÊNG (song song), các bước khác đi hàng đợi chính.
        if action == "upload":
            steps_mod.queue_upload(r["episode"])
            continue
        built, err = steps_mod.build_steps(chain, source=r["source"],
                                           episode=r["episode"], force=force,
                                           upload=upload)
        if err:
            log(f"⛔ {err}")
            break
        runner.enqueue(steps_mod.title_for("", r["episode"], chain), built,
                       episodes=[r["episode"]])
    return _back(request, "/nhandien")


# ── Khối Đăng YouTube ───────────────────────────────────────────────────────
def _save_upload_from_form(form) -> dict:
    """Lưu cài đặt đăng + ô 'tự động đăng'. Mọi checkbox trên form này đều hiển thị
    nên suy 'vắng mặt = tắt' ở đây là đúng."""
    data = {
        "category_id": str(form.get("category_id", "") or "22"),
        "privacy": str(form.get("privacy", "") or "schedule"),
        "made_for_kids": "made_for_kids" in form,
        "contains_ai": "contains_ai" in form,
    }
    # ⏰ Khung giờ đăng mỗi ngày (08/12/2026): chỉ ghi khi form CÓ ô — trang cũ còn mở
    # gửi thiếu ô mà ghi đè là reset về mặc định. Chuỗi gõ tự do → ["08:00", "12:00", …].
    if "khung_gio" in form:
        data["khung_gio"] = core.khung_gio_text(str(form.get("khung_gio") or ""))
    cfg = core.save_upload_settings(data)
    pipe = core.load_pipeline()
    pipe["upload"] = "upload" in form
    backend = str(form.get("upload_backend", "") or "").strip().lower()
    if backend in core.UPLOAD_BACKENDS:
        pipe["upload_backend"] = backend
    core.save_pipeline(pipe)
    return cfg


@app.post("/dangyoutube/luu")
async def save_upload(request: Request):
    form = await request.form()
    cfg = _save_upload_from_form(form)
    auto = "BẬT" if core.load_pipeline().get("upload") else "TẮT"
    khung = " & ".join(cfg.get("khung_gio") or [])
    log(f"💾 Đã lưu cài đặt đăng YouTube (tự động đăng: {auto} · danh mục "
        f"{cfg.get('category_id')} · {cfg.get('privacy')} · trẻ em: "
        f"{cfg.get('made_for_kids')} · AI: {cfg.get('contains_ai')} · ⏰ {khung}).")
    return _saved(request, "/", f"✓ Đã lưu — tự động đăng: {auto} · ⏰ {khung} "
                                f"({len(cfg.get('khung_gio') or [])} tập/ngày)")


@app.post("/dangyoutube/chay")
async def run_upload_now(request: Request):
    """Nút '⬆ Đăng ngay': lưu cài đặt rồi xếp các tập chưa đăng vào hàng đợi đăng."""
    _save_upload_from_form(await request.form())
    if not _upload_ready():
        return _back(request, "/")
    pending = core.episodes_pending_upload()
    # Hai dòng này đi qua upload_runner.note để LỌT vào nhật ký hàng đợi đăng: bấm
    # nút mà không có tập nào đủ điều kiện thì phải thấy LÝ DO ngay trên trang/GUI,
    # chứ không phải im lìm như hỏng.
    if not pending:
        upload_runner.note("⚠️ Không có tập nào cần đăng (thiếu video/SEO, "
                           "hoặc kênh đã có hết).")
        return _back(request, "/")
    upload_runner.note(f"⬆ Xếp {len(pending)} tập vào hàng đợi đăng: {', '.join(pending)}")
    for ep in pending:
        steps_mod.queue_upload(ep)
    return _back(request, "/")


# Luồng đang chạy phiên đăng nhập Google (None = không có). Chỉ cho MỘT phiên: hai
# lần bấm là hai cửa sổ Google, cái sau ghi đè token của cái trước.
_login_thread: threading.Thread | None = None


def _do_youtube_login() -> None:
    """Thân của luồng đăng nhập. Mọi dòng đều qua upload_runner.note để hiện ngay
    trong khối hàng đợi đăng (trang tự hỏi lại mỗi 2 giây) — người bấm nút thấy được
    tiến trình, chứ luồng nền mà im lìm thì không biết còn sống hay đã chết."""
    chan, err = core.youtube_login(upload_runner.note)
    if err:
        upload_runner.note(f"⛔ Đăng nhập YouTube thất bại: {err}")
        return
    slot = core.next_publish_slot_text()
    upload_runner.note(
        f"✅ Đã đăng nhập YouTube — kênh: {chan['title']} ({chan['id']}) — "
        f"{chan['video_count']} video."
        + (f" Khung giờ trống kế tiếp: {slot}." if slot else ""))


@app.post("/dangyoutube/dangnhap")
def youtube_login(request: Request):
    """Nút '🔑 Đăng nhập YouTube': mở cửa sổ Google ngay trên máy này.

    Chạy ở LUỒNG NỀN rồi trả trang về liền. Đăng nhập mất từ vài giây tới vài phút
    (chọn tài khoản, cấp quyền) — chờ trong handler là uvicorn treo, trang đứng hình
    và chính cái tab đang mở cũng không tải nổi.
    """
    global _login_thread
    if _login_thread is not None and _login_thread.is_alive():
        upload_runner.note("⏳ Cửa sổ đăng nhập Google đang mở sẵn — làm nốt ở cửa "
                           "sổ đó (bấm hai lần là hai phiên, phiên sau đè token "
                           "phiên trước).")
        return _back(request, "/")
    upload_runner.note("🔑 Đang mở trình duyệt để đăng nhập YouTube — chọn tài khoản "
                       "và bấm Cho phép trong cửa sổ vừa hiện ra (chờ tối đa 5 phút).")
    _login_thread = threading.Thread(target=_do_youtube_login, daemon=True,
                                     name="youtube-login")
    _login_thread.start()
    return _back(request, "/")


# ── Khối Đăng Facebook (Page MimiAudio) ─────────────────────────────────────
def _fb_picked(form) -> list[str]:
    """Các tập được tick trong bảng; không tick ô nào = tất cả tập chưa đăng."""
    return [str(e) for e in form.getlist("fbtap")]


def _fb_ctx(note: str = "", note_top: bool = False) -> dict:
    """Ngữ cảnh khối Đăng Facebook: danh sách chờ + lịch Page (đọc đĩa, không gọi
    mạng) kèm trạng thái hàng đợi.

    `busy` để khối tự gọi lại /partials/facebook mỗi 6s trong lúc hàng đợi
    Facebook còn việc: bấm 🔄 xong là bảng tự vẽ lại theo lịch mới đọc được, khỏi
    phải nhớ tải lại trang. Hết việc thì bản vẽ mới không còn hx-get nên vòng làm
    mới tự tắt.
    `note_top`: mẩu trả lời đặt cạnh ô radio bản đăng (đầu khối) thay vì cạnh
    hàng nút cuối khối — cho nút vừa bấm ở đâu thì thấy trả lời ở đó."""
    ctx = core.facebook_pending()
    ctx["busy"] = fb_runner.busy()
    ctx["note"] = note
    ctx["note_top"] = note_top
    return ctx


def _fb_block(request: Request, note: str, fallback: str = "/",
              note_top: bool = False):
    """Trả lời cho các nút của khối: htmx thì thay CHÍNH khối đó bằng bản mới vẽ
    (kèm mẩu trả lời cạnh nút), không có JS thì chuyển hướng như cũ."""
    if request.headers.get("hx-request"):
        return templates.TemplateResponse(request, "_form_facebook.html",
                                          {"fb": _fb_ctx(note, note_top)})
    return _back(request, fallback)


@app.get("/partials/facebook", response_class=HTMLResponse)
def partial_facebook(request: Request):
    """Khối Đăng Facebook vẽ lại — vòng tự làm mới của #fbblock gọi vào đây."""
    return templates.TemplateResponse(request, "_form_facebook.html",
                                      {"fb": _fb_ctx()})


@app.post("/dangfacebook/chay")
async def run_facebook_schedule(request: Request):
    """Nút '📘 Đăng các tập chưa đăng': chạy dang_video_facebook.py trong hàng đợi
    ĐĂNG (kế hoạch + tiến trình hiện ở nhật ký hàng đợi đăng)."""
    picked = _fb_picked(await request.form())
    fb_runner.note("📘 Xếp việc lên lịch Facebook (9h/19h)"
                   + (f" — các tập: {', '.join(picked)}." if picked
                      else " — tất cả tập chưa đăng."))
    fb_runner.enqueue("📘 Lên lịch Facebook (9h/19h)",
                      steps_mod.facebook_steps(dry_run=False, episodes=picked))
    return _fb_block(request, "✓ Đã xếp việc — theo dõi ở khối Hàng đợi")


@app.post("/dangfacebook/xemtruoc")
async def preview_facebook_schedule(request: Request):
    """Nút '🔍 Xem kế hoạch': chạy bản --dry-run — chỉ in kế hoạch, không đăng."""
    picked = _fb_picked(await request.form())
    # light=True: việc xem trước không được tính vào heavy_busy — kẻo ô ⏻ thấy
    # "bận rồi rảnh" mà đếm giờ tắt máy chỉ vì một cú bấm.
    fb_runner.enqueue("📘 Kế hoạch Facebook (xem trước, không đăng)",
                      steps_mod.facebook_steps(dry_run=True, episodes=picked),
                      light=True)
    return _fb_block(request, "🔍 Đang xem — kế hoạch hiện ở khối Hàng đợi")


@app.post("/dangfacebook/quet")
def scan_facebook_page(request: Request):
    """Nút '🔄 Cập nhật lịch Page': đọc lại bài đã đăng + lịch đang chờ + số phận
    từng bài script đã xếp (bị xoá / bị dời giờ), rồi cập nhật sổ. Bảng tập chưa
    đăng và bảng lịch vẽ lại theo — khối tự làm mới nên xong là thấy ngay.
    Cũng là việc nhẹ (chỉ gọi vài request đọc)."""
    fb_runner.enqueue("🔄 Cập nhật lịch Page Facebook",
                      steps_mod.facebook_steps(only_scan=True), light=True)
    return _fb_block(request, "🔄 Đang đọc lại lịch Page — bảng tự cập nhật khi xong")


@app.post("/dangfacebook/tudong")
async def toggle_facebook_auto(request: Request):
    """Ô "📘 Dựng xong thì tự lên lịch Facebook".

    Form này CHỈ có mỗi ô đó nên suy được "vắng mặt = bỏ tick" (giống ô ⏻)."""
    on = bool((await request.form()).get("on"))
    core.save_web_settings({"fb_auto": on})
    log("📘 Bật tự động lên lịch Facebook: dựng xong video tập nào là xếp lịch "
        "Page tập đó, chạy song song với đăng YouTube." if on
        else "📘 Đã tắt tự động lên lịch Facebook.")
    return _saved(request, "/",
                  "✓ Đã bật tự động lên lịch Facebook" if on
                  else "✓ Đã tắt tự động lên lịch Facebook")


@app.post("/dangfacebook/ban")
async def choose_facebook_ban(request: Request):
    """Ô radio "Bản đăng lên Page": full (facebook.mp4 trọn tập) hay ngan
    (tiktok.mp4 cắt ngắn giống TikTok). Lưu vào web_settings.json khoá fb_ban.

    Trả về CẢ KHỐI vẽ lại (không chỉ mẩu "đã lưu"): bảng tập chưa đăng đổi theo
    bản — cột Video/Cỡ, tiêu đề (bản ngắn mở đầu "Full ở"), và tập nào bị bỏ vì
    thiếu video của bản đó — nên phải vẽ lại mới thấy đúng. Áp cho cả tự động
    lẫn nút 📘 đăng tay; script đọc lúc chạy nên việc đang chờ cũng theo."""
    ban = str((await request.form()).get("ban") or "").strip().lower()
    if ban not in ("full", "ngan"):
        return _fb_block(request, "⚠️ Bản không hợp lệ — giữ nguyên", note_top=True)
    core.save_web_settings({"fb_ban": ban})
    log("📘 Đăng Page bản CẮT NGẮN giống TikTok (tiktok.mp4) — tập chưa dựng TikTok "
        "sẽ bị bỏ qua có báo, không đăng bản full thay." if ban == "ngan"
        else "📘 Đăng Page bản FULL (facebook.mp4, trọn tập).")
    return _fb_block(request,
                     "✓ Sẽ đăng bản cắt ngắn giống TikTok" if ban == "ngan"
                     else "✓ Sẽ đăng bản full", note_top=True)


# ── Trang Thumbnail ─────────────────────────────────────────────────────────
@app.get("/thumbnail", response_class=HTMLResponse)
def page_thumbnail(request: Request, tap: str = ""):
    return _page(request, "thumbnail.html", active="thumbnail", q=runner.state(),
                 **_thumb_ctx(tap))


def _save_thumb_from_form(form) -> None:
    """Nhớ tuỳ chọn khối Thumbnail. Mọi ô ở đây đều hiển thị trên form nên suy
    'checkbox vắng mặt = tắt' là đúng."""
    core.save_web_settings({
        "thumb_photo": str(form.get("photo", "")),
        "thumb_doc": "doc" in form,
    })
    # 🌐 Pixabay (09/12/2026) — key đi vào YOUTUBE/pixabay.json, không vào web_settings.
    # Ô key chỉ có mặt khi form thumbnail gửi lên (các form khác không có ô này).
    if "pixabay_q" in form or "pixabay_key" in form:
        try:
            core.pixabay_luu("pixabay_bat" in form, str(form.get("pixabay_key", "")),
                             str(form.get("pixabay_q", "")))
        except Exception as e:
            log(f"⚠️ Không lưu được cấu hình Pixabay: {e}")
    # 🤖 AI bố cục tiêu đề (09/12/2026): hidden "bocuc_co" đánh dấu form có ô này.
    if "bocuc_co" in form:
        try:
            core.bocuc_luu("bocuc_bat" in form, "bocuc_mau" in form)
        except Exception as e:
            log(f"⚠️ Không lưu được cấu hình bố cục AI: {e}")


@app.post("/thumbnail/luu")
async def save_thumb_only(request: Request):
    """Nút 💾 của khối Thumbnail: chỉ lưu tuỳ chọn, không tạo ảnh."""
    _save_thumb_from_form(await request.form())
    web = core.load_web_settings()
    px = core.pixabay_cau_hinh()
    log(f"💾 Đã lưu tuỳ chọn thumbnail (ảnh nền: "
        f"{web['thumb_photo'] or 'ngẫu nhiên'} · bản dọc: "
        f"{'có' if web['thumb_doc'] else 'không'} · Pixabay: "
        f"{'bật' if px['bat'] else 'tắt'}, key {px['key_an']}, từ khoá “{px['q']}”).")
    return _saved(request, "/thumbnail")


@app.post("/thumbnail/bocuc/thu")
async def bocuc_try(request: Request):
    """Nút 🤖 Thử: hỏi AI bố cục cho tiêu đề đang gõ (không tạo ảnh). Trả tiêu đề đánh dấu
    cạnh nút để dán lại vào ô tiêu đề (dòng cách ' // ', [cụm] nhấn, ^dòng to)."""
    form = await request.form()
    try:
        ok, msg = core.bocuc_thu(str(form.get("title", "")))
    except Exception as e:
        ok, msg = False, f"lỗi: {e}"
    log(("🤖 Bố cục AI: " if ok else "❌ Bố cục AI: ") + msg)
    import html as _html
    return _saved(request, "/thumbnail", note=("✅ " if ok else "❌ ") + _html.escape(msg))


@app.post("/thumbnail/pixabay/thu")
async def pixabay_try(request: Request):
    """Nút 🔌 Thử key: gọi API Pixabay với key + từ khoá đang gõ (không lưu, không tải
    ảnh). Trả mẩu chữ đặt cạnh nút (htmx)."""
    form = await request.form()
    ok, msg = core.pixabay_thu(str(form.get("pixabay_key", "")), str(form.get("pixabay_q", "")))
    log(("✅ Pixabay: " if ok else "❌ Pixabay: ") + msg)
    return _saved(request, "/thumbnail", note=("✅ " if ok else "❌ ") + msg)


@app.post("/thumbnail")
async def make_thumbnail(request: Request):
    form = await request.form()
    _save_thumb_from_form(form)     # bấm tạo ảnh cũng nhớ lựa chọn, như các khối khác
    title = str(form.get("title", "")).strip()
    # Ô "Tập" quyết định thư mục + tên file thumbnail<tập>.png; ảnh không in số tập.
    episode = str(form.get("episode", "")).strip()
    episode = episode.zfill(2) if episode.isdecimal() else ""
    if not title:
        log("⚠️ Chưa nhập tiêu đề cho thumbnail.")
        return _back(request, "/thumbnail")
    if episode and not core.episode_folder(episode):
        log(f"ℹ️ Tập {episode} chưa có thư mục → ảnh lưu tạm vào kịch_bản/; "
            "quy trình sẽ tạo lại đúng chỗ khi chạy tập này.")
    built = steps_mod.thumbnail_steps(title, episode=episode,
                                      photo=str(form.get("photo", "")),
                                      doc=bool(form.get("doc")))
    runner.enqueue(f"Thumbnail tập {episode or '—'}", built)
    return _back(request, f"/thumbnail?tap={episode}")


@app.get("/api/tieude")
def api_episode_title(tap: str = ""):
    """Tiêu đề SEO của một tập — ô "Tập" của khối Thumbnail đổi là app.js điền sẵn ô
    Tiêu đề tại chỗ (trước đây chuyển hẳn sang /thumbnail?tap=…, rời cả trang Home)."""
    folder = core.episode_folder(tap) if tap else None
    blocks = core.seo_blocks(folder, tap) if folder else None
    return JSONResponse({"title": (blocks or {}).get("title", "")})


@app.get("/tap/{episode}/thumbnail")
def episode_thumbnail(episode: str):
    folder = core.episode_folder(episode)
    if folder:
        png = folder / f"thumbnail{episode}.png"
        if png.exists():
            return FileResponse(str(png))
    return JSONResponse({"error": "chưa có thumbnail"}, status_code=404)


@app.get("/tap/{episode}/thumbnail-doc")
def episode_thumbnail_doc(episode: str):
    folder = core.episode_folder(episode)
    if folder:
        png = folder / f"thumbnail{episode}_dọc.png"
        if png.exists():
            return FileResponse(str(png))
    return JSONResponse({"error": "chưa có thumbnail dọc"}, status_code=404)


# ── Hàng đợi ────────────────────────────────────────────────────────────────
@app.get("/api/trangthai")
def api_state():
    """Trạng thái gọn dạng JSON — cho cửa sổ bật server (myvoice/chay.py) và tiến
    trình khác biết còn việc đang chạy không. Chỉ coi là RẢNH khi CẢ hàng đợi chính
    lẫn hàng đợi đăng YouTube/Facebook đều hết việc.

    Kèm luôn trạng thái ô ⏻ “xong hết thì tắt máy” / 🌙 “cho máy ngủ”: hai ô bên cửa
    sổ chay.py chỉ là công tắc từ xa của hai ô trên trang web (bộ đếm nằm ở power.py),
    nên nó cần soi lại chỗ này để vẽ đúng tick + đếm ngược."""
    q = runner.state()
    shut = power.watcher.state()
    return {
        # heavy_busy: việc "light" (xem kế hoạch Facebook…) không tính — một cú
        # bấm xem trước không phải là "mẻ đã chạy xong".
        "busy": runner.heavy_busy(),
        # Gộp hàng đợi Facebook vào đây: đang tải video lên Page thì TUYỆT ĐỐI
        # không được tắt máy.
        "upload_busy": upload_runner.heavy_busy() or fb_runner.heavy_busy(),
        "current": (q.get("current") or {}).get("title", ""),
        "pending": len(q.get("pending") or []),
        "shutdown_armed": shut["armed"],          # bật ⏻ HOẶC 🌙
        "shutdown_mode": shut["mode"],            # "" / "shutdown" / "sleep" (31/10/2026)
        "shutdown_left": shut["left"],
        "shutdown_delay_min": shut["delay_min"],  # số phút của chế độ đang bật
        "sleep_delay_min": shut["sleep_delay_min"],
    }


# ── 📊 VRAM còn trống (card 8GB dùng chung với Chrome — thấy sắp cạn thì khoan
# xếp mẻ mới, kẻo model tràn sang RAM chậm gấp chục lần). Hỏi nvidia-smi tối đa
# 5 giây/lần dù khối hàng đợi vẽ lại 2 giây/lần; máy không có nvidia thì thôi.
# Cùng khuôn với đồng hồ VRAM bên myvideo/web/server.py. #
_VRAM_CACHE: dict = {"t": 0.0, "v": None}


def _vram() -> dict | None:
    now = time.time()
    if now - _VRAM_CACHE["t"] < 5:
        return _VRAM_CACHE["v"]
    v = None
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3,
            creationflags=0x08000000 if sys.platform == "win32" else 0)
        used, total = (int(x) for x in r.stdout.strip().splitlines()[0].split(","))
        v = {"used": used, "total": total, "free": total - used,
             "pct": round(100 * used / total),
             "warn": total - used < 1500}       # dưới ~1.5GB là sắp tràn
    except Exception:
        v = None
    _VRAM_CACHE.update(t=now, v=v)
    return v


@app.get("/partials/queue", response_class=HTMLResponse)
def partial_queue(request: Request):
    return templates.TemplateResponse(
        request, "_queue.html",
        {"q": runner.state(), "qu": upload_runner.state(),
         "ulog": upload_log.tail(8), "upct": upload_log.percent,
         "qf": fb_runner.state(), "flog": fb_log.tail(8),
         "shutq": power.watcher.state(), "vram": _vram()})


@app.get("/nhatky", response_class=HTMLResponse)
def page_nhatky(request: Request, ngay: str = "", daydu: int = 0):
    """📜 Nhật ký hàng đợi đọc lại từ TỆP (web/nhatky/hangdoi_<ngày>.log, 05/11/2026).

    Console của server chỉ nằm trong RAM: mẻ chạy đêm xong ô ⏻ tắt máy là mất hết, sáng
    ra không biết vì sao dừng. Mặc định chỉ hiện các MỐC CHÍNH (việc bắt đầu/xong/lỗi,
    bước, tắt máy) của ngày mới nhất; ?daydu=1 hiện mọi dòng, ?ngay=YYYY-MM-DD chọn
    ngày (ngày lạ → ngày mới nhất; doc_nhat_ky chỉ nhận ngày CÓ tệp nên không lọt đường
    dẫn tuỳ ý)."""
    ngay, raw, tong = doc_nhat_ky(ngay, chi_moc=not daydu)
    lines = []
    for ln in raw:                      # mỗi dòng trong tệp: "HH:MM:SS  nội dung"
        text = ln[10:]
        dau = text.lstrip()
        lines.append({"gio": ln[:8], "text": text,
                      "cls": ("l-loi" if dau.startswith(("❌", "⛔", "Lỗi")) else
                              "l-canh" if dau.startswith("⚠") else "")})
    thu_muc = thu_muc_nhat_ky()
    return _page(request, "nhatky.html", active="log", ngay=ngay, lines=lines, tong=tong,
                 daydu=bool(daydu), cac_ngay=cac_ngay_nhat_ky(), giu_ngay=NHATKY_GIU_NGAY,
                 thu_muc=str(thu_muc) if thu_muc else "",
                 tep=str(thu_muc / f"hangdoi_{ngay}.log") if thu_muc and ngay else "")


@app.get("/api/nhatky-dang")
def api_upload_log(since: int = -1):
    """Nhật ký hàng đợi ĐĂNG cho tiến trình khác (GUI) đọc.

    since < 0 nghĩa là “chỉ lấy từ giờ trở đi”: trả về số thứ tự hiện tại kèm danh
    sách rỗng, để GUI vừa mở không đổ ra cả mẻ đăng từ hôm trước.
    """
    if since < 0:
        return JSONResponse({"next": upload_log.seq, "lines": [],
                             "percent": upload_log.percent})
    seq, lines = upload_log.since(since)
    return JSONResponse({"next": seq, "lines": lines, "percent": upload_log.percent})


@app.post("/hangdoi/tatmay", response_class=HTMLResponse)
async def queue_shutdown(request: Request):
    """Hai ô "⏻ Xong hết thì tắt máy" (on=1) / "🌙 Xong hết thì cho máy ngủ" (ngu=1).
    (🌙 bỏ 26/10/2026, user cho quay lại 31/10/2026 — cùng một bộ đếm, một chế độ.)

    Form này CHỈ có hai ô đó, nên ở đây suy được "vắng mặt = bỏ tick" — điều
    không làm được ở các form nhiều ô khác trong file này. Hai ô loại trừ nhau
    (JS trên trang bỏ tick ô kia); không JS mà gửi cả hai thì lấy 🌙 — nhẹ tay hơn,
    lỡ sai thì chạm chuột là dậy.

    Trả thẳng khối hàng đợi (htmx thay tại chỗ) để tick xong thấy đếm ngược ngay,
    không nhảy trang; trình duyệt tắt JS thì rơi về kiểu chuyển hướng như các nút
    hàng đợi khác.
    """
    form = await request.form()
    mode = "sleep" if form.get("ngu") else ("shutdown" if form.get("on") else "")
    power.watcher.arm(mode)
    if request.headers.get("HX-Request"):
        return partial_queue(request)
    return _back(request)


def _back(request: Request, fallback: str = "/") -> RedirectResponse:
    """Về đúng trang vừa bấm — nút hàng đợi có mặt ở nhiều trang."""
    ref = request.headers.get("referer", "")
    return RedirectResponse(ref or fallback, status_code=303)


def _saved(request: Request, fallback: str, note: str = "✓ Đã lưu"):
    """Trả lời cho các nút 💾 CHỈ LƯU: bấm qua htmx thì trả mẩu "✓ đã lưu" đặt
    vào ô .luunote cạnh nút — KHÔNG tải lại trang, khỏi mất chỗ đang cuộn và
    các ô đang gõ dở. Không có JS thì rơi về chuyển hướng như cũ."""
    if request.headers.get("hx-request"):
        return HTMLResponse(f'<span class="savenote">{note}</span>')
    return _back(request, fallback)


@app.post("/hangdoi/{action}")
def queue_action(action: str, request: Request):
    {"pause": runner.pause, "resume": runner.resume,
     "skip": runner.skip_current, "stop": runner.stop_all}.get(action, lambda: None)()
    return _back(request)


@app.post("/hangdoi/bo/{job_id}")
def queue_remove(job_id: int, request: Request):
    runner.remove(job_id)
    return _back(request)


@app.post("/hangdoidang/{action}")
def upload_queue_action(action: str, request: Request):
    """Điều khiển RIÊNG hàng đợi đăng — dừng việc tải lên không đụng gì tới việc
    dựng video đang chạy, và ngược lại."""
    {"pause": upload_runner.pause, "resume": upload_runner.resume,
     "skip": upload_runner.skip_current,
     "stop": upload_runner.stop_all}.get(action, lambda: None)()
    return _back(request)


@app.post("/hangdoidang/bo/{job_id}")
def upload_queue_remove(job_id: int, request: Request):
    upload_runner.remove(job_id)
    return _back(request)


@app.post("/hangdoifb/{action}")
def fb_queue_action(action: str, request: Request):
    """Điều khiển RIÊNG hàng đợi Facebook — nó chạy song song với hai hàng kia."""
    {"pause": fb_runner.pause, "resume": fb_runner.resume,
     "skip": fb_runner.skip_current,
     "stop": fb_runner.stop_all}.get(action, lambda: None)()
    return _back(request)


@app.post("/hangdoifb/bo/{job_id}")
def fb_queue_remove(job_id: int, request: Request):
    fb_runner.remove(job_id)
    return _back(request)


# ── Cài đặt ─────────────────────────────────────────────────────────────────
_NUM_KEYS = {"chunk": int,
             "pitch": float,   # tông giọng (bán cung), "+2.0" / "2,5" đều đọc được
             "am_luong_db": float,   # 🔊 âm lượng cơ bản (dB), "+3" / "2,5" đều đọc được
             # bộ lọc giọng kiểu CapCut, 0–100 (0 = tắt) — xem scripts/hieuung_giong.py
             "vang_truong_do": int, "vang_cuong_do": int, "thieu_nien": int,
             "sang_giong": int,   # 🔆 sáng giọng (bớt ồm; EQ cả giọng mẫu lúc dựng prompt)
             "doc_percent": int, "tiktok_percent": int, "tiktok_caption_pos": int,
             "ngang_nguon_zoom": int,   # 🎞 % phóng to video nguồn (video tải xuống)
             "tiktok_music_db": int, "sub_max_chars": int, "sub_dong": int}
_TEXT_KEYS = ["ngang_speed", "doc_speed", "tiktok_speed", "effect",
              "sub_mode", "sub_model", "sub_kieu", "sub_font", "sub_mau",
              "sub_vitri", "sub_cochu", "sub_bengang", "sub_mau_vien"]


def _save_opts_from_form(form) -> dict:
    """Ghi các tuỳ chọn có trên form vào taogiong_options.json (chung với GUI)."""
    opts = core.load_options()
    # Checkbox không tick thì trình duyệt KHÔNG gửi gì cả, nên không thể suy ra
    # "vắng mặt = tắt": làm vậy sẽ tắt luôn các tuỳ chọn chỉ có bên GUI (from_gemini,
    # bring_front…). Mỗi checkbox trên trang kèm một hidden "_bools" khai tên mình,
    # nên ở đây chỉ đụng đúng những ô trang này thật sự hiển thị.
    for k in form.getlist("_bools"):
        opts[str(k)] = str(k) in form
    for k, cast in _NUM_KEYS.items():
        if form.get(k, "") != "":
            try:
                opts[k] = cast(str(form[k]).replace(",", "."))
            except ValueError:
                pass
    if form.get("am_luong_db", "") != "":   # kẹp ngay lúc lưu: ô hiện đúng mức sẽ áp
        opts["am_luong_db"] = core.gui.hu.parse_amluong(opts.get("am_luong_db"))
    for k in _TEXT_KEYS:
        if k in form:
            opts[k] = str(form[k])
    # Ô "Nguồn clip ngang" là cụm checkbox tick nhiều (01/11/2026): hidden rỗng cùng
    # tên luôn được gửi → biết form CÓ ô này; không tick ô nào = [] = cả kho.
    if "ngang_source" in form:
        opts["ngang_source"] = core.ngang_source_list(form.getlist("ngang_source"))
    core.save_options(opts)
    return opts


def _save_voice_from_form(form) -> None:
    """Toàn bộ cài đặt của khối Giọng nói: tuỳ chọn chung (taogiong_options.json)
    + chế độ/giọng/tệp của riêng bản web (web_settings.json)."""
    _save_opts_from_form(form)
    core.save_web_settings({
        "mode": str(form.get("mode", core.WEB_DEFAULTS["mode"])),
        "voice": str(form.get("voice", "")),
        "vieneu_voice": core.giong_vieneu_hop_le(form.get("vieneu_voice")),
        "instruct": str(form.get("instruct", "")),
        "input": str(form.get("input_txt", "")),
        "output": str(form.get("output_wav", "")),
    })


# ── Copy SEO ────────────────────────────────────────────────────────────────
@app.get("/seo", response_class=HTMLResponse)
def page_seo(request: Request, tap: str = ""):
    rows = [r for r in core.episode_rows() if r["steps"]["seo"]
            and (not r["steps"].get("da_don") or (Path(r["folder"]) / "seoYoutube.docx").is_file())]
    chosen = tap or (rows[0]["episode"] if rows else "")
    blocks = None
    if chosen:
        folder = core.episode_folder(chosen)
        if folder:
            blocks = core.seo_blocks(folder, chosen)
    return _page(request, "seo.html", active="seo", rows=rows,
                 chosen=chosen, blocks=blocks)


# ── Tab 💬 Bình luận YouTube (26/11/2026) ────────────────────────────────────
# Lấy bình luận của kênh, nhờ Gemini CLI soạn câu trả lời, gửi trả lời. Toàn bộ việc
# nằm ở YOUTUBE/binh_luan.QuanLy (GUI dùng chung); ở đây chỉ chuyển nút bấm thành lệnh
# và trả state() cho static/binhluan.js vẽ.
def _bl():
    import binh_luan
    return binh_luan


def _bl_lenh(ham):
    """Chạy một lệnh của QuanLy; lỗi nghiệp vụ → 400 kèm lý do để trang hiện ra."""
    try:
        ham()
    except _bl().BinhLuanError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return _bl().quan_ly().state()


@app.get("/binhluan", response_class=HTMLResponse)
def page_binhluan(request: Request):
    bl = _bl()
    return _page(request, "binhluan.html", active="binhluan", cd=bl.doc_cai_dat(),
                 huong_dan_mac_dinh=bl.HUONG_DAN_MAC_DINH, so_luong_max=bl.SO_LUONG_MAX)


@app.get("/api/binhluan")
def api_binhluan():
    return _bl().quan_ly().state()


@app.post("/api/binhluan/tai")
async def api_binhluan_tai(request: Request):
    form = await request.form()
    bl = _bl()
    if form.get("so_luong"):
        bl.luu_cai_dat(so_luong=form.get("so_luong"))
    log("💬 Lấy bình luận YouTube của kênh — xem tab Bình luận.")
    return _bl_lenh(lambda: bl.quan_ly().tai())


@app.post("/api/binhluan/luu")
async def api_binhluan_luu(request: Request):
    """Tự lưu ô cài đặt của tab: chế độ duyệt / không duyệt, câu hướng dẫn, số lượng, lọc."""
    form = await request.form()
    bl = _bl()
    moi = {k: form.get(k) for k in ("che_do", "so_luong", "huong_dan") if k in form}
    for k in ("an_da_tra_loi", "bo_qua_emoji"):
        if k in form:
            moi[k] = str(form.get(k)) == "1"
    bl.luu_cai_dat(**moi)
    return bl.quan_ly().state()


@app.post("/api/binhluan/traloi")
async def api_binhluan_traloi(request: Request):
    """🤖 Trả lời: Gemini CLI soạn. Chế độ (cần duyệt / không cần duyệt) lấy ĐÚNG ô đang
    chọn trên trang lúc bấm — không cần duyệt thì soạn xong gửi luôn."""
    form = await request.form()
    cid, che_do = str(form.get("id") or ""), str(form.get("che_do") or "")
    if che_do == "tu_dong":
        log("💬 Trả lời bình luận KHÔNG cần duyệt — Gemini soạn xong sẽ gửi luôn.")
    return _bl_lenh(lambda: _bl().quan_ly().tra_loi(cid, che_do))


@app.post("/api/binhluan/gui")
async def api_binhluan_gui(request: Request):
    form = await request.form()
    cid, text = str(form.get("id") or ""), str(form.get("text") or "")
    return _bl_lenh(lambda: _bl().quan_ly().gui(cid, text))


@app.post("/api/binhluan/bo")
async def api_binhluan_bo(request: Request):
    form = await request.form()
    cid = str(form.get("id") or "")
    return _bl_lenh(lambda: _bl().quan_ly().bo(cid))


# ── Trang 🧹 Dọn video ít view (16/12/2026) ─────────────────────────────────
# Quét chỉ đọc; xóa chỉ nhận id đã tick trong lượt quét gần nhất. Lõi: YOUTUBE/video_it_view.
def _dv_lenh(ham):
    import video_it_view as dv
    try:
        ham(dv)
    except dv.DonVideoError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return dv.quan_ly().state()


@app.get("/donvideo", response_class=HTMLResponse)
def page_donvideo(request: Request):
    import video_it_view as dv
    return _page(request, "donvideo.html", active="donvideo", cd=dv.doc_cai_dat())


@app.get("/api/donvideo")
def api_donvideo():
    return _dv_lenh(lambda dv: None)


@app.post("/api/donvideo/quet")
async def api_donvideo_quet(request: Request):
    form = await request.form()

    def ham(dv):
        dv.luu_cai_dat(form.get("ngay"), form.get("nguong"), form.get("nguong_short"))
        dv.quan_ly().quet()
    return _dv_lenh(ham)


@app.post("/api/donvideo/xoa")
async def api_donvideo_xoa(request: Request):
    form = await request.form()
    ids = [str(x) for x in form.getlist("id")]
    log(f"🧹 Xóa {len(ids)} video ít view trên YouTube (người dùng đã tick + xác nhận).")
    return _dv_lenh(lambda dv: dv.quan_ly().xoa(ids))


@app.post("/api/donvideo/dung")
async def api_donvideo_dung():
    return _dv_lenh(lambda dv: dv.quan_ly().dung())


# ── Trang 🚦 Duyệt truyện (16/12/2026) ──────────────────────────────────────
# AI tự duyệt ở bước nhận diện; trang này cho xem vì sao, đánh giá, chỉnh phong cách.
_DUYET = None


def _duyet_ai_ban() -> str:
    """CLI mở tiến trình riêng nên chạy song song được; Extension/Firefox chỉ có một phiên."""
    import gemini_backend
    if gemini_backend.get_backend() in ("cli", "gemini_cli") or not runner.busy():
        return ""
    return "Hàng đợi đang dùng trình duyệt để hỏi AI — đợi hàng đợi xong rồi bấm lại."


def _duyet_lenh(ham=None):
    import duyet_truyen
    global _DUYET
    if _DUYET is None:
        _DUYET = duyet_truyen.QuanLy(core.ds_tap_duyet, _duyet_ai_ban)
    try:
        if ham:
            ham(_DUYET)
    except duyet_truyen.DuyetError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return _DUYET.state()


@app.get("/duyettruyen", response_class=HTMLResponse)
def page_duyettruyen(request: Request):
    return _page(request, "duyettruyen.html", active="duyet")


@app.get("/api/duyettruyen")
def api_duyettruyen():
    return _duyet_lenh()


@app.post("/api/duyettruyen/luu")
def api_duyettruyen_luu(phong_cach: str = Form(""), diem: str = Form("")):
    return _duyet_lenh(lambda q: q.luu(phong_cach, diem))


@app.post("/api/duyettruyen/chamthu")
def api_duyettruyen_chamthu(phong_cach: str = Form(""), diem: str = Form(""), so: str = Form("10")):
    return _duyet_lenh(lambda q: q.cham_thu(phong_cach, diem, so))


@app.post("/api/duyettruyen/goiy")
def api_duyettruyen_goiy(y_muon: str = Form("")):
    return _duyet_lenh(lambda q: q.goi_y(y_muon))


@app.post("/api/duyettruyen/dung")
def api_duyettruyen_dung():
    return _duyet_lenh(lambda q: q.dung())


@app.post("/api/duyettruyen/danhgia")
def api_duyettruyen_danhgia(tap: str = Form(""), y: str = Form(""), ghi_chu: str = Form("")):
    return _duyet_lenh(lambda q: q.danh_gia(tap, y, ghi_chu))


@app.post("/api/duyettruyen/chon")
def api_duyettruyen_chon(tap: str = Form(""), lam: int = Form(...)):
    """Vẫn làm / Bỏ: chỉ đánh dấu, không xếp việc, không xoá file."""
    return _duyet_lenh(lambda q: q.chon(tap, bool(lam)))


# ── Trang Đăng bài: hai khối đăng của Home trên một màn hình ────────────────
@app.get("/dangbai", response_class=HTMLResponse)
def page_post(request: Request):
    """Trang riêng gom "Đăng YouTube" + "Đăng Facebook".

    Dựng bằng ĐÚNG hai hàm ngữ cảnh mà Home dùng (_upload_ctx / _fb_ctx) và đúng
    hai template đó, nên hai trang không thể lệch nhau: bấm bên nào cũng vào cùng
    hàng đợi, cùng file cài đặt. `pipe` phải có vì khối YouTube chứa ô "tự động
    đăng sau khi dựng xong" — ô ấy nằm trong taogiong_pipeline.json chứ không phải
    cài đặt đăng."""
    return _page(request, "dangbai.html", active="post", q=runner.state(),
                 pipe=core.load_pipeline(), fb=_fb_ctx(), **_upload_ctx())


# ── Khởi động ───────────────────────────────────────────────────────────────
def _url(port: int) -> str:
    return f"http://127.0.0.1:{port}/?token={quote(TOKEN)}"


def _open_browser_when_ready(port: int) -> None:
    """Chờ server nghe được rồi mới mở trình duyệt (chạy ở luồng riêng).

    Bật server = có ngay giao diện, không phải copy địa chỉ. Ai không muốn mở
    (vd GUI tự mở lấy) thì đặt MYVOICE_WEB_NO_OPEN=1.
    """
    import socket
    import time
    import webbrowser

    deadline = time.time() + 20
    while time.time() < deadline:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                webbrowser.open(_url(port))
                return
        time.sleep(0.3)
    log("⚠️ Server chưa sẵn sàng — mở trình duyệt thủ công bằng địa chỉ ở trên.")


def _is_myvoice(port: int, timeout: float = 1.0) -> bool:
    """Cái đang nghe ở cổng có ĐÚNG là bảng web myvoice không (hỏi /api/ping).
    19/10/2026: dự án "Đăng video tự động" (DangvideoYTBTikTokZalo) cũng nghe 8765 —
    chỉ dò cổng bận thì tưởng bảng web mình đang chạy sẵn, mở nhầm bảng của nó."""
    import json
    from urllib.request import urlopen
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=timeout) as r:
            return json.load(r).get("app") == "myvoice"
    except Exception:
        return False


# Cổng mặc định bận (20/10/2026: myvideo cũng mặc định 8766) thì dò tiếp 8767,
# 8768, … tối đa chừng này cổng rồi mới chịu thua. Launcher (chay.py) và GUI
# Tkinter dùng CÙNG số + cùng cách chọn (_chon_cong) — sửa thì sửa cả ba chỗ.
SO_CONG_THU = 20
# Cổng dùng lần gần nhất (launcher/GUI cũng ghi vào đây) — lần sau thử cổng này
# TRƯỚC: bị đẩy sang 8767 một lần là về sau cứ ở 8767, địa chỉ web không đổi,
# khỏi dò lại từ đầu mỗi lần bật. Xoá file = quay về dò từ cổng mặc định.
CONG_FILE = WEB_DIR / "cong.txt"


def _cong_trong(port: int) -> bool:
    """Cổng còn trống không — BIND THỬ, không connect.

    Bind được ở đây = server ngay sau cũng bind được ("chưa ai nghe" theo connect
    chưa đủ: cổng có thể đã bị bind mà chưa listen). Và bind trả lời tức thì
    (~0,05 ms); connect tới cổng TRỐNG trên Windows lại chờ hết timeout (~0,4 s),
    quét 20 cổng kiểu đó mất ~8 s — chính là lý do trước đây bật bảng web lâu.
    """
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _cong_da_nho(uu_tien: int) -> int | None:
    """Cổng ghi trong CONG_FILE lần trước — chỉ tin khi còn nằm trong dải đang dò
    (đổi MYVOICE_WEB_PORT sang dải khác thì bỏ qua số cũ). Không có/hỏng → None."""
    try:
        p = int(CONG_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return p if uu_tien <= p < uu_tien + SO_CONG_THU else None


def _nho_cong(port: int) -> None:
    """Ghi cổng vừa chọn cho lần sau; ghi hỏng (ổ chỉ đọc…) thì thôi, không chết."""
    try:
        CONG_FILE.write_text(str(port), encoding="utf-8")
    except OSError:
        pass


def _chon_cong(uu_tien: int) -> tuple[int, bool]:
    """Chọn cổng cho bảng web → (cổng, myvoice_đã_chạy_sẵn_ở_đó).

    Thứ tự dò: cổng NHỚ từ lần trước (web/cong.txt) → cổng ưu tiên → phần còn lại
    của dải uu_tien … uu_tien+SO_CONG_THU-1.
    1) Đã có myvoice nghe sẵn ở cổng nào trong dải → trả cổng đó + True: dùng luôn,
       không bật cái thứ hai.
    2) Chưa có → cổng TRỐNG đầu tiên theo thứ tự trên. Cổng nhớ đứng đầu nên bị
       đẩy sang 8767 một lần là lần sau vào thẳng 8767, khỏi dò lại. Cổng ưu tiên
       bị chương trình KHÁC chiếm (myvideo chẳng hạn) thì tự nhảy cổng thay vì
       văng traceback "địa chỉ đang bận".
    Cổng chọn được GHI LẠI vào web/cong.txt. Cả dải đều bận → OSError.

    Dò bằng bind (tức thì) nên quét cả dải chỉ mất vài ms; chỉ cổng ĐANG bận mới
    phải hỏi /api/ping xem có phải mình không.
    """
    dai = range(uu_tien, uu_tien + SO_CONG_THU)
    nho = _cong_da_nho(uu_tien)
    thu_tu = ([nho] if nho is not None else []) + [p for p in dai if p != nho]
    trong = {p: _cong_trong(p) for p in thu_tu}
    for p in thu_tu:
        if not trong[p] and _is_myvoice(p):
            _nho_cong(p)
            return p, True
    for p in thu_tu:
        if trong[p] and _cong_trong(p):      # dò lại sát lúc chọn cho chắc
            _nho_cong(p)
            return p, False
    raise OSError(f"Không còn cổng trống trong khoảng {dai.start}–{dai[-1]} "
                  "(toàn bị chương trình khác chiếm). Đặt MYVOICE_WEB_PORT sang dải khác.")


def _bao_doi_cong(uu_tien: int, port: int) -> str:
    """Câu báo khi cổng chọn ≠ cổng ưu tiên: do nhớ từ lần trước, hay do bị chiếm."""
    if _cong_trong(uu_tien):
        return (f"ℹ️ Dùng cổng {port} nhớ từ lần trước (cổng {uu_tien} đang trống — "
                f"xoá web/cong.txt nếu muốn quay về {uu_tien}).")
    return f"⚠️ Cổng {uu_tien} đang bị chương trình khác chiếm → dùng cổng {port}."


def _should_open_browser() -> bool:
    """Có tự mở trình duyệt không. Đặt MYVOICE_WEB_NO_OPEN=1 để tắt — GUI dùng cờ
    này vì nó tự mở lấy, bật cả hai bên sẽ ra hai tab."""
    return os.environ.get("MYVOICE_WEB_NO_OPEN", "").strip() in ("", "0", "false")


def main() -> None:
    import uvicorn

    uu_tien = int(os.environ.get("MYVOICE_WEB_PORT", "8766"))

    # Bấm shortcut lần thứ hai khi server đã chạy: mở luôn trình duyệt vào bản đang
    # chạy rồi thoát, thay vì để uvicorn văng traceback "địa chỉ đang bận".
    # Cổng ưu tiên bị chương trình KHÁC chiếm → _chon_cong tự dò cổng trống kế tiếp.
    try:
        port, dang_chay = _chon_cong(uu_tien)
    except OSError as e:
        print(f"⛔ {e}")
        raise SystemExit(2)
    if dang_chay:
        print(f"Bảng điều khiển đã chạy sẵn — mở lại: {_url(port)}")
        if _should_open_browser():
            import webbrowser
            webbrowser.open(_url(port))
        return
    if port != uu_tien:
        print(_bao_doi_cong(uu_tien, port))

    print("=" * 68)
    print("  myvoice — bảng điều khiển web")
    print(f"  Địa chỉ: {_url(port)}")
    print("  Chỉ mở được trên máy này (không nghe trên mạng LAN).")
    print(f"  Token nằm ở: {TOKEN_FILE}  (xoá file này = đổi token)")
    print("  Nhật ký chạy hiện ngay trong cửa sổ này. Đóng cửa sổ = tắt server.")
    print(f"  Nhật ký còn được lưu ra tệp: {WEB_DIR / 'nhatky'}  (xem lại: trang 📜 Nhật ký)")
    print("=" * 68)

    # Chép nhật ký hàng đợi ra tệp (05/11/2026): console chỉ nằm trong RAM, mẻ chạy đêm
    # xong ô ⏻ tắt máy là mất hết lý do dừng. Bật Ở ĐÂY chứ không phải lúc import module:
    # test và script lẻ import server/jobs thì không sinh tệp.
    bat_nhat_ky_tep(WEB_DIR / "nhatky")

    if _should_open_browser():
        threading.Thread(target=_open_browser_when_ready, args=(port,),
                         daemon=True).start()

    # Ảnh xem trước kiểu phụ đề còn thiếu (kiểu mới thêm) → tự vẽ nền sau,
    # không chặn khởi động; vẽ xong tải lại trang là thấy.
    try:
        import kieusub
        threading.Thread(target=kieusub.taomau_thieu, daemon=True).start()
    except Exception:
        pass

    log("🌐 Bảng điều khiển web đã sẵn sàng.")
    # ⏻/🌙 nhớ lựa chọn lần trước (08/11/2026, user yêu cầu — trước đó mặc định TẮT mỗi lần
    # mở): bật lại ở đây, sau khi nhật ký tệp đã bật để dòng "Bật … khi xong" cũng vào tệp.
    nho = power.watcher.khoi_phuc()
    if nho:
        log(f"{power.ICON[nho]} Nhớ lần trước: “Xong hết thì {power.LABEL[nho]}” đang BẬT — "
            "không muốn thì bỏ tick trên trang web (lựa chọn mới cũng được nhớ).")
    else:
        log("⏻/🌙 “Xong hết thì tắt máy / cho máy ngủ” đang TẮT (như lần trước) — muốn thì tick "
            "trên trang web, lần mở sau vẫn nhớ.")
    # CHỈ 127.0.0.1: server chạy ffmpeg/GPU/Firefox và xoá file ngay trên máy bạn.
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
