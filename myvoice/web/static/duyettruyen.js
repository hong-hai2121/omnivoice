// duyettruyen.js — trang 🚦 Duyệt truyện (web/templates/duyettruyen.html, 16/12/2026).
// Việc thật ở server (scripts/duyet_truyen.QuanLy). File này vẽ danh sách, giữ chữ đang gõ.
(() => {
  const ds = document.getElementById('dt-ds');
  if (!ds) return;
  const $ = id => document.getElementById(id);
  let st = null, timer = null, loc = 'tatca', dangHien = null;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function nut(chu, cls, title, ham) {
    const b = el('button', cls, chu);
    b.type = 'button';
    if (title) b.title = title;
    b.addEventListener('click', ham);
    return b;
  }
  function baoLoi(msg) {
    $('dt-loi').hidden = !msg;
    $('dt-loi').textContent = msg ? '❌ ' + msg : '';
  }
  async function goi(duong, data) {
    const fd = new FormData();
    Object.entries(data || {}).forEach(([k, v]) => fd.append(k, v));
    try {
      const r = await fetch(duong, data ? { method: 'POST', body: fd, credentials: 'same-origin' }
                                        : { credentials: 'same-origin' });
      const s = await r.json();
      if (!r.ok) { baoLoi(s.error || ('HTTP ' + r.status)); return false; }
      ve(s);
      return true;
    } catch (e) { baoLoi('Không gọi được server: ' + e); hen(); return false; }
  }
  function hen() {
    clearTimeout(timer);
    if (st && st.dang) timer = setTimeout(() => goi('/api/duyettruyen'), 1500);
  }

  // ── Danh sách ──
  const duocLam = h => (h.co_duyet ? h.lam : null);
  const LOC = [['tatca', 'Tất cả', () => true], ['duyet', '✅ Duyệt', h => duocLam(h) === true],
    ['bo', '🚫 Bỏ', h => duocLam(h) === false], ['thu', '🧪 Chấm thử', h => h.thu],
    ['doi', '🔀 Đổi kết quả', h => h.thu && h.thu.doi], ['chuaxem', 'Chưa đánh giá', h => !h.y]];

  function veLoc() {
    $('dt-loc').replaceChildren(...LOC.filter(([k, , f]) => k === loc || k === 'tatca' || st.ds.some(f)).map(([k, ten, f]) => {
      const b = nut(`${ten} ${st.ds.filter(f).length}`, 'ghost' + (k === loc ? ' on' : ''), '', () => { loc = k; veLoc(); veDs(); });
      b.setAttribute('aria-pressed', String(k === loc));
      return b;
    }));
  }
  function nhanKq(h) {
    if (!h.co_duyet) return el('span', 'dt-kq thu', h.thu.duyet ? '🧪 Hợp' : '🧪 Không hợp');
    if (h.tay) return el('span', 'dt-kq ' + (h.lam ? 'duyet' : 'bo'), h.lam ? '✋ Bạn cho làm' : '✋ Bạn bỏ');
    return el('span', 'dt-kq ' + (h.lam ? 'duyet' : 'bo'), h.lam ? '✅ Duyệt' : '🚫 Bỏ');
  }
  function the(h) {
    const a = el('article', 'dt-the');
    const dau = el('div', 'dt-dau');
    dau.append(nhanKq(h));
    if (h.diem != null) dau.append(el('b', 'dt-diem', h.diem + '/10'));
    dau.append(el('span', 'muted small', [`Tập ${h.tap}`, h.nhom || 'ngoài nhóm truyện'].join(' · ')));
    if (h.nguon) {
      const l = el('a', 'small', 'Xem video gốc');
      l.href = h.nguon; l.target = '_blank'; l.rel = 'noopener'; l.title = h.ten;
      dau.append(l);
    }
    a.append(dau, el('p', 'dt-tt', h.tom_tat || h.ten));
    const vs = el('p', 'dt-vs');
    const thieuDiem = h.co_duyet && h.ai_duyet === false && h.diem != null && h.diem < h.diem_can;
    vs.append(el('b', '', 'Vì sao: '), (h.ly_do || h.vi_sao_bo || '—') + (thieuDiem ? ` (cần ${h.diem_can}/10)` : ''));
    a.append(vs);
    if (h.thu && h.co_duyet) {
      a.append(el('p', 'dt-thu' + (h.thu.doi ? ' doi' : ''),
        `🧪 Chấm thử: ${h.thu.diem}/10 → ${h.thu.duyet ? 'duyệt' : 'bỏ'}${h.thu.doi ? ' (đổi)' : ''}. ${h.thu.ly_do}`));
    }
    if (h.chi_tiet.length) {
      const d = el('details', 'hintmore'), dl = el('dl', 'dt-ct');
      d.append(el('summary', '', 'Chi tiết'));
      h.chi_tiet.forEach(([k, v]) => dl.append(el('dt', '', k), el('dd', '', v)));
      if (h.co_tom_tat_dau === false) dl.append(el('dt', '', 'Lưu ý'), el('dd', '', 'đầu video không có phần tóm tắt, điểm kém chắc hơn'));
      d.append(dl);
      a.append(d);
    }
    a.append(hangNut(h));
    return a;
  }
  function hangNut(h) {
    const o = el('div', 'dt-nut');
    const ghi = el('input');
    ghi.type = 'text'; ghi.maxLength = 300; ghi.value = h.ghi_chu || '';
    ghi.placeholder = 'Ghi chú cho AI'; ghi.setAttribute('aria-label', 'Ghi chú tập ' + h.tap);
    const gui = y => goi('/api/duyettruyen/danhgia', { tap: h.tap, y, ghi_chu: ghi.value });
    ghi.addEventListener('change', () => gui(h.y));
    [['dung', '👍 Đúng ý'], ['sai', '👎 Sai ý']].forEach(([y, chu]) => {
      const b = nut(chu, h.y === y ? 'on' : 'ghost', 'Bấm lại để bỏ đánh giá', () => gui(h.y === y ? '' : y));
      b.setAttribute('aria-pressed', String(h.y === y));
      o.append(b);
    });
    o.append(ghi);
    if (h.co_duyet && !h.lam) {
      o.append(nut('▶ Vẫn làm', '', 'Lần ⏩ Chạy tiếp sau sẽ làm tập này, không hỏi AI nữa', () => goi('/api/duyettruyen/chon', { tap: h.tap, lam: 1 })));
    } else if (h.co_duyet) {
      o.append(nut('🚫 Bỏ', 'ghost', '⏩ Chạy tiếp sẽ bỏ qua tập này. Không xóa file nào', () => goi('/api/duyettruyen/chon', { tap: h.tap, lam: 0 })));
    }
    return o;
  }
  function veDs() {
    // Đang gõ ghi chú thì đừng vẽ lại, kẻo mất chữ (đang chấm thử trang tự tải mỗi 1,5 giây).
    const g = document.activeElement;
    if (g && ds.contains(g) && g.tagName === 'INPUT') return;
    const f = LOC.find(x => x[0] === loc)[2], con = st.ds.filter(f);
    const mo = new Set([...ds.querySelectorAll('details[open]')].map(d => d.closest('article').dataset.tap));
    ds.replaceChildren(...con.map(h => {
      const a = the(h);
      a.dataset.tap = h.tap;
      if (mo.has(h.tap)) a.querySelector('details')?.setAttribute('open', '');
      return a;
    }));
    $('dt-trong').hidden = con.length > 0;
    $('dt-trong').textContent = st.ds.length ? 'Không có truyện nào ở mục này.'
      : 'Chưa có truyện nào được chấm. Truyện mới sẽ hiện ở đây sau khi nghe xong đoạn đầu; bấm 🧪 Chấm thử để chấm các tập đã có.';
  }

  // ── Phong cách ──
  function dien(pc, diem) { $('dt-phongcach').value = pc; $('dt-diem').value = diem; }
  function veCaiDat() {
    const c = st.cai_dat, khoa = c.ban + '|' + c.luc;
    if (khoa !== dangHien) { dien(c.phong_cach, c.diem_toi_thieu); dangHien = khoa; }
    $('dt-ban').textContent = `Bản ${c.ban}` + (c.luc ? ` · lưu lúc ${c.luc}` : ' · mặc định');
    $('dt-bancu').hidden = !c.lich_su.length;
    $('dt-bancu-ds').replaceChildren(...c.lich_su.map(b => {
      const o = el('div', 'dt-cu');
      o.append(el('b', '', `Bản ${b.ban} · tối thiểu ${b.diem_toi_thieu}/10` + (b.luc ? ` · ${b.luc}` : '')),
        el('pre', '', b.phong_cach),
        nut('⬆ Đưa vào ô phong cách', 'ghost', 'Bấm 💾 Lưu để dùng lại bản này', () => dien(b.phong_cach, b.diem_toi_thieu)));
      return o;
    }));
  }
  function ve(s) {
    st = s;
    baoLoi(s.loi);
    veCaiDat();
    const g = s.goi_y;
    $('dt-goiy-khung').hidden = !g;
    if (g) {
      $('dt-goiy-vi').textContent = g.giai_thich;
      $('dt-goiy-chu').textContent = `${g.phong_cach}\n\nĐiểm tối thiểu: ${g.diem_toi_thieu}`;
    }
    const ban = Boolean(s.dang);
    $('dt-cham').disabled = $('dt-goiy').disabled = ban;
    $('dt-dung').hidden = s.dang !== 'cham';
    $('dt-status').textContent = s.dang === 'cham' ? `⌛ đang chấm ${s.xong}/${s.tong}…`
      : s.dang === 'goi_y' ? '⌛ AI đang viết gợi ý…'
      : s.thu ? `Chấm thử gần nhất: ${s.thu.luc}, mức ${s.thu.diem_toi_thieu}/10` : '';
    $('dt-log').textContent = s.lines.length ? s.lines.join('\n') : 'Chưa chạy.';
    veLoc();
    veDs();
    hen();
  }

  const oNhap = () => ({ phong_cach: $('dt-phongcach').value, diem: $('dt-diem').value });
  $('dt-luu').addEventListener('click', async () => {
    if (await goi('/api/duyettruyen/luu', oNhap())) $('dt-status').textContent = '✅ Đã lưu, áp dụng cho truyện mới.';
  });
  $('dt-cham').addEventListener('click', () => goi('/api/duyettruyen/chamthu', { ...oNhap(), so: $('dt-so').value }));
  $('dt-dung').addEventListener('click', () => goi('/api/duyettruyen/dung', {}));
  $('dt-goiy').addEventListener('click', () => goi('/api/duyettruyen/goiy', { y_muon: $('dt-ymuon').value }));
  $('dt-dung-goiy').addEventListener('click', () => dien(st.goi_y.phong_cach, st.goi_y.diem_toi_thieu));
  goi('/api/duyettruyen');
})();
