# -*- coding: utf-8 -*-
"""cli_tab.py — phần xử lý của tab 🤖 CLI dịch (GPT CLI + Gemini CLI gộp MỘT tab),
DÙNG CHUNG cho web myvoice và web myvideo (26/11/2026).

Hai bảng web mỗi bên có template + route riêng (khung trang khác nhau) nhưng mọi thứ
"tính toán" nằm ở đây để không viết hai lần:
  • ngu_canh(nha)  — biến cho template: CLI đang xem, model đã lưu, danh sách model,
                     cách dịch mặc định đang chọn…
  • thong_tin(nha) — thẻ trạng thái (binary · đăng nhập · model sẽ dùng · cách dịch);
                     KHÔNG gọi model.
  • luu(form)      — lưu model / mức cố gắng của một CLI và/hoặc CÁCH DỊCH MẶC ĐỊNH.
  • doi_tai_khoan(nha) — nút 🔄: đăng xuất CLI + mở cửa sổ console đăng nhập lại.
Bộ nhắn thử (GptCliTester) vẫn ở myvoice/web/gptcli_test.py — myvideo nạp file đó.

nha = "gpt" (codex, ChatGPT → cách dịch "cli") | "gemini" (agy, Google → "gemini_cli").
"""
import dich_gptcli as gc
import gemini_backend

TAB = {"gpt": {"chon": "cli", "icon": "🤖"}, "gemini": {"chon": "gemini_cli", "icon": "✨"}}
# Bốn cách dịch chọn được làm MẶC ĐỊNH (khoá gemini_backend dùng chung myvoice · myvideo · GUI).
CACH_DICH = (
    ("extension", "🧩 Chrome Extension", "Gemini web trong Chrome — phải giữ Chrome đang mở"),
    ("firefox", "🦊 Firefox / Selenium", "Gemini web qua Firefox — đường dự phòng"),
    ("cli", "🤖 GPT CLI", "Codex · tài khoản ChatGPT — không cần trình duyệt"),
    ("gemini_cli", "✨ Gemini CLI", "Antigravity (agy) · tài khoản Google — không cần trình duyệt"),
)
TEN_CACH_DICH = {k: ten for k, ten, _ in CACH_DICH}


JS_FILE = gemini_backend.BASE_DIR / "web" / "static" / "cli_tab.js"   # JS của tab, hai bảng nạp chung


def chuan_nha(value) -> str:
    return "gemini" if str(value or "") == "gemini" else "gpt"


def nha_mac_dinh() -> str:
    """CLI nên mở sẵn khi vào tab: cái đang là cách dịch mặc định (không phải CLI → GPT)."""
    return gemini_backend.cli_nha(gemini_backend.saved_backend())


def ngu_canh(nha) -> dict:
    """Biến cho template tab CLI (cả hai bảng web)."""
    import dich_gemini as g
    nha = chuan_nha(nha)
    cai_dat = gc.cai_dat(nha)
    models = gc.danh_sach_model(nha)
    backend = gemini_backend.saved_backend()
    return {
        "nha": nha, "ten": gc.TEN_NHA[nha], "icon": TAB[nha]["icon"], "lenh": gc.LENH_NHA[nha],
        "backend": backend, "cach_dich": CACH_DICH,
        # ?v=mtime: sửa JS xong là URL đổi, trình duyệt không dính bản cũ.
        "cli_js_v": int(JS_FILE.stat().st_mtime) if JS_FILE.exists() else 0,
        "backend_is_cli": backend == TAB[nha]["chon"],
        "cai_dat": cai_dat, "models": models, "cfg": gc.config_mac_dinh(),
        "model_khac": bool(cai_dat["model"]) and cai_dat["model"] not in {m["slug"] for m in models},
        "muc": [(k, *gc.MUC_CO_GANG_NHAN[k]) for k in gc.MUC_CO_GANG],
        # Câu hướng dẫn NGẮN viết riêng cho CLI (gửi kèm từng đoạn) — để soi ở khối nhắn thử.
        "cli_header": gc.CLI_HEADER, "cli_huongdan": g.TRANSLATE_PREFIX_CLI.strip(),
    }


def thong_tin(nha) -> dict:
    """Thẻ trạng thái: binary · đăng nhập · model/mức sẽ dùng · cách dịch đang chọn.
    Chỉ `--version` + xem đăng nhập (~1–2 s), không gọi model."""
    nha = chuan_nha(nha)
    backend = gemini_backend.saved_backend()
    out = {"ok": True, "backend": backend, "backend_ten": TEN_CACH_DICH.get(backend, backend),
           "nha": nha, "chon": TAB[nha]["chon"], "ten": gc.TEN_NHA[nha],
           "lenh": "agy" if nha == "gemini" else "codex-cli", **gc.hieu_luc(nha)}
    try:
        out.update(gc.kiem_tra(nha))
    except gc.GptCliError as e:
        out.update(ok=False, error=str(e))
    return out


def doi_tai_khoan(nha) -> dict:
    """Nút 🔄 Đổi tài khoản (07/12/2026): đăng xuất CLI đang xem (xoá token) rồi mở đăng nhập
    lại — tài khoản của agy là RIÊNG của CLI, đổi trong app Antigravity IDE không ăn sang đây.
      • gemini → kieu "web": mở phiên dich_geminicli.PHIEN (agy -p dưới ConPTY, chỉ in link):
        web hiện link + chọn profile Chrome + ô dán mã; trả thêm state() của phiên.
      • gpt    → kieu "console": mở cửa sổ console chạy `codex login` như cũ.
    Trả {ok, nha, ten, kieu, da_dang_xuat, dang_xuat, message, …}; lỗi → {ok: False, error}."""
    nha = chuan_nha(nha)
    ten = gc.TEN_NHA[nha]
    try:
        da_xoa, dong = gc.dang_xuat(nha)
        if nha == "gemini":
            phien = gc._gemini().PHIEN
            phien.start()
            # state() trộn TRƯỚC: khoá ok / error / message của câu trả lời phải thắng khoá cùng tên của phiên.
            return {**phien.state(), "ok": True, "nha": nha, "ten": ten, "kieu": "web", "da_dang_xuat": da_xoa,
                    "dang_xuat": dong, "message": f"{dong} — đang lấy link đăng nhập…"}
        lenh = gc.mo_dang_nhap(nha)
    except (gc.GptCliError, RuntimeError, OSError) as e:
        return {"ok": False, "nha": nha, "ten": ten, "error": str(e)}
    return {"ok": True, "nha": nha, "ten": ten, "kieu": "console", "da_dang_xuat": da_xoa,
            "dang_xuat": dong, "lenh": lenh,
            "message": f"{dong} — đã mở cửa sổ `{lenh}`: chọn tài khoản mới trong trình duyệt, "
                       "xong quay lại đây."}


def dang_nhap_trang_thai() -> dict:
    """GET của khối đăng nhập Gemini: state() phiên + danh sách profile Chrome (web vẽ ô chọn)."""
    import chrome_profile
    phien = gc._gemini().PHIEN
    return {"ok": True, "nha": "gemini", **phien.state(),
            "profiles": chrome_profile.danh_sach(), "chrome": bool(chrome_profile.chrome_exe())}


def dang_nhap_viec(form) -> dict:
    """POST khối đăng nhập Gemini (form.viec):
      ma      — dán mã (form.ma: mã hoặc cả link có code=) vào agy đang chờ;
      mo      — mở link hiện tại bằng Chrome profile form.profile (thư mục như "Profile 83");
      lam_moi — bỏ link cũ lấy link mới;   huy — dừng phiên.
    Trả state() kèm message; lỗi → {ok: False, error, …state}."""
    import chrome_profile
    phien = gc._gemini().PHIEN
    viec = str(form.get("viec") or "")
    try:
        if viec == "ma":
            phien.dan_ma(form.get("ma"))
            msg = "đã gửi mã — chờ agy đổi token (vài giây)…"
        elif viec == "mo":
            st = phien.state()
            if not st["url"]:
                raise RuntimeError("Link chưa có hoặc đã hết hạn — đợi link mới rồi bấm lại.")
            lenh = chrome_profile.mo(st["url"], str(form.get("profile") or "") or None)
            phien.log(f"mở link bằng Chrome: {lenh[:160]}")
            msg = "đã mở Chrome — chọn tài khoản, lấy mã rồi dán vào ô dưới"
        elif viec == "lam_moi":
            phien.lam_moi()
            msg = "đang lấy link mới…"
        elif viec == "huy":
            phien.huy()
            msg = "đã huỷ"
        else:
            raise RuntimeError(f"Việc không hợp lệ: {viec!r}")
    except (RuntimeError, OSError) as e:
        return {**phien.state(), "ok": False, "error": str(e)}
    return {**phien.state(), "ok": True, "message": msg}


def luu(form):
    """Lưu từ form của tab → (nha, câu tóm tắt). Các ô (có ô nào lưu ô đó):
      • nha                — tab đang xem (ô ẩn), cho biết model/effort là của CLI nào;
      • model / model_khac / effort — dich_gptcli.luu_cai_dat (khoá gptcli_* / geminicli_model);
      • mac_dinh           — CÁCH DỊCH MẶC ĐỊNH: extension | firefox | cli | gemini_cli;
      • co_dung_cli + dung_cli — ô tick kiểu cũ "dùng CLI này làm cách dịch" (giữ cho
        tương thích): tick = chọn CLI của tab; bỏ tick khi đang là nó = về Chrome Extension."""
    nha = chuan_nha(form.get("nha"))
    tab, ten = TAB[nha], gc.TEN_NHA[nha]
    notes = []
    if "effort" in form or "model" in form:
        model = str(form.get("model") or "").strip()
        if model == "__khac__":
            model = str(form.get("model_khac") or "").strip()
        saved = gc.luu_cai_dat(model=model, effort=str(form.get("effort") or ""), nha=nha)
        if nha == "gemini":                   # Gemini gộp mức vào tên model
            notes.append(f"{ten}: {saved['model'] or 'model agy tự chọn'}")
        else:
            notes.append(f"{saved['model'] or 'model theo config.toml'} · mức "
                         f"{saved['effort'] or 'mặc định'}")
    if form.get("mac_dinh") in gemini_backend.BACKENDS:
        chon = gemini_backend.set_backend(form.get("mac_dinh"))
        notes.append(f"dịch mặc định: {TEN_CACH_DICH[chon]}")
    if "co_dung_cli" in form:
        if "dung_cli" in form:
            gemini_backend.set_backend(tab["chon"])
            notes.append(f"cách dịch: {ten}")
        elif gemini_backend.saved_backend() == tab["chon"]:
            gemini_backend.set_backend(gemini_backend.DEFAULT_BACKEND)
            notes.append("cách dịch: Chrome Extension")
    return nha, (" · ".join(notes) if notes else "không có gì đổi")
