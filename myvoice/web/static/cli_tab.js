// cli_tab.js — JS của tab 🤖 CLI dịch, DÙNG CHUNG cho web myvoice và web myvideo
// (template myvoice/web/templates/gpt_cli.html nạp file này; myvideo phát nó ở /cli-tab.js).
// Chỉ cần trang phát sự kiện `mv:daluu` sau khi một form tự lưu xong.
// ── Tab 🤖 GPT CLI và ✨ Gemini CLI (web/gptcli_test.py, 29/10/2026) ─────────
//    Hai tab chung template + khối này; #cli-test mang data-nha ("gpt" | "gemini") và
//    mọi lời gọi API kèm ?nha=… để server trả đúng CLI của tab đang mở (26/11/2026).
//    ① thẻ trạng thái: /api/gptcli-info (tìm codex + đăng nhập + model/mức sẽ dùng +
//       cách dịch đang chọn, KHÔNG gọi model) — đọc lúc mở trang và sau mỗi lần ô cài
//       đặt ② tự lưu (sự kiện mv:daluu do khối tự lưu bên dưới phát).
//    ③ nhắn thử: POST /api/gptcli-test/chay rồi hỏi /api/gptcli-test mỗi giây; tin gửi
//       và trả lời hiện kiểu hội thoại (bong bóng), nhật ký + đề bài gấp trong <details>.
(() => {
  const panel = document.getElementById('cli-test');
  if (!panel) return;
  const $ = id => document.getElementById(id);
  const chat = $('cli-chat'), logBox = $('cli-log'), promptBox = $('cli-prompt');
  const status = $('cli-status'), elapsed = $('cli-elapsed');
  const MUC = { low: 'thấp', medium: 'vừa', high: 'cao', xhigh: 'rất cao', max: 'tối đa' };
  const BACKEND = { cli: '🤖 GPT CLI', gemini_cli: '✨ Gemini CLI', firefox: '🦊 Firefox / Selenium',
                    extension: '🧩 Chrome Extension' };
  const NHA = panel.dataset.nha || 'gpt', TEN = panel.dataset.ten || 'GPT CLI';
  const GEMINI = NHA === 'gemini';
  const Q = '?nha=' + NHA;
  const tuChon = GEMINI ? 'agy tự chọn' : 'codex tự chọn';
  let timer = null, cho = null, daThay = 0, moiGui = false;

  function the(id, lop, chinh, phu) {
    const el = $(id);
    el.className = 'cli-stat' + (lop ? ' ' + lop : '');
    el.querySelector('b').textContent = chinh;
    el.querySelector('i').textContent = phu || '';
  }
  const tenMuc = e => e ? (MUC[e] || e) : 'mặc định';

  async function docInfo() {
    let s = null;
    try {
      const r = await fetch('/api/gptcli-info' + Q, { credentials: 'same-origin' });
      s = await r.json();
      if (s.ok) {
        the('st-codex', 'ok', '✅ ' + s.lenh + ' ' + s.version, s.path);
        the('st-login', s.logged_in ? 'ok' : 'warn',
            s.logged_in ? '✅ Đã đăng nhập' : '⚠️ Chưa đăng nhập', s.login);
      } else {
        the('st-codex', 'loi', '❌ Không thấy ' + (GEMINI ? 'agy' : 'codex'), s.error);
        the('st-login', 'warn', '—', GEMINI ? 'cài agy rồi chạy `agy` để đăng nhập Google'
                                            : 'cài codex rồi chạy `codex login`');
      }
      if (GEMINI) the('st-model', '', s.model || tuChon, 'lấy từ: ' + s.model_nguon);
      else the('st-model', '', (s.model || tuChon) + ' · ' + tenMuc(s.effort),
               'model: ' + s.model_nguon + ' · mức: ' + s.effort_nguon);
      const dung = s.backend === s.chon;
      the('st-backend', dung ? 'ok' : 'warn', BACKEND[s.backend] || s.backend,
          dung ? 'dịch / SEO / SRT xếp mới đi qua ' + TEN
               : 'muốn dùng ' + TEN + ' thì chọn ở ô "Dịch mặc định" đầu trang');
    } catch (e) {
      the('st-codex', 'loi', 'Không lấy được trạng thái', String(e));
    }
    return s;
  }

  // 🔄 Đổi tài khoản (07/12/2026). GPT: server đăng xuất rồi mở cửa sổ console `codex login`;
  // ở đây đọc lại thẻ "Đăng nhập" mỗi 2 s tới khi thấy đăng nhập lại (tối đa 5 phút).
  // Gemini: phiên đăng nhập NGAY TRÊN WEB (#cli-dangnhap) — server chạy agy chỉ in link; web
  // hiện link + ô chọn profile Chrome + ô dán mã, hỏi GET /api/gptcli-login mỗi giây.
  let doiTimer = null;
  const dn = $('cli-dangnhap');
  const PROFILE_KEY = 'cli_chrome_profile';
  let dnTimer = null, dnLanThay = 0, dnProfilesVe = false;

  function dnPost(viec, them) {
    const fd = new FormData();
    fd.set('nha', NHA);
    fd.set('viec', viec);
    Object.entries(them || {}).forEach(([k, v]) => fd.set(k, v));
    return fetch('/api/gptcli-login', { method: 'POST', body: fd, credentials: 'same-origin' })
      .then(r => r.json());
  }
  function dnVeProfiles(list) {
    const sel = $('dn-profile');
    if (dnProfilesVe || !list || !list.length) return;
    dnProfilesVe = true;
    const nho = localStorage.getItem(PROFILE_KEY) || '';
    sel.innerHTML = '';
    list.forEach(p => {
      const o = document.createElement('option');
      o.value = p.dir;
      o.textContent = p.ten + (p.email ? ' — ' + p.email : '') + (p.gan_nhat ? ' (dùng gần nhất)' : '');
      if (p.dir === nho) o.selected = true;
      sel.appendChild(o);
    });
    sel.addEventListener('change', () => localStorage.setItem(PROFILE_KEY, sel.value));
  }
  function dnVe(s) {
    dnVeProfiles(s.profiles);
    const url = s.url || '';
    $('dn-url').textContent = url || (s.done ? '' : '⌛ đang lấy link…');
    $('dn-mo').disabled = $('dn-copy').disabled = !url || !s.running;
    $('dn-gui').disabled = $('dn-ma').disabled = !url || !s.running;
    $('dn-lammoi').disabled = $('dn-huy').disabled = !s.running;
    $('dn-link-info').textContent = url ? ('lượt ' + s.lan + ' · link còn ' + s.con_giay + ' s')
                                        : (s.running ? 'lượt ' + s.lan : '');
    $('dn-log').textContent = (s.lines || []).join('\n');
    const tt = $('dn-trangthai');
    if (s.done) {
      tt.textContent = s.thanh_cong ? ('✅ Đã đăng nhập xong' + (s.email ? ' — ' + s.email : '') + '.')
                                    : ('❌ ' + (s.error || 'Chưa đăng nhập.'));
    } else if (s.dang_doi_ma) {
      tt.textContent = '⌛ Đã gửi mã, chờ agy đổi token…';
    } else if (s.error) {
      tt.textContent = '⚠️ ' + s.error + (url ? ' Link mới đã sẵn — bấm 🌐 Mở.' : '');
    } else if (url) {
      tt.textContent = 'Mở link bằng profile Chrome muốn dùng, đăng nhập, copy mã Google đưa rồi dán vào ô Bước 2 — trong ' + s.con_giay + ' s.';
    } else {
      tt.textContent = '⌛ đang lấy link đăng nhập…';
    }
    if (url && s.lan !== dnLanThay) {              // link mới (lượt mới) → xoá mã cũ trong ô
      dnLanThay = s.lan;
      $('dn-ma').value = '';
    }
  }
  async function dnDoc() {
    clearTimeout(dnTimer);
    let s;
    try {
      s = await (await fetch('/api/gptcli-login', { credentials: 'same-origin' })).json();
    } catch (e) {
      $('dn-trangthai').textContent = '❌ Không đọc được phiên: ' + e;
      dnTimer = setTimeout(dnDoc, 2000);
      return;
    }
    dnVe(s);
    if (s.running) { dnTimer = setTimeout(dnDoc, 1000); return; }
    if (s.done) {
      $('cli-doi-acc').disabled = false;
      status.textContent = s.thanh_cong ? '✅ Đã đăng nhập lại' + (s.email ? ' — ' + s.email : '') : '❌ ' + (s.error || 'chưa đăng nhập');
      docInfo();
    }
  }
  function dnBatDau(s) {
    dn.hidden = false;
    dnLanThay = 0;
    dnVe(s);
    dnDoc();
  }
  if (dn) {
    $('dn-mo').addEventListener('click', async () => {
      const s = await dnPost('mo', { profile: $('dn-profile').value });
      $('dn-trangthai').textContent = s.ok ? '🌐 ' + s.message : '❌ ' + s.error;
    });
    $('dn-copy').addEventListener('click', async () => {
      const url = $('dn-url').textContent;
      try { await navigator.clipboard.writeText(url); $('dn-link-info').textContent = '📋 đã copy link'; }
      catch (e) { $('dn-trangthai').textContent = 'Không copy được tự động — bôi đen link ở trên rồi Ctrl+C.'; }
    });
    const gui = async () => {
      const ma = $('dn-ma').value.trim();
      if (!ma) { $('dn-trangthai').textContent = '⚠️ Dán mã Google đưa vào ô trước.'; return; }
      $('dn-gui').disabled = true;
      const s = await dnPost('ma', { ma });
      $('dn-trangthai').textContent = s.ok ? '⌛ ' + s.message : '❌ ' + s.error;
      if (s.ok) $('dn-ma').value = '';
      dnDoc();
    };
    $('dn-gui').addEventListener('click', gui);
    $('dn-ma').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); gui(); } });
    $('dn-lammoi').addEventListener('click', async () => { const s = await dnPost('lam_moi'); dnVe(s); dnDoc(); });
    $('dn-huy').addEventListener('click', async () => { const s = await dnPost('huy'); dnVe(s); dnDoc(); });
    // Mở trang mà phiên còn chạy (vd F5 giữa chừng) → hiện lại khối.
    fetch('/api/gptcli-login', { credentials: 'same-origin' }).then(r => r.json())
      .then(s => { if (s.running) { $('cli-doi-acc').disabled = true; dnBatDau(s); } }).catch(() => {});
  }
  function theoDoiDangNhap(het) {
    clearTimeout(doiTimer);
    doiTimer = setTimeout(async () => {
      const s = await docInfo();
      if (s && s.ok && s.logged_in) {
        status.textContent = '✅ Đã đăng nhập lại — ' + (s.login || '');
        $('cli-doi-acc').disabled = false;
        return;
      }
      if (Date.now() > het) {
        status.textContent = '⚠️ Chưa thấy đăng nhập lại — đăng nhập xong thì bấm 🔌 Kiểm tra kết nối.';
        $('cli-doi-acc').disabled = false;
        return;
      }
      theoDoiDangNhap(het);
    }, 2000);
  }
  async function doiTaiKhoan() {
    const tk = GEMINI ? 'Google' : 'ChatGPT';
    if (!confirm('Đăng xuất tài khoản ' + tk + ' của ' + TEN + ' ngay bây giờ và '
                 + (GEMINI ? 'lấy link đăng nhập lại (hiện ngay dưới nút, không tự mở trình duyệt)?'
                           : 'mở cửa sổ đăng nhập lại?') + '\n'
                 + 'Việc dịch đang chạy bằng ' + TEN + ' sẽ lỗi cho tới khi đăng nhập xong.')) return;
    const nut = $('cli-doi-acc');
    nut.disabled = true;
    status.textContent = GEMINI ? '⌛ đang đăng xuất và lấy link đăng nhập…' : '⌛ đang đăng xuất và mở cửa sổ đăng nhập…';
    try {
      const fd = new FormData();
      fd.set('nha', NHA);
      const r = await fetch('/api/gptcli-login', { method: 'POST', body: fd, credentials: 'same-origin' });
      const s = await r.json();
      if (!r.ok || !s.ok) {
        status.textContent = '❌ ' + (s.error || ('HTTP ' + r.status));
        nut.disabled = false;
        return;
      }
      await docInfo();                              // thẻ "Đăng nhập" đổi sang ⚠️ ngay
      if (s.kieu === 'web' && dn) {                 // Gemini: phiên trên web
        status.textContent = '🔄 ' + s.message;
        dnBatDau(s);
        return;
      }
      status.textContent = '🔄 ' + s.message + ' Đang chờ đăng nhập…';
      theoDoiDangNhap(Date.now() + 5 * 60 * 1000);
    } catch (e) {
      status.textContent = '❌ ' + e;
      nut.disabled = false;
    }
  }

  function bong(lop, text, meta) {
    const d = document.createElement('div');
    d.className = 'cli-msg ' + lop;
    if (meta) { const m = document.createElement('small'); m.textContent = meta; d.appendChild(m); }
    d.appendChild(document.createTextNode(text));
    const trong = chat.querySelector('.empty');
    if (trong) trong.remove();
    chat.appendChild(d);
    d.scrollIntoView({ block: 'nearest' });
    return d;
  }
  function metaBan(s) {
    return 'Bạn' + (s.mode === 'check' ? ' · 🔌 lệnh thử ngắn' : s.full ? ' · như lúc dịch thật' : '');
  }
  function metaTraLoi(s) {
    const i = s.info || {};
    return TEN + ' · ' + (i.model || 'model ' + tuChon) + (GEMINI ? '' : ' · mức ' + tenMuc(i.effort))
      + (s.elapsed ? ' · trả lời sau ' + Math.round(s.elapsed) + ' s' : '');
  }
  function hienKetQua(s) {
    if (cho) { cho.remove(); cho = null; }
    if (s.error) bong('loi', '❌ ' + s.error, TEN + ' · lỗi');
    else if (s.result) bong('ai', s.result, metaTraLoi(s));
  }

  async function refresh() {
    clearTimeout(timer);
    try {
      const r = await fetch('/api/gptcli-test' + Q, { credentials: 'same-origin' });
      const s = await r.json();
      logBox.textContent = s.lines.length ? s.lines.join('\n') : 'Chưa chạy.';
      promptBox.textContent = s.prompt || '';
      status.textContent = s.running ? '⌛ đang chạy…' : s.error ? '❌ lỗi — xem khối ③'
        : s.finished ? '✅ xong' : '';
      elapsed.textContent = (!s.running && s.finished && s.elapsed)
        ? 'CLI trả lời sau ' + Math.round(s.elapsed) + ' s' : '';
      $('cli-check').disabled = $('cli-send').disabled = Boolean(s.running);
      logBox.scrollTop = logBox.scrollHeight;
      if (moiGui && s.text) {                       // lượt vừa bấm: bong bóng "Bạn" + chờ
        moiGui = false;
        bong('me', s.text, metaBan(s));
        cho = bong('cho', '⌛ ' + TEN + ' đang trả lời…');
      }
      if (s.running) { timer = setTimeout(refresh, 1000); return; }
      if (s.finished && s.finished !== daThay) {    // lượt vừa xong (hoặc lượt cũ khi mới mở trang)
        daThay = s.finished;
        if (!chat.querySelector('.cli-msg.me') && s.text) bong('me', s.text, metaBan(s) + ' · lượt trước');
        hienKetQua(s);
        docInfo();                                  // 🔌 có thể vừa đổi trạng thái đăng nhập / codex
      }
    } catch (e) {
      status.textContent = 'Không lấy được trạng thái: ' + e;
    }
  }
  async function start(mode) {
    const fd = new FormData();
    fd.set('mode', mode);
    fd.set('nha', NHA);
    fd.set('text', $('cli-text').value);
    if ($('cli-full').checked) fd.set('full_prefix', '1');
    status.textContent = '⌛ đang gửi yêu cầu…';
    const resp = await fetch('/api/gptcli-test/chay', { method: 'POST', body: fd, credentials: 'same-origin' });
    const s = await resp.json().catch(() => ({}));
    if (!resp.ok) { status.textContent = '❌ ' + (s.error || ('HTTP ' + resp.status)); return; }
    moiGui = true;
    refresh();
  }

  // Ô chọn model: "Nhập tay…" mới hiện ô gõ tên.
  const sel = $('cli-model'), khac = $('cli-model-khac-field');
  if (sel && khac) sel.addEventListener('change', () => { khac.hidden = sel.value !== '__khac__'; });
  // Ô ② vừa tự lưu xong → đọc lại thẻ "Model · mức" / "Cách dịch" ở ①.
  document.addEventListener('mv:daluu', (e) => {
    const f = e.detail && e.detail.form;
    if (f && f.closest('#cli-caidat, #cli-macdinh')) docInfo();
  });
  $('cli-check').addEventListener('click', () => start('check'));
  $('cli-send').addEventListener('click', () => start('send'));
  $('cli-doi-acc').addEventListener('click', doiTaiKhoan);
  docInfo();
  refresh();
})();
