import { TabDriver } from "./driver.js";
import { observeUpload } from "./upload.js";
import { auditCaption, captionText } from "./caption.js";
import { matchContentPost, postTitle, postEpisode, postInfo } from './posts.js';
import { pageTask } from "./dom.js";
import { isTikTok, validateJob, episodeKey, statusGroup, TIKTOK_UPLOAD_URL, TIKTOK_CONTENT_URL, BUILD } from "./model.js";

let running = null;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const dashboard = chrome.runtime.getURL("dashboard.html");
const sameReceipt = (a, b) => {
  if (a === b) return true;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(key => Object.hasOwn(b, key) && sameReceipt(a[key], b[key]));
};
const postKindLabel = kind => ({ scheduled: 'đã lên lịch', processing: 'đang xử lý' })[kind] || 'đã đăng';
const canResumeConfirmation = (receipt, request) => request.type === 'fill' && request.publish === true &&
  receipt.state === 'uncertain' && !receipt.confirmation && receipt.video === request.row.video && receipt.date === request.row.gio_dang &&
  (receipt.tabId === undefined || receipt.tabId === Number(request.tabId)) &&
  (receipt.schedule === undefined ? request.schedule === true : receipt.schedule === request.schedule);
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
chrome.debugger.onDetach.addListener(source => {
  if (running?.tabId === source.tabId && !running.detaching) running.cancelled = true;
});

async function run(request, token) {
  const log = [];
  const captionTrace = [];
  let stage = "Kiểm tra dữ liệu", committed = false;
  const report = async (status, message) => {
    log.push(new Date().toLocaleTimeString("vi-VN") + "  " + message);
    await chrome.storage.local.set({ progress: { status, rowId: request.type === "inspect" ? undefined : request.row?.id,
      version: chrome.runtime.getManifest().version, updatedAt: new Date().toISOString(), log: [...log] } });
    if (request.row?.id && request.type !== "inspect") {
      const { rowResults = {} } = await chrome.storage.local.get("rowResults");
      rowResults[request.row.id] = { trang_thai: status, ghi_chu: message, statusOrigin: "local" };
      await chrome.storage.local.set({ rowResults });
    }
  };
  const check = async () => {
    if (token.cancelled) throw new Error("Da dung thao tac. Ban nhap tren TikTok duoc giu lai.");
    const tab = await chrome.tabs.get(token.tabId);
    if (!isTikTok(tab.url)) throw new Error("Tab khong con o TikTok Studio.");
  };
  const driver = new TabDriver(token.tabId, check, request.selectors);
  const command = (method, params = {}, sessionId = driver.current?.sessionId) => driver.command(method, params, sessionId);
  const dom = (...args) => driver.dom(...args);
  const key = async (key, code, windowsVirtualKeyCode, modifiers = 0, text) => {
    await command("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode, nativeVirtualKeyCode: windowsVirtualKeyCode, modifiers, ...(text ? { text, unmodifiedText: text } : {}) });
    await command("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode, nativeVirtualKeyCode: windowsVirtualKeyCode, modifiers });
  };
  const snapshot = async label => {
    const value = await dom("captionSnapshot");
    // Keep the first steps too (where a lost title shows up) and a short HTML excerpt.
    captionTrace.push({ step: label, at: new Date().toISOString(), ...value, html: value.html?.slice(0, 3000) });
    if (captionTrace.length > 60) captionTrace.splice(10, 1);
    return value;
  };
  const checkCaption = async (label, tags) => {
    const value = await snapshot(label);
    const state = auditCaption(value, request.row.tieu_de, tags);
    if (!state.present) throw new Error("Không thấy ô mô tả khi đọc lại.");
    if (!state.tagsMatch) throw new Error(`Hashtag chưa khớp. Thiếu: ${state.missing.join(" ") || "không"}; thừa/sai: ${state.extra.join(" ") || "không"}. Chưa bấm đăng.`);
    if (!state.titleMatches) throw new Error(`Tiêu đề chưa khớp: ô mô tả đang có "${state.actualTitle || "(trống)"}". Chưa bấm đăng.`);
    return value.text;
  };
  // `timeout` is a duration, or an object whose `at` the callback may push back.
  const waitFor = async (fn, timeout, message) => {
    const deadline = typeof timeout === 'number' ? { at: Date.now() + timeout } : timeout;
    while (Date.now() < deadline.at) {
      await check();
      if (await fn()) return;
      await sleep(500);
    }
    throw new Error(message);
  };
  // The box was clicked; if its popup does not show, click again with pointer events, then with a real
  // mouse click through the debugger. A box reporting aria-expanded without a recognisable popup is a
  // markup change, not a missed click.
  const openPopup = async (field, ready, message) => {
    const unknown = () => new Error(`Popup ${field === "date" ? "ngay" : "gio"} da mo (aria-expanded) nhung chua nhan dien duoc lich/gio ben trong. Xuat chan doan de kiem tra.`);
    const settled = timeout => waitFor(ready, timeout, "").then(() => true, () => false);
    if (await settled(2500)) return;
    for (const strategy of ["events", "mouse"]) {
      if (await dom("pickerExpanded", { field }) === true) throw unknown();
      if (strategy === "mouse") {
        await dom("fieldRect", { field }); await sleep(300);
        const rect = await dom("fieldRect", { field });
        if (!rect) break;
        await driver.clickAt(rect.x, rect.y);
      } else await dom(field === "date" ? "openDate" : "openTime", { strategy });
      if (await settled(3000)) return;
    }
    throw await dom("pickerExpanded", { field }) === true ? unknown() : new Error(message);
  };
  // TikTok's Picker popover stays open after the last choice and would read as a dialog. It is dismissed
  // like a user would (press outside, Escape) and, failing that, through its own trigger.
  const closePickers = async () => {
    const closed = () => dom("pickersClosed");
    if (await closed()) return true;
    const settled = () => waitFor(closed, 2000, "").then(() => true, () => false);
    await dom("closePickers");
    if (await settled()) return true;
    await key("Escape", "Escape", 27);
    if (await settled()) return true;
    for (const field of ["time", "date"]) if (await dom("togglePicker", { field }) && await settled()) return true;
    return closed();
  };
  const onContentPage = async () => {
    const tab = await chrome.tabs.get(token.tabId).catch(() => null);
    return !!tab && isTikTok(tab.url) && /^\/tiktokstudio\/content\/?$/.test(new URL(tab.url).pathname);
  };
  const verifySubmission = async label => {
    if (!await dom('draftCheck', { video: request.row.video })) throw new Error('Video trong ban nhap da thay doi. Dung truoc khi dang.');
    const caption = await checkCaption(label, request.row.hashtag.trim().split(/\s+/).filter(Boolean));
    const [date, time] = (request.row.gio_dang || '').split('T');
    if (request.schedule) {
      validateJob(request.row, true);
      if (!await dom('scheduleCheck', { date, time })) throw new Error('Ngay/gio da thay doi. Dung truoc khi dang.');
    } else if (!await dom('immediateCheck')) throw new Error('TikTok dang bat Len lich. Bat Len lich trong extension hoac tat tren TikTok truoc khi dang ngay.');
    if (!(await dom('uploadState')).ready) throw new Error('Video chua tai thanh cong 100%. Chua bam xac nhan.');
    return { video: request.row.video, schedule: request.schedule, date, time, caption, authorized: true };
  };
  const saveSubmission = async (key, receipt) => {
    const { submissions = {} } = await chrome.storage.local.get('submissions');
    submissions[key] = receipt;
    await chrome.storage.local.set({ submissions });
  };
  const newSubmission = previous => {
    const receipt = { state: 'uncertain', video: request.row.video, date: request.row.gio_dang,
      title: request.row.tieu_de, schedule: request.schedule, tabId: token.tabId, at: new Date().toISOString() };
    if (previous) {
      const { previousAttempts = [], ...lastAttempt } = previous;
      receipt.previousAttempts = [...previousAttempts, lastAttempt];
      receipt.repostAuthorizedAt = receipt.at;
    }
    return receipt;
  };
  const finishSubmission = async (key, receipt, resume = false) => {
    if (resume && (await dom('publishOutcome')).state !== 'confirmation') throw new Error('Lan bam truoc chua ro ket qua va khong con dung hop thoai cho xac nhan. Kiem tra TikTok; khong bam lai nut dang.');
    let contentSince = 0, contentMessage = '', unmatched = '';
    // Rows read so far on Nội dung. Since 11/12/2026 a schedule fills earlier free slots, so the new post
    // can sit below the first screen of the list (sorted by date, newest first): scroll until it shows.
    const seen = new Map();
    let scroll = { atEnd: false, rounds: 0 };
    const deadline = { at: Date.now() + 45_000 };
    // 11/12/2026 (user): landing on Nội dung after the click is the receipt. The title match only adds
    // evidence; a title not found after the whole list was read (or after the minute) no longer ends in doubt.
    const settle = () => { unmatched = `Chưa đối chiếu được tiêu đề trong ${seen.size} bài đã đọc${scroll.atEnd ? ' (đã cuộn hết danh sách)' : ''}.`; return true; };
    await waitFor(async () => {
      let outcome;
      try { outcome = await driver.publicationState(); }
      catch {
        // The SPA replaces its document while moving to Nội dung; the tab URL still says where it is.
        driver.current = null;
        outcome = await onContentPage() ? { state: 'content', content: { page: true, ready: false, posts: [] } } : null;
        if (!outcome) return false;
      }
      if (outcome.state === 'content') {
        stage = 'Đối chiếu danh sách bài đăng';
        if (!contentSince) {
          contentSince = Date.now();
          // The list renders after the redirect; give it a full minute rather than what is left of the 45 s.
          deadline.at = Math.max(deadline.at, contentSince + 60_000);
          await report('running', 'Đã chuyển sang Nội dung. Đang đối chiếu tiêu đề và trạng thái bài trên TikTok...');
        }
        if (!outcome.content.ready) { contentMessage = 'Chưa đọc được danh sách bài trên trang Nội dung.'; return false; }
        for (const post of outcome.content.posts) seen.set(post.id, post);
        const previous = receipt.previousAttempts || [];
        const matched = matchContentPost([...seen.values()], { title: receipt.caption || receipt.title || request.row.tieu_de,
          schedule: request.schedule, date: request.row.gio_dang, excludeIds: previous.map(attempt => attempt.postEvidence?.id).filter(Boolean) });
        contentMessage = matched.message || '';
        if (matched.state === 'missing') {
          scroll = await scrollContentList(driver, scroll, true);
          // The whole list was read once (rows present, a moment after the redirect) without the title: done anyway.
          if (scroll.atEnd && seen.size && Date.now() - contentSince >= 3000) return settle();
          contentMessage = `Chưa thấy tiêu đề khớp trong ${seen.size} bài đã đọc; đang cuộn tiếp.`;
          return false;
        }
        if (matched.state !== 'matched') return false;
        if (previous.some(attempt => !attempt.postEvidence?.id && (!request.schedule || attempt.date === receipt.date))) {
          contentMessage = 'Tiêu đề khớp nhưng lần đăng lại chưa phân biệt được với bài cũ. Kiểm tra danh sách trên TikTok.';
          return false;
        }
        receipt.postEvidence = { ...matched.post, source: 'content-list', matchedBy: 'title', checkedAt: new Date().toISOString(), ...(matched.message ? { note: matched.message } : {}) };
        return true;
      }
      if (['error', 'dialog'].includes(outcome.state)) throw new Error('Can kiem tra TikTok: ' + outcome.message);
      if (outcome.state === 'confirmation' && !receipt.confirmation && outcome.ready) {
        stage = 'Xác nhận Đăng ngay';
        const verified = await verifySubmission('Trước xác nhận Đăng ngay');
        receipt.caption = verified.caption;
        receipt.confirmation = { kind: outcome.kind, state: 'attempted', at: new Date().toISOString() };
        // Reserve the confirmation before clicking; even an uncertain response must not repeat it.
        await saveSubmission(key, receipt);
        await dom('confirmPublish', verified);
        await report('running', 'Đã bấm Đăng ngay trong hộp thoại kiểm tra video chưa hoàn tất. Đang chờ TikTok xác nhận kết quả.');
      }
      return outcome.state === 'success';
    }, deadline, 'Da bam nut nhung chua xac nhan thanh cong. Kiem tra TikTok; khong chay lai de tranh trung video.')
      .catch(error => {
        // Already on Nội dung when the minute ran out: the click took effect, only the evidence is missing.
        if (contentSince && !token.cancelled) return settle();
        if (contentMessage) error.message += ' ' + contentMessage;
        throw error;
      });
    receipt.state = 'success';
    if (unmatched) receipt.redirected = { to: 'content', at: new Date().toISOString(), note: unmatched };
    await saveSubmission(key, receipt);
    const confirmation = receipt.postEvidence
      ? `Đã thấy đúng tiêu đề trong Nội dung: ${postKindLabel(receipt.postEvidence.kind)} · ${receipt.postEvidence.stage || 'chưa có nhãn ngày'} · ${receipt.postEvidence.url}`
        + (receipt.postEvidence.note ? ' · ' + receipt.postEvidence.note : '')
      : unmatched
        ? `Đã bấm ${request.schedule ? 'Lên lịch' : 'Đăng'} và TikTok đã chuyển sang Nội dung: tính là xong. ${unmatched} Không đăng lại; xem trên TikTok nếu cần.`
        : (request.schedule ? 'TikTok da xac nhan len lich thanh cong.' : 'TikTok da xac nhan dang thanh cong.');
    await report('done', confirmation);
  };
  try {
    await check();
    if (request.type !== "inspect") validateJob(request.row, request.schedule);
    const receiptKey = request.row && (episodeKey(request.row.video) || request.row.video.toLowerCase());
    let previousSubmission, repost = false;
    if (request.publish) {
      const { submissions = {} } = await chrome.storage.local.get("submissions");
      previousSubmission = submissions[receiptKey];
      repost = Object.hasOwn(request.repostReceipts || {}, receiptKey);
      if (repost && (!previousSubmission || !sameReceipt(previousSubmission, request.repostReceipts[receiptKey]))) throw new Error('Bien nhan da thay doi. Xac nhan lai yeu cau dang lai.');
      if (previousSubmission && !repost && !canResumeConfirmation(previousSubmission, request)) throw new Error("Video nay da co lan bam Dang / Len lich. Kiem tra TikTok; chon Cho phep dang lai neu muon dang them lan nua.");
    }
    let tab = await chrome.tabs.get(token.tabId);
    if (request.type === 'prepare' && (request.freshUpload || /^\/tiktokstudio\/content\/?$/.test(new URL(tab.url).pathname))) {
      stage = 'Mở trang tải lên';
      await report('running', 'Đang tự mở trang tải lên TikTok cho video tiếp theo...');
      await check();
      // 10/12/2026: after a failed video the tab is still on the upload page with its broken draft, so the
      // page is reloaded for real (tabs.reload) and the wait only ends after a fresh load completes;
      // tabs.update with the same URL could return before the old "complete" status changed.
      let loaded = false;
      const onUpdated = (tabId, info) => { if (tabId === token.tabId && info.status === 'complete') loaded = true; };
      chrome.tabs.onUpdated.addListener(onUpdated);
      try {
        if (/^\/tiktokstudio\/upload\/?$/.test(new URL(tab.url).pathname)) await chrome.tabs.reload(token.tabId, { bypassCache: false });
        else await chrome.tabs.update(token.tabId, { url: TIKTOK_UPLOAD_URL });
        await waitFor(async () => {
          tab = await chrome.tabs.get(token.tabId);
          return loaded && tab.status === 'complete' && /^\/tiktokstudio\/upload\/?$/.test(new URL(tab.url).pathname);
        }, 30_000, 'Trang tải lên TikTok chưa sẵn sàng sau 30 giây. Chưa nạp video; kiểm tra kết nối hoặc đăng nhập.');
      } finally { chrome.tabs.onUpdated.removeListener(onUpdated); }
      // The upload widget mounts a moment after "complete".
      await sleep(1500);
    }
    if (request.type !== "inspect" && !/\/(tiktokstudio|creator-center)\/upload/.test(new URL(tab.url).pathname)) {
      throw new Error("Mo trang Tai len TikTok Studio truoc khi chay.");
    }
    stage = "Kết nối tab TikTok";
    await report("running", "Ket noi tab TikTok...");
    await driver.attach();
    if (request.type === "inspect") {
      const diagnostic = await driver.inspect(true);
      await report("done", "Da doc cau truc trang.");
      return { diagnostic };
    }
    if (previousSubmission && !repost) {
      stage = 'Tiếp tục xác nhận Đăng ngay';
      await waitFor(() => driver.findEditor(), 8000, 'Khong con ban nhap de xac nhan. Kiem tra ket qua tren TikTok.');
      await report('running', 'Tiếp tục hộp thoại của lần bấm trước; không nạp video, điền lại nội dung hoặc bấm lại Lên lịch.');
      committed = true;
      await finishSubmission(receiptKey, previousSubmission, true);
      return {};
    }
    if (repost && request.type === 'fill') {
      stage = 'Kiểm tra yêu cầu đăng lại';
      await waitFor(() => driver.findEditor(), 8000, 'Khong con ban nhap de dang lai. Mo trang tai len va dung Nap & dien.');
      const outcome = await dom('publishOutcome');
      if (outcome.state === 'confirmation') {
        if (!canResumeConfirmation({ ...previousSubmission, state: 'uncertain', confirmation: undefined }, request)) throw new Error('Hop thoai dang mo khong khop video, tab hoac lich cua lan truoc. Chua bam xac nhan.');
        await report('running', 'Đã xác nhận thử lại Đăng ngay; giữ nguyên video, mô tả và lịch. Biên nhận cũ được giữ trong lịch sử.');
        committed = true;
        await finishSubmission(receiptKey, newSubmission(previousSubmission), true);
        return {};
      }
      if (outcome.state !== 'waiting') throw new Error('Trang dang co thong bao can kiem tra. Chua dang lai: ' + outcome.message);
    }
    if (request.type === "prepare") {
      stage = "Nạp video";
      let input, opened = false;
      await waitFor(async () => {
        input = await driver.fileInput();
        if (input) return true;
        if (!opened) opened = await driver.openFileControl();
        return false;
      }, 30_000, "Chua thay o tai video sau 30 giay. Mo trang Tai len, kiem tra dang nhap. Chan doan da duoc luu.");
      if (!input.objectId) throw new Error("Khong truy cap duoc o tai video.");
      let probeId;
      try {
        const probe = await command("Runtime.callFunctionOn", { objectId: input.objectId, functionDeclaration: observeUpload.toString() }, input.sessionId);
        probeId = probe.result?.objectId;
        if (!probeId || probe.exceptionDetails) throw new Error("Không khởi tạo được bước xác nhận file. Chưa nạp video.");
        await command("DOM.setFileInputFiles", { objectId: input.objectId, files: [request.row.video] }, input.sessionId);
        const selected = await command("Runtime.callFunctionOn", {
          objectId: probeId, functionDeclaration: "function() { return this.read(); }",
          returnByValue: true, awaitPromise: true,
        }, input.sessionId);
        const file = selected.result?.value;
        if (!file) throw new Error("Không đọc được file từ ô tải hoặc sự kiện chọn file. Kiểm tra bản nháp trước khi nạp lại. File: " + request.row.video);
        if (!file.size || !file.readable) throw new Error(`Chrome không đọc được nội dung video (file mất, rỗng hoặc không có quyền đọc). File: ${request.row.video}; dung lượng: ${file.size}; ${file.readError || "không đọc được byte đầu"}`);
        if (file.name.normalize("NFC") !== request.row.video.split(/[\\/]/).at(-1).normalize("NFC")) throw new Error(`File nhận được không khớp: ${file.name}. File đã chọn: ${request.row.video}`);
      } finally {
        // Cleanup must also run after cancellation, without invoking check().
        const target = { tabId: token.tabId, ...(input.sessionId ? { sessionId: input.sessionId } : {}) };
        if (probeId) await chrome.debugger.sendCommand(target, "Runtime.callFunctionOn", { objectId: probeId, functionDeclaration: "function() { this.dispose(); }" }).catch(() => {});
        for (const objectId of [probeId, input.objectId].filter(Boolean)) await chrome.debugger.sendCommand(target, "Runtime.releaseObject", { objectId }).catch(() => {});
      }
      await report("running", "Da nap file. Dang cho o mo ta...");
    }
    stage = "Điền mô tả / hashtag";
    await driver.keepPageActive();
    await waitFor(() => driver.findEditor(), 120_000, "Chua thay o mo ta. Kiem tra tai video / dang nhap, roi bam Dien tiep.");
    if (request.type === "prepare") await dom("draftMark", { video: request.row.video });
    if (request.publish && !await dom("draftCheck", { video: request.row.video })) throw new Error("Chua xac nhan ban nhap nay duoc nap tu video da chon. Khong tu dong dang; kiem tra video tren TikTok.");
    const knownDraft = await dom("draftCheck", { video: request.row.video });
    const tags = request.row.hashtag.trim().split(/\s+/).filter(Boolean);
    const suggestionNotes = [];
    // A tag is in: the editor shows it followed by a space, or as TikTok's hashtag entity. The markup is
    // read rather than innerText, which drops a trailing space.
    const committedTag = (value, tag) => {
      const text = String(value?.html ?? value?.text ?? "").replace(/<[^>]+>/g, "").replace(/&nbsp;/g, " ")
        .normalize("NFC").replace(/[\u200b-\u200d\ufeff]/g, "");
      if (/\s$/.test(text) && text.trimEnd().toLowerCase().endsWith(tag.normalize("NFC").toLowerCase())) return true;
      const escaped = tag.normalize("NFC").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      return new RegExp('class="mention"[^>]*>(?:<span[^>]*>)*' + escaped + '</span>', "i").test(value?.html || "");
    };
    const sameEditor = (a, b) => a?.present && b?.present && a.editorId === b.editorId && a.editorKey === b.editorKey;
    const neutralFocus = state => !state.dialogOpen && (state.focused || ['BODY', 'HTML'].includes(state.active?.tag));
    const focusError = () => new Error("Ô mô tả đã mất focus hoặc có hộp thoại. Dừng để không gửi phím nhầm vào nút đăng / ô khác.");
    const interruptedCaption = () => Object.assign(new Error("Vị trí nhập trong ô mô tả đã thay đổi do thao tác trên trang."), { code: 'CAPTION_INTERRUPTED' });
    let expectedEditor;
    const verifyEditor = async (focused = true) => {
      const state = await dom("captionSnapshot");
      if (!sameEditor(state, expectedEditor)) {
        if (!neutralFocus(state)) throw focusError();
        const error = new Error("TikTok vừa tạo lại ô mô tả trong lúc điền.");
        error.code = 'CAPTION_REPLACED'; throw error;
      }
      if (!state.editable || state.dialogOpen) throw focusError();
      if (focused && (!state.focused || !state.selection?.inside)) {
        if (neutralFocus(state)) throw interruptedCaption();
        throw focusError();
      }
      return state;
    };
    const focusCaption = async (initial = false) => {
      const state = await verifyEditor(false);
      if (!initial && !neutralFocus(state)) throw focusError();
      await dom("captionFocusOnly");
      await verifyEditor();
    };
    // React/Draft can commit an older value after a native key event. Read until
    // the text AND token markup settle before sending the next edit.
    const settleCaption = async (quietMs = 1000) => {
      let previous = await verifyEditor(), stableSince = Date.now();
      const deadline = Date.now() + 8000;
      while (Date.now() < deadline) {
        await sleep(150);
        const state = await verifyEditor();
        if (state.text !== previous.text || state.html !== previous.html) stableSince = Date.now();
        previous = state;
        if (Date.now() - stableSince >= quietMs) return state;
      }
      throw new Error("Ô mô tả vẫn đang cập nhật. Chưa nhập thêm nội dung; chờ TikTok ổn định rồi Điền tiếp.");
    };
    const stableCaption = async () => {
      let previous, stableSince = 0;
      await waitFor(async () => {
        if (!await driver.findEditor()) { previous = null; return false; }
        const state = await dom("captionSnapshot");
        if (state.dialogOpen) throw focusError();
        if (!state.editable) { previous = null; return false; }
        if (!sameEditor(previous, state) || previous.text !== state.text) stableSince = Date.now();
        previous = state;
        return Date.now() - stableSince >= 1000;
      }, 10_000, "Ô mô tả chưa ổn định. Giữ bản nháp và thử Điền tiếp sau khi TikTok khởi tạo xong.");
      return previous;
    };
    const appendTag = async tag => {
      await focusCaption();
      // Native selection events keep the editor's internal caret outside hashtag entities.
      await key("End", "End", 35, 2);
      await sleep(150);
      await verifyEditor();
      await key("ArrowRight", "ArrowRight", 39);
      await sleep(150);
      await verifyEditor();
      await key(" ", "Space", 32, 0, " ");
      await sleep(150);
      await verifyEditor();
      await command("Input.insertText", { text: tag });
      await snapshot("Đã nhập " + tag);
      await settleCaption();
      await snapshot("Trước Enter " + tag);
      await verifyEditor();
      // Enter takes TikTok's highlighted suggestion, which may be another tag (#audioviral for #audio):
      // the suggestion that is exactly this tag is clicked first when the list shows it.
      const suggestion = await dom("pickHashtagSuggestion", { tag });
      let value;
      if (suggestion.clicked) {
        await settleCaption();
        value = await snapshot("Sau chọn gợi ý " + tag);
        suggestionNotes.push(`${tag}: bấm đúng gợi ý (danh sách: ${suggestion.options.join(" ") || "trống"})`);
      }
      if (!committedTag(value, tag)) {
        if (suggestion.clicked) await verifyEditor();
        await key("Enter", "Enter", 13, 0, "\r");
        await settleCaption();
        value = await snapshot("Sau Enter " + tag);
      }
      await verifyEditor(false);
      return value;
    };
    // Always clear first, including the initial attempt: replacing a selection in
    // one insertText can leave Draft's previous title/entity state behind.
    const typeTitle = async () => {
      const title = request.row.tieu_de.normalize("NFC").trim();
      for (let tries = 0; ; tries++) {
        await focusCaption();
        await key("a", "KeyA", 65, 2);
        await sleep(150);
        const selected = await verifyEditor();
        if (captionText(selected.text) !== captionText(selected.selection.text)) throw interruptedCaption();
        await key("Backspace", "Backspace", 8);
        const cleared = await settleCaption(500);
        // Never append a title to text that the editor failed to delete.
        if (!captionText(cleared.text)) {
          await command("Input.insertText", { text: title });
          await settleCaption();
        }
        const state = auditCaption(await snapshot(tries ? `Đọc lại tiêu đề (lần ${tries + 1})` : "Sau khi nhập tiêu đề"), title, []);
        if (state.titleMatches && !state.actualTags.length) return;
        if (tries >= 2) throw new Error(`Tiêu đề chưa khớp sau ${tries + 1} lần nhập: ô mô tả đang có "${state.actualTitle || "(trống)"}". Chưa nhập hashtag, chưa bấm đăng.`);
        await report("running", `Tiêu đề chưa vào ô mô tả (đang có "${state.actualTitle || "trống"}"). Xóa và nhập lại lần ${tries + 2}.`);
        await focusCaption();
      }
    };
    const verifyTitle = state => {
      if (state.titleMatches) return;
      const error = new Error(`Tiêu đề bị mất sau khi nhập hashtag hoặc đã thay đổi: ô mô tả đang có "${state.actualTitle || "(trống)"}".`);
      error.code = 'TITLE_LOST'; throw error;
    };
    for (let attempt = 0; attempt < 2; attempt++) {
      expectedEditor = await stableCaption();
      try {
        if (knownDraft && !await dom("draftCheck", { video: request.row.video })) throw new Error("Video trong bản nháp đã đổi. Không tự điền lại mô tả.");
        if (attempt && !neutralFocus(expectedEditor)) throw focusError();
        await focusCaption(attempt === 0);
        await typeTitle();
        const completed = [];
        for (const tag of tags) {
          completed.push(tag);
          let value = await appendTag(tag);
          let state = auditCaption(value, request.row.tieu_de, completed);
          verifyTitle(state);
          // One bounded repair pass; never keep appending duplicates to a broken editor.
          if (state.missing.length && !state.extra.length) {
            await report("running", "Nhập lại hashtag bị mất: " + state.missing.join(" "));
            for (const missing of state.missing) value = await appendTag(missing);
            state = auditCaption(value, request.row.tieu_de, completed);
            verifyTitle(state);
          }
          if (!state.tagsMatch) throw new Error(`Sau Enter ${tag}, hashtag chưa được giữ đủ. Thiếu: ${state.missing.join(" ")}; thừa/sai: ${state.extra.join(" ")}`
            + (state.extra.length ? ` (TikTok tự chọn gợi ý khác thay cho ${tag})` : "") + `. Đã lưu từng bước để kiểm tra.`);
        }
        await verifyEditor(false);
        const filled = auditCaption(await snapshot("Kiểm tra tiêu đề sau hashtag"), request.row.tieu_de, tags);
        verifyTitle(filled);
        await checkCaption("Sau khi điền", tags);
        break;
      } catch (error) {
        if (!['CAPTION_REPLACED', 'TITLE_LOST', 'CAPTION_INTERRUPTED'].includes(error.code)) throw error;
        const lost = error.code === 'TITLE_LOST';
        const interrupted = error.code === 'CAPTION_INTERRUPTED';
        await snapshot(lost ? "Tiêu đề bị mất" : interrupted ? "Vị trí nhập bị thay đổi" : "Ô mô tả bị tạo lại");
        if (attempt) throw new Error(lost ? `${error.message} Đã điền lại một lần vẫn mất. Chưa bấm đăng.` : interrupted
          ? "Vị trí nhập tiếp tục bị thay đổi trong tab TikTok. Giữ bản nháp; bấm Điền tiếp khi xong thao tác trên trang."
          : "TikTok tiếp tục tạo lại ô mô tả sau một lần thử lại. Chưa bấm đăng; chờ trang ổn định rồi Điền tiếp.");
        if (!lost && (!knownDraft || !await dom("draftCheck", { video: request.row.video }))) throw new Error("Video trong bản nháp đã đổi hoặc chưa được xác nhận. Không tự điền lại mô tả.");
        await report("running", lost ? "Tiêu đề bị mất sau khi nhập hashtag. Xóa ô mô tả, điền lại tiêu đề và hashtag một lần."
          : interrupted ? "Thao tác trên trang vừa đổi vị trí nhập. Điền lại tiêu đề và hashtag một lần trên cùng video."
          : "TikTok vừa tạo lại ô mô tả. Chờ ổn định rồi điền lại tiêu đề và hashtag một lần trên cùng video.");
      }
    }
    await report("running", "Đã điền và đọc lại đúng tiêu đề/hashtag.");
    if (tags.length) await report("running", `Hashtag: đã nhập ${tags.length} mục, mỗi mục cách trước, chờ 1 giây rồi bấm đúng gợi ý hoặc Enter; đã đọc lại nội dung.`
      + (suggestionNotes.length ? " " + suggestionNotes.join("; ") : ""));
    if (request.schedule) {
      stage = "Bật lên lịch";
      const state = await dom("schedule");
      await report("running", state === "already" ? "Len lich da bat, giu nguyen." : "Da bat Len lich.");
      stage = "Tìm ô ngày / giờ";
      await waitFor(() => dom("scheduleReady"), 8000, "Chua tim thay o ngay/gio. Xuat chan doan de kiem tra.");
      const [date, time] = request.row.gio_dang.split("T");
      stage = "Chọn ngày " + date;
      if (await dom("dateCheck", { date })) {
        await report("running", "Ngày trên TikTok đã khớp, giữ nguyên.");
      } else if (await dom("openDate", { date })) {
        await openPopup("date", () => dom("datePickerReady", { date }), "Popup ngay chua mo sau khi bam o ngay.");
        const [year, month] = date.split('-').map(Number);
        const targetMonth = year * 12 + month - 1;
        let picked = false;
        for (let attempt = 0; attempt <= 12; attempt++) {
          let calendar = await dom("calendarState");
          if (calendar.count === 1) {
            await waitFor(async () => (await dom("calendarState")).gridValid, 4000, "Chua doc duoc thang/nam va luoi ngay cua popup TikTok.");
            calendar = await dom("calendarState");
          }
          if (await dom("pickDate", { value: date }) === "picked") { picked = true; break; }
          if (attempt === 12) break;
          const direction = calendar.count ? Math.sign(targetMonth - calendar.index) : 1;
          if (!direction || !await dom("changeMonth", { direction })) break;
          if (calendar.count) {
            await waitFor(async () => {
              const next = await dom("calendarState");
              return next.count === 1 && next.gridValid && next.index === calendar.index + direction;
            }, 4000, "Lich chua chuyen dung thang. Chua bam tiep de tranh chon nham ngay.");
          } else await sleep(300);
        }
        if (!picked) throw new Error("Chua nhan dien duoc ngay trong lich. Xuat chan doan khi lich dang mo.");
      } else await dom("setDate", { value: date });
      await waitFor(() => dom("dateCheck", { date }), 4000, "Ngay doc lai khong khop sau khi chon. Chua chon gio / dang.");
      stage = "Chọn giờ " + time;
      if (await dom("timeCheck", { time })) {
        await report("running", "Giờ trên TikTok đã khớp, giữ nguyên.");
      } else if (await dom("openTime")) {
        await openPopup("time", () => dom("timePickerReady"), "Popup gio chua mo sau khi bam o gio.");
        const [hour, minute] = time.split(":");
        if (!await dom("pickTime", { part: "hour", value: hour })) throw new Error("Chua nhan dien duoc cot gio. Xuat chan doan khi bang gio dang mo.");
        await waitFor(() => dom("timePartCheck", { part: "hour", value: hour }), 4000, "Gio doc lai khong khop sau khi chon.");
        await dom("openTime");
        await openPopup("time", () => dom("timePickerReady"), "Popup phut chua san sang sau khi chon gio.");
        if (!await dom("pickTime", { part: "minute", value: minute })) throw new Error("Chua nhan dien duoc cot phut. Xuat chan doan khi bang gio dang mo.");
      } else await dom("setTime", { value: time });
      await sleep(500);
      stage = "Đóng bảng chọn ngày / giờ";
      if (!await closePickers()) await report("running", "Bảng chọn ngày / giờ vẫn mở sau khi chọn; tiếp tục vì giá trị đã đọc đúng.");
      stage = "Đọc lại ngày / giờ";
      await waitFor(() => dom("scheduleCheck", { date, time }), 4000, "Ngay/gio doc lai khong khop. Chua xac nhan lich.");
      await report("running", "Da doc lai dung ngay/gio tren bieu mau.");
    }
    if (request.publish) {
      stage = "Đăng / lên lịch";
      await report("running", "Dang cho tai/xu ly video: cần thanh tải success 100% và nút Đăng / Lên lịch sẵn sàng...");
      await waitFor(() => dom("publishReady", { schedule: request.schedule }), 30 * 60_000, "Chưa xác nhận tải success 100% hoặc nút Đăng / Lên lịch chưa sẵn sàng sau 30 phút.");
      await closePickers();
      const verified = await verifySubmission("Trước khi đăng");
      const priorOutcome = await dom('publishOutcome');
      if (priorOutcome.state !== 'waiting') throw new Error('Trang dang co thong bao/hoi thoai can kiem tra. Khong bam dang khi ket qua mo ho: ' + priorOutcome.message);
      const receipt = newSubmission(repost ? previousSubmission : null);
      receipt.caption = verified.caption;
      // Persist before clicking: a worker restart must never repeat a submission.
      await saveSubmission(receiptKey, receipt);
      committed = true;
      await dom("publish", { schedule: request.schedule, authorized: true });
      await finishSubmission(receiptKey, receipt);
    } else await report("review", "Cho kiem tra tren TikTok. Chua bam Dang / Len lich; video co the van dang tai hoac xu ly.");
    return {};
  } catch (error) {
    let diagnostic = { version: chrome.runtime.getManifest().version, selectors: request.selectors || {}, stage, error: error.message,
      expectedCaption: request.row && { title: request.row.tieu_de, hashtag: request.row.hashtag }, captionTrace,
      expectedSchedule: request.schedule ? request.row?.gio_dang : null, capturedAt: new Date().toISOString() };
    if (driver.attached && !token.cancelled) {
      // A failed schedule step is below the fold: bring that block into the screenshot first.
      if (request.schedule && /ngày|giờ|lịch/i.test(stage)) await dom("revealSchedule").catch(() => {});
      try { diagnostic = { ...diagnostic, ...await driver.inspect(true) }; } catch (captureError) { diagnostic.captureError = captureError.message; }
    }
    if (!token.cancelled) {
      await chrome.storage.local.set({ lastDiagnostic: diagnostic });
      error.message = `[${stage}] ${error.message}`;
    }
    // The queue decides whether the next video still runs: a tab or page problem is not this video's
    // fault, and a click whose outcome is unknown must leave the page untouched.
    error.stage = stage; error.committed = committed;
    error.fatal = token.cancelled || ["Mở trang tải lên", "Kết nối tab TikTok"].includes(stage)
      || /Tab khong con o TikTok Studio|Mo trang Tai len TikTok Studio truoc khi chay/.test(error.message);
    if (request.queued && driver.attached && !error.fatal && !committed) {
      // The next video reloads the upload page on purpose: silence this draft's "leave site?" prompt.
      await driver.evaluate(null, "disarmUnload").catch(() => {});
      if (driver.current?.sessionId) await dom("disarmUnload").catch(() => {});
    }
    await report(token.cancelled ? "stopped" : "error", error.message);
    throw error;
  } finally {
    // Every run (done, error or stopped) keeps its caption steps for later diagnosis.
    if (captionTrace.length) await chrome.storage.local.set({ lastCaptionTrace: { at: new Date().toISOString(),
      version: chrome.runtime.getManifest().version, rowId: request.row?.id, title: request.row?.tieu_de, stopped: token.cancelled, trace: captionTrace } }).catch(() => {});
    token.detaching = true;
    await driver.close();
    token.detaching = false;
  }
}

/* One scroll step through the Nội dung table via the debugger. After the end of the list it jumps back
   to the top, where a post that has just left processing appears, and starts over. */
async function scrollContentList(driver, state, wrap = false) {
  const rounds = state.rounds + 1;
  if (state.atEnd && !wrap) return { ...state, rounds, moved: false };
  try {
    const step = await driver.evaluate(null, 'contentScroll', state.atEnd ? { top: true } : {});
    return { atEnd: !!step?.atEnd && !state.atEnd, rounds, moved: !!step?.moved };
  } catch { return { ...state, rounds, moved: false }; }
}

async function checkContentList(request, token) {
  const rows = request.rows || [request.row];
  if (!rows.length || rows.some(row => !row?.id || typeof row.tieu_de !== 'string' || !row.tieu_de.trim())) throw new Error('Chọn video có tiêu đề để kiểm tra.');
  const check = async () => {
    if (token.cancelled) throw new Error('Đã dừng kiểm tra bài đăng.');
    const tab = await chrome.tabs.get(token.tabId);
    if (!isTikTok(tab.url) || !/^\/tiktokstudio\/content\/?$/.test(new URL(tab.url).pathname)) throw new Error('Chọn tab Nội dung TikTok Studio để kiểm tra bài đăng.');
  };
  const driver = new TabDriver(token.tabId, check);
  try {
    await check(); await driver.attach();
    await chrome.storage.local.set({ progress: { status: 'running', version: chrome.runtime.getManifest().version,
      log: ['Đang đọc danh sách bài trên trang Nội dung TikTok...'], updatedAt: new Date().toISOString() } });
    let content, readySince = 0;
    for (let attempt = 0; attempt < 30; attempt++) {
      await check();
      try { content = await driver.evaluate(null, 'contentPosts'); } catch { content = null; }
      // An empty table is "ready" while its rows are still rendering: give the first rows a few seconds.
      if (content?.ready && (content.posts.length || (readySince && Date.now() - readySince > 4000))) break;
      if (content?.ready) readySince ||= Date.now();
      await sleep(500);
    }
    if (!content?.ready) throw new Error('Chưa đọc được bảng Nội dung TikTok. Giữ trang mở rồi kiểm tra lại.');
    // The virtualized list shows one screen; scroll until every title is seen or the list ends (≤ 30 s).
    const seen = new Map(content.posts.map(post => [post.id, post]));
    const wanted = rows.map(row => postTitle(row.tieu_de));
    let scroll = { atEnd: false, rounds: 0, moved: true }, idle = 0;
    const until = Date.now() + 30_000;
    while (Date.now() < until && scroll.rounds < 60) {
      await check();
      const titles = new Set([...seen.values()].map(post => postTitle(post.caption)));
      if (wanted.every(title => titles.has(title))) break;
      scroll = await scrollContentList(driver, scroll);
      await sleep(600);
      const before = seen.size;
      try { for (const post of (await driver.evaluate(null, 'contentPosts')).posts || []) seen.set(post.id, post); } catch { /* document replaced */ }
      idle = seen.size > before ? 0 : idle + 1;
      if ((scroll.atEnd && idle >= 2) || (!scroll.moved && idle >= 3)) break;
    }
    content = { ...content, posts: [...seen.values()] };
    await check();
    const { rowResults = {}, submissions = {} } = await chrome.storage.local.get(['rowResults', 'submissions']);
    const results = [], checkedAt = new Date().toISOString();
    for (const row of rows) {
      const match = matchContentPost(content.posts, { title: row.tieu_de });
      const key = episodeKey(row.video) || String(row.video || '').toLowerCase();
      if (match.state === 'matched' && match.post.kind === 'processing') {
        // A manual check proves nothing about which click made a post still in review: look again later.
        if (statusGroup(rowResults[row.id] || row) !== 'done') rowResults[row.id] = { trang_thai: 'review', ghi_chu: `TikTok đang xử lý bài này: ${match.post.url}`, statusOrigin: 'local' };
        results.push({ id: row.id, state: 'processing', message: `đang xử lý · ${match.post.url}` });
      } else if (match.state === 'matched') {
        const postEvidence = { ...match.post, source: 'content-list', matchedBy: 'title', checkedAt };
        const note = `Đã thấy bài ${postKindLabel(match.post.kind)}: ${match.post.stage} · ${match.post.url}`;
        rowResults[row.id] = { trang_thai: 'done', ghi_chu: note, statusOrigin: 'local', postEvidence };
        if (key) submissions[key] = { ...(submissions[key] || { video: row.video, title: row.tieu_de, date: row.gio_dang, schedule: match.post.kind === 'scheduled', at: null }), state: 'success', postEvidence };
        results.push({ id: row.id, state: 'matched', message: note });
      } else {
        // A virtualized table can omit an older post; absence must not erase existing success.
        if (statusGroup(rowResults[row.id] || row) !== 'done') rowResults[row.id] = { trang_thai: 'review', ghi_chu: match.message, statusOrigin: 'local' };
        results.push({ id: row.id, state: match.state, message: match.message });
      }
    }
    await check();
    await chrome.storage.local.set({ rowResults, submissions, progress: { status: 'done', version: chrome.runtime.getManifest().version, updatedAt: checkedAt,
      log: [`Đối chiếu ${rows.length} video với ${content.posts.length} bài đã đọc${scroll.atEnd ? ' (cuộn hết danh sách)' : ''}: ${results.filter(result => result.state === 'matched').length} khớp.`,
        ...results.map((result, index) => `${rows[index].tieu_de}: ${result.message}`)] } });
    return { results };
  } catch (error) {
    await chrome.storage.local.set({ progress: { status: token.cancelled ? 'stopped' : 'error', version: chrome.runtime.getManifest().version,
      updatedAt: new Date().toISOString(), log: [error.message] } });
    throw error;
  } finally {
    token.detaching = true;
    await driver.close();
    token.detaching = false;
  }
}

/* Read TikTok Studio's post list (scheduled + published) in a temporary tab, read-only.
   The tab is shown briefly because hidden tabs do not render the virtualized table. */
async function readPostList(request) {
  if (running) throw new Error("Đang có thao tác chạy. Chờ xong rồi cập nhật.");
  const token = { cancelled: false, reading: true };
  running = token;
  let tabId, previous;
  try {
    const own = request.windowId ? await chrome.windows.get(request.windowId).catch(() => null) : null;
    const win = own?.type === "normal" ? own : await chrome.windows.getLastFocused({ windowTypes: ["normal"] }).catch(() => null);
    [previous] = win ? await chrome.tabs.query({ active: true, windowId: win.id }) : [];
    tabId = (await chrome.tabs.create({ url: "about:blank", active: true, ...(win ? { windowId: win.id } : {}) })).id;
    await chrome.tabs.update(tabId, { url: TIKTOK_CONTENT_URL });
    const read = async (action, data = {}) => {
      const tab = await chrome.tabs.get(tabId);
      if (!isTikTok(tab.url)) return null;
      if (action !== "postProbe" && !/^\/tiktokstudio\/content\/?$/.test(new URL(tab.url).pathname)) {
        if (tab.status === "complete" && /login/.test(tab.url)) throw new Error("TikTok chưa đăng nhập trong profile này.");
        return null;
      }
      try {
        const [frame] = await chrome.scripting.executeScript({ target: { tabId }, func: pageTask, args: [action, data] });
        return frame?.result ?? null;
      } catch { return null; } // The SPA can replace the document between polls.
    };
    const targets = (request.targets || []).map(item => ({ title: postTitle(item.title), episode: item.episode ?? postEpisode(item.title),
      date: /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(item.date || '') ? item.date : '' }));
    const found = new Map();
    let total = null, complete = false, first = 0, idle = 0;
    const trace = [];
    const todayKey = new Date(Date.now() - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
    const end = Date.now() + 30_000;
    try {
      // Wait for the first rows; an account without posts shows an empty table for a while.
      while (Date.now() < end) {
        const content = await read("postList");
        if (content?.ready) {
          // "Bài đăng 0" next to a filled table is a stale badge, not the count: 0 never counts as known.
          total = content.total || total;
          for (const post of content.posts) found.set(post.id, post);
          if (found.size || (first && Date.now() - first > 4000)) break;
          first ||= Date.now();
        }
        await sleep(700);
      }
      if (!first && !found.size) {
        const page = (await chrome.tabs.get(tabId).catch(() => null))?.url || "";
        throw new Error(`Không đọc được danh sách Bài đăng trên TikTok Studio sau 30 giây (trang đang mở: ${page.split("?")[0] || "không rõ"}).`);
      }
      // Scroll only as far as needed: stop once every target is found or the list is older than it. The list
      // is sorted by date, so a target with a planned time is settled once a post from an earlier day was read;
      // since 11/12/2026 schedules fill earlier free slots, so a higher episode can sit below lower ones and
      // the episode-number shortcut only applies to rows without a planned time.
      for (let round = 0; round < 60 && !complete; round++) {
        const numbers = [...found.values()].map(post => postEpisode(post.caption)).filter(value => value !== null);
        const oldest = numbers.length ? Math.min(...numbers) : null;
        const dates = [...found.values()].map(post => postInfo(post).date).filter(Boolean);
        const oldestDay = dates.length ? dates.reduce((a, b) => a < b ? a : b).slice(0, 10) : '';
        const titles = new Set([...found.values()].map(post => postTitle(post.caption)));
        // 11/12/2026 (user): Cập nhật only needs the scheduled part of the list. Posts are newest first, so a
        // planned row is settled once a post from an earlier day, or from before today, was read; a row whose
        // time already passed is left to its receipt instead of scrolling through the published posts.
        const settled = item => titles.has(item.title) || (item.date
          ? oldestDay !== '' && (oldestDay < item.date.slice(0, 10) || oldestDay < todayKey)
          : item.episode !== null && oldest !== null && oldest < item.episode);
        if (targets.every(settled)) break;
        if (total !== null && found.size >= total) { complete = true; break; }
        const step = await read("contentScroll");
        // TikTok fetches the next rows from its API after the scroll; give it time before calling the end.
        await sleep(1300);
        const before = found.size;
        for (const post of (await read("postList"))?.posts || []) found.set(post.id, post);
        idle = found.size > before ? 0 : idle + 1;
        trace.push({ round, moved: !!step?.moved, atEnd: !!step?.atEnd, rows: step?.rows ?? null, boxes: step?.boxes ?? null, found: found.size });
        // The end of the scroll with three quiet rounds is the whole list, whatever the heading's badge says.
        if (step?.atEnd && idle >= 3) { complete = true; break; }
        else if (!step?.moved && idle >= 3) break;
      }
    } catch (error) {
      // Keep what the page looked like so a changed TikTok layout can be diagnosed later.
      await chrome.storage.local.set({ lastPostRead: { at: new Date().toISOString(), version: chrome.runtime.getManifest().version,
        ok: false, error: error.message, found: found.size, trace: trace.slice(-12), tabUrl: (await chrome.tabs.get(tabId).catch(() => null))?.url,
        probe: await read("postProbe").catch(() => null) } });
      throw error;
    }
    // "Bài đăng 141" with 7 rows read means the table never loaded the rest: older episodes stay unjudged.
    if (total && found.size >= total) complete = true;
    const posts = [...found.values()];
    await chrome.storage.local.set({ lastPostRead: { at: new Date().toISOString(), version: chrome.runtime.getManifest().version,
      ok: true, found: posts.length, total, complete, trace: trace.slice(-12), sample: posts.slice(0, 3),
      probe: posts.length && complete ? null : await read("postProbe") } });
    return { list: { posts, total, complete, readAt: new Date().toISOString() } };
  } finally {
    if (tabId !== undefined) {
      const tab = await chrome.tabs.get(tabId).catch(() => null);
      await chrome.tabs.remove(tabId).catch(() => {});
      if (tab?.active && previous?.id !== undefined) await chrome.tabs.update(previous.id, { active: true }).catch(() => {});
    }
    if (running === token) running = null;
  }
}

async function runQueue(request) {
  if (running) throw new Error("Dang co thao tac chay. Dung hoac cho hoan tat.");
  const token = { tabId: Number(request.tabId), cancelled: false };
  running = token;
  try {
    if (request.type === 'checkPosts') return await checkContentList(request, token);
    const rows = request.rows || [request.row];
    if (!rows.length || rows.length > 1 && (!request.publish || request.type !== "prepare")) throw new Error("Chay nhieu video can bat Bam Dang / Len lich va dung Nap & dien.");
    if (request.type !== "inspect") for (const row of rows) validateJob(row, request.schedule);
    if (request.publish && rows.some(row => !String(row.tieu_de || "").trim())) {
      throw new Error("Có video chưa có tiêu đề. Nhập tiêu đề trước khi bật Bấm Đăng / Lên lịch.");
    }
    if (request.publish) {
      const { submissions = {} } = await chrome.storage.local.get("submissions");
      const keys = rows.map(row => episodeKey(row.video) || row.video.toLowerCase());
      if (new Set(keys).size !== keys.length) throw new Error("Hang doi co nhieu ban cua cung mot tap. Chi chon mot ban moi tap.");
      const approvals = request.repostReceipts || {};
      // Approval is scoped to selected videos and the exact receipts shown in the confirmation.
      if (Object.entries(approvals).some(([key, receipt]) => !keys.includes(key) || !submissions[key] || !sameReceipt(submissions[key], receipt))) throw new Error('Bien nhan da thay doi hoac khong thuoc video da chon. Xac nhan lai yeu cau dang lai.');
      if (keys.some((key, index) => submissions[key] && !Object.hasOwn(approvals, key) && !(rows.length === 1 && canResumeConfirmation(submissions[key], { ...request, row: rows[index] })))) throw new Error("Hang doi co video da bam Dang / Len lich. Kiem tra TikTok; chon Cho phep dang lai va xac nhan neu muon dang them lan nua.");
    }
    // A video that fails is written to its own row and the queue moves on (the upload page is reloaded for the
    // next one); it stops only when the page may already hold a submission, when the tab or page itself is the
    // problem, or when three videos in a row fail the same step after their upload (a layout change: every
    // further upload would fail the same way). 10/12/2026: raised from two to three on the user's request that
    // a failed episode be skipped and the next one posted.
    const queued = rows.length > 1;
    const failed = [], completed = [];
    const title = row => row.tieu_de || row.thu_muc?.split(/[\\/]/).at(-1) || row.video;
    const shape = message => String(message || "").replace(/\d+/g, "#");
    const lines = () => failed.map(item => ` - ${item.title}: ${item.message.split("\n")[0]}`);
    // The queue outcome is stored once more without a row id, so the panel shows the whole picture.
    const summarize = (status, head) => chrome.storage.local.set({ progress: { status, version: chrome.runtime.getManifest().version,
      updatedAt: new Date().toISOString(), queue: { completed: completed.length, failed: failed.length }, failed, log: [head, ...lines()] } });
    let result, previous = null, sameStep = 0;
    for (const [index, row] of rows.entries()) {
      if (token.cancelled) throw new Error("Da dung hang doi.");
      try {
        result = await run({ ...request, row, freshUpload: index > 0, queued }, token);
        completed.push(row); previous = null; sameStep = 0;
      } catch (error) {
        if (!queued || token.cancelled) throw error;
        const entry = { id: row.id, title: title(row), message: error.message, stage: error.stage };
        failed.push(entry);
        const stop = async reason => {
          const head = `Hàng đợi dừng: ${completed.length} video đã chạy, ${failed.length} video lỗi, ${rows.length - index - 1} video chưa chạy. ${reason}`;
          await summarize("error", head);
          throw new Error([head, ...lines()].join("\n"));
        };
        if (error.fatal) await stop("Lỗi ở tab / trang TikTok, không thuộc riêng video này.");
        if (error.committed) await stop("Đã bấm Đăng / Lên lịch mà chưa rõ kết quả; video có thể đã được đăng. Kiểm tra TikTok trước khi chạy tiếp.");
        sameStep = previous && !["Kiểm tra dữ liệu", "Nạp video"].includes(error.stage) && shape(previous.message) === shape(error.message) ? sameStep + 1 : 1;
        if (sameStep >= 3) await stop("Ba video liên tiếp lỗi ở cùng bước; có thể TikTok đổi giao diện. Xuất chẩn đoán lỗi để sửa.");
        previous = entry;
      }
    }
    if (queued && failed.length) {
      const head = completed.length
        ? `Hàng đợi xong: ${completed.length} video đã chạy, bỏ qua ${failed.length} video lỗi (dòng đỏ trong bảng):`
        : `Hàng đợi xong: cả ${failed.length} video đều lỗi, chưa video nào được đăng:`;
      await summarize(completed.length ? "done" : "error", head);
      if (!completed.length) throw new Error([head, ...lines()].join("\n"));
    }
    return queued ? { ...result, queue: { completed: completed.length, failed } } : result;
  } finally { if (running === token) running = null; }
}

chrome.runtime.onMessage.addListener((request, sender, respond) => {
  if (sender.id !== chrome.runtime.id || sender.url !== dashboard) return false;
  if (request.type === "stop") {
    if (running) running.cancelled = true;
    respond({ ok: true }); return false;
  }
  // `build` is the stamp of the code this worker actually runs; the panel compares it with the one on disk.
  if (request.type === "status") { respond({ ok: true, running: !!running && !running.reading, build: BUILD }); return false; }
  if (request.type === "readPosts") {
    readPostList(request).then(result => respond({ ok: true, ...result }), error => respond({ ok: false, error: error.message }));
    return true;
  }
  if (!["prepare", "fill", "inspect", "checkPosts"].includes(request.type)) return false;
  runQueue(request).then(result => respond({ ok: true, ...result }), error => respond({ ok: false, error: error.message }));
  return true;
});
