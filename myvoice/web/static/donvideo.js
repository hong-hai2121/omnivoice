// donvideo.js — trang 🧹 Dọn video ít view (web/templates/donvideo.html, 16/12/2026).
// Việc thật ở server (YOUTUBE/video_it_view.QuanLy). File này vẽ bảng, giữ ô tick, hỏi lại
// trước khi xóa. Mặc định KHÔNG tick dòng nào; Hai nhóm: video dài (kéo theo
// Short của nó) và Short xóa riêng (giữ video dài).
(() => {
  const rows = document.getElementById('dv-rows');
  if (!rows) return;
  const $ = id => document.getElementById(id);
  const DIEM_XOA = 50, HAN_MUC = 10000;
  const chon = new Set();
  let st = { ds: [] }, timer = null, luotQuet = null;
  const so = n => Number(n || 0).toLocaleString('vi-VN');

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function baoLoi(msg) {
    $('dv-loi').hidden = !msg;
    $('dv-loi').textContent = msg ? '❌ ' + msg : '';
  }
  async function goi(duong, data) {
    const fd = new FormData();
    Object.entries(data || {}).forEach(([k, v]) => [].concat(v).forEach(x => fd.append(k, x)));
    try {
      const r = await fetch(duong, data ? { method: 'POST', body: fd, credentials: 'same-origin' }
                                        : { credentials: 'same-origin' });
      const s = await r.json();
      if (!r.ok) { baoLoi(s.error || ('HTTP ' + r.status)); return; }
      ve(s);
    } catch (e) { baoLoi('Không gọi được server: ' + e); hen(); }
  }
  function hen() {
    clearTimeout(timer);
    if (st.dang) timer = setTimeout(() => goi('/api/donvideo'), 1000);
  }

  const conLai = () => st.ds.filter(v => v.tt !== 'xong');
  const daChon = () => conLai().filter(v => chon.has(v.id));
  const demXoa = ds => ({ dai: ds.filter(v => v.loai === 'dai').length,
    short: [...ds.flatMap(v => v.short), ...ds.filter(v => v.loai === 'short')] });

  function lienKet(v) {
    const a = el('a', '', v.tieu_de);
    a.href = 'https://youtu.be/' + encodeURIComponent(v.id);
    a.target = '_blank'; a.rel = 'noopener';
    return a;
  }
  function oTick(id, nhan) {
    const i = el('input');
    i.type = 'checkbox';
    i.setAttribute('aria-label', nhan);
    i.checked = chon.has(id);
    i.disabled = Boolean(st.dang);
    i.addEventListener('change', () => {
      if (i.checked) chon.add(id); else chon.delete(id);
      tongKet();
    });
    return i;
  }
  // Dòng đầu mỗi nhóm: chọn / bỏ chọn cả nhóm.
  function dauNhom(loai, ten) {
    const ds = conLai().filter(v => v.loai === loai);
    if (!st.ds.some(v => v.loai === loai)) return [];
    const tr = el('tr', 'dv-nhom'), td = el('td'), th = el('td', 'dv-ten', `${ten} (${ds.length})`);
    const i = el('input');
    i.type = 'checkbox';
    i.dataset.nhom = loai;
    i.setAttribute('aria-label', 'Chọn tất cả: ' + ten);
    i.addEventListener('change', () => {
      ds.forEach(v => (i.checked ? chon.add(v.id) : chon.delete(v.id)));
      ve(st);
    });
    th.colSpan = 6;
    td.append(i);
    tr.append(td, th);
    return [tr, ...st.ds.filter(v => v.loai === loai).map(hang)];
  }
  function hang(v) {
    const tr = el('tr', v.tt === 'xong' ? 'done' : '');
    const o = (cls, ...con) => { const td = el('td', cls); td.append(...con); tr.append(td); };
    o('', v.tt === 'xong' ? '' : oTick(v.id, 'Chọn xóa: ' + v.tieu_de));
    o('', so(v.view));
    o('', v.ngay);
    o('', String(v.phut));
    o('dv-ten', lienKet(v));
    const sh = v.short.map(s => {
      const d = el('div', 'dv-short');
      d.append(el('b', '', so(s.view) + ' view'), lienKet(s));
      return d;
    });
    if (v.mo_ho) sh.push(el('div', 'muted small', v.mo_ho + ' Short trùng tên nhưng chưa rõ của video nào — không xóa'));
    o('dv-ten', ...(sh.length ? sh : [el('span', 'muted small', v.loai === 'short' ? 'giữ video dài' : '—')]));
    const tt = { xong: '✅ đã xóa', dang: '⌛ đang xóa', giu: '↩ ' + v.loi, loi: '❌ ' + v.loi }[v.tt] || '';
    o('dv-tt', tt);
    return tr;
  }

  function tongKet() {
    const c = daChon(), x = demXoa(c), ban = Boolean(st.dang);
    $('dv-xoa').disabled = ban || !c.length;
    $('dv-xoa').textContent = c.length ? `🗑 Xóa ${x.dai} video dài + ${x.short.length} Short` : '🗑 Xóa đã chọn';
    rows.querySelectorAll('[data-nhom]').forEach(i => {
      const het = conLai().filter(v => v.loai === i.dataset.nhom), n = het.filter(v => chon.has(v.id)).length;
      i.checked = n > 0 && n === het.length;
      i.indeterminate = n > 0 && n < het.length;
      i.disabled = ban || !het.length;
    });
    $('dv-quet').disabled = ban;
    $('dv-dung').hidden = st.dang !== 'xoa';
    const d = st.dieu_kien || {};
    $('dv-status').textContent = st.dang === 'quet' ? '⌛ đang đọc kênh…'
      : st.dang === 'xoa' ? `⌛ đang xóa ${st.xong}/${st.tong}…`
      : st.quet_luc ? `${st.ds.filter(v => v.loai === 'dai').length}/${st.tong_dai} video dài đủ ${d.ngay} ngày có dưới ${d.nguong} view` : '';
  }

  function ve(s) {
    st = s;
    baoLoi(s.loi);
    if (s.quet_luc !== luotQuet || s.dang === 'quet') { chon.clear(); luotQuet = s.quet_luc; }
    $('dv-kenh').textContent = s.kenh.title ? `${s.kenh.title} · quét lúc ${s.quet_luc}` : '';
    const d = s.dieu_kien || {};
    rows.replaceChildren(...dauNhom('dai', `Video dài dưới ${d.nguong} view — xóa luôn Short của nó`),
      ...dauNhom('short', `Short dưới ${d.nguong_short} view — chỉ xóa Short, giữ video dài`));
    $('dv-bang').hidden = !s.ds.length;
    $('dv-trong').hidden = s.ds.length > 0;
    $('dv-trong').textContent = s.quet_luc ? 'Không có video nào dưới mức này.' : 'Chưa quét.';
    $('dv-log').textContent = s.lines.length ? s.lines.join('\n') : 'Chưa chạy.';
    tongKet();
    hen();
  }

  $('dv-quet').addEventListener('click', () =>
    goi('/api/donvideo/quet', { ngay: $('dv-ngay').value, nguong: $('dv-nguong').value,
      nguong_short: $('dv-nguong-short').value }));
  $('dv-dung').addEventListener('click', () => goi('/api/donvideo/dung', {}));
  $('dv-xoa').addEventListener('click', () => {
    const c = daChon(), { dai, short: s } = demXoa(c);
    if (!c.length) return;
    const diem = (dai + s.length) * DIEM_XOA;
    const view = s.reduce((t, x) => t + (x.view || 0), 0);
    if (!confirm(`XÓA HẲN trên YouTube ${dai} video dài và ${s.length} Short?\n\n`
      + 'YouTube không cho khôi phục video đã xóa.\n'
      + (s.length ? `Các Short này đang có tổng ${so(view)} view.\n` : '')
      + `Tốn khoảng ${so(diem)}/${so(HAN_MUC)} điểm hạn mức API của hôm nay (đăng video dùng chung hạn mức này).`)) return;
    goi('/api/donvideo/xoa', { id: c.map(v => v.id) });
  });
  goi('/api/donvideo');
})();
