import { importQueue, isTikTok, episodeKey, rowKey, mergeScan, pruneMissingFolders, syncStatuses, videoKind, switchVariants, statusGroup, queueSkipReason, dropPosted, formatDuration, videoDuration, NO_VIDEO, TIKTOK_UPLOAD_URL, TIKTOK_MAX_SECONDS, BUILD } from "./model.js";
import { syncSchedule, episodeNumber, slotsForCount } from "./schedule.js";
import { applyPostList, postAnchors } from "./posts.js";

const $ = id => document.getElementById(id);
const version = chrome.runtime.getManifest().version;
$("build-version").textContent = "v" + version;
// This page and the manifest are read from disk each time they open; the background worker keeps the
// scripts Chrome cached at the last extension reload. A worker without `build`, or with another one,
// is running old code: every run would use it, whatever version the header shows.
const checkBuild = status => {
  const stale = status?.build !== BUILD;
  $("stale-build").hidden = !stale;
  if (stale) $("stale-build-text").textContent = `Chrome đang chạy code CŨ của tiện ích (bản nền: ${status?.build || "trước 10/12/2026"}; trên đĩa: ${BUILD}). `
    + "Mọi lần chạy đều dùng code cũ dù số phiên bản ở trên đã mới. Mở chrome://extensions, bấm Tải lại ở OmniVoice TikTok rồi mở lại bảng này.";
  return stale;
};
$("open-extensions").addEventListener("click", () => chrome.tabs.create({ url: `chrome://extensions/?id=${chrome.runtime.id}` }));
const icons = () => globalThis.lucide?.createIcons();
const compact = matchMedia("(max-width: 700px)");
const adaptPanel = () => { $("scan-source").open = !compact.matches; };
compact.addEventListener("change", adaptPanel); adaptPanel();
const names = { cho: "Chờ", review: "Chờ kiểm tra", done: "Đã xử lý", error: "Lỗi", stopped: "Đã dừng", running: "Đang chạy", [NO_VIDEO]: "Chưa có video", "đã lên lịch": "Đã lên lịch", "đã đăng": "Đã đăng" };
const NATIVE_HOST = "com.omnivoice.gptcode_scanner";
let rows = [], selected = "", busy = false, selectors = {};
let checkedIds = [];
let scanBusy = false, variantBusy = false, initialized = false, ignoredFolders = [];
let scheduleSource = null, tiktokList = null;
// Full by default (10/12/2026: a Full file over an hour is skipped, no swap to the half video).
// `slots`: "json" keeps khung_gio from danh_sach.json; "2" | "3" | "5" | "7" spreads that many daily slots over 08:00–22:00.
let scanSettings = { auto: true, kind: "dai", hashtags: "#truyenaudio #truyenfull #audio #fyp", kindByUser: false, slots: "json" };
const slotRadio = () => document.querySelector('input[name="slot-count"]:checked')?.value || "json";
const showSlotRadio = () => { for (const input of document.querySelectorAll('input[name="slot-count"]')) input.checked = input.value === String(scanSettings.slots || "json"); };
let saveChain = Promise.resolve();
// Rows left out of the last publish queue (no video, already on TikTok); shown above every log update of that run.
let queueNote = "";
// The side panel and the separate window are two pages over one storage; each save is
// stamped so a page can tell its own writes from the other page's.
const viewId = crypto.randomUUID();
let saveCount = 0, pendingAdopt = false;
const persist = () => {
  const snapshot = structuredClone({ rows, selected, checkedIds, selectors, scanSettings, ignoredFolders, scheduleSource, rowsStamp: `${viewId}:${++saveCount}` });
  saveChain = saveChain.catch(() => {}).then(() => chrome.storage.local.set(snapshot));
  saveChain.catch(showError);
  return saveChain;
};
function showError(error) {
  const message = error.message || String(error);
  $("log").textContent = message;
  $("operation-error").textContent = message;
  $("operation-error").hidden = false;
}
function download(value, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
function setBusy(value) {
  busy = value;
  const locked = value || variantBusy;
  for (const id of ["import", "add", "inspect", "tab", "schedule", "publish", "select-all", "clear-selection"]) $(id).disabled = locked;
  $("repost").disabled = locked || !$("publish").checked;
  for (const id of ["import", "add"]) $(id).disabled = locked || scanBusy;
  // Scripts still waiting for their video (or holding a file over 60 minutes) stay selectable
  // (variants, review) but never enter a run.
  const checked = rows.filter(row => checkedIds.includes(row.id));
  const runnable = checked.filter(row => !queueSkipReason(row, { repost: true }));
  // The reason names the panel's own list: TikTok's "Chọn video" box is not what is missing.
  const reason = value ? "Đang xử lý video" : variantBusy ? "Đang đổi phiên bản video"
    : checkedIds.length === 0 ? (rows.length ? "Chưa tích chọn video nào trong danh sách bên dưới: tích ô vuông đầu dòng video cần đăng rồi bấm Nạp & điền."
      : "Danh sách trống: bấm Cập nhật kịch bản hoặc Thêm dòng trước.")
    : !runnable.length ? (checked.length === 1 && checked[0].video ? queueSkipReason(checked[0], { repost: true }) : "Dòng đã chọn chưa có video; dựng video xong bấm Cập nhật kịch bản")
    : checkedIds.length > 1 && !$("publish").checked ? `Đang chọn ${checkedIds.length} video; bật Bấm Đăng / Lên lịch để chạy hàng đợi` : "";
  for (const id of ["prepare", "fill"]) { $(id).disabled = !!reason; $(id).title = reason; }
  $("action-state").classList.toggle("blocked", !!reason);
  $("fill").disabled ||= checkedIds.length !== 1;
  if (!reason && checkedIds.length !== 1) $("fill").title = `Điền tiếp chỉ làm một video (đang tích ${checkedIds.length} dòng): bỏ tích còn một dòng, hoặc dùng Nạp & điền với Bấm Đăng / Lên lịch để chạy hàng đợi.`;
  $("check-posts").disabled = locked || !checkedIds.length;
  const tooLong = checked.filter(row => videoDuration(row) > TIKTOK_MAX_SECONDS).length;
  const skipped = checked.length - runnable.length - tooLong;
  // Rows TikTok already lists run only with "Cho phép đăng lại"; otherwise the queue skips them.
  const posted = runnable.filter(row => queueSkipReason(row, { repost: $("repost").checked })).length;
  const skippedText = [posted ? `${posted} đã đăng / lên lịch` : "", skipped ? `${skipped} chưa có video` : "", tooLong ? `${tooLong} quá 60 phút` : ""].filter(Boolean).join(", ");
  $("action-state").textContent = reason || (checkedIds.length > 1
    ? `Sẵn sàng chạy ${runnable.length - posted} video` + (skippedText ? ` · bỏ qua ${skippedText}` : "")
    : `Sẵn sàng: ${rows.find(row => row.id === checkedIds[0])?.tieu_de || "video đã chọn"}`);
  for (const id of ["reviewed", "variant-half", "variant-full", "variant-short"]) $(id).disabled = value || scanBusy || checkedIds.length === 0;
  $("stop").disabled = !value;
  for (const id of ["update", "scan", "scan-kind", "scan-hashtags", "auto-scan"]) $(id).disabled = value || scanBusy;
  for (const el of document.querySelectorAll("#rows input, #rows textarea, #rows button, #rows select")) el.disabled = locked || (scanBusy && el.type !== "checkbox");
  for (const el of document.querySelectorAll("#selectors input")) el.disabled = locked;
}
function visibleRows() {
  const query = $("search").value.trim().toLocaleLowerCase("vi");
  const filter = $("status-filter").value;
  return rows.filter(row => (!query || [row.tieu_de, row.hashtag, row.video].join(" ").toLocaleLowerCase("vi").includes(query)) &&
    (filter === "all" || statusGroup(row) === filter));
}
function render() {
  checkedIds = [...new Set(checkedIds)].filter(id => rows.some(row => row.id === id));
  selected = checkedIds[0] || "";
  $("rows").replaceChildren();
  const visible = visibleRows();
  for (const row of visible) {
    const tr = document.createElement("tr");
    tr.dataset.id = row.id;
    tr.classList.toggle("selected", checkedIds.includes(row.id));
    const cell = () => { const td = document.createElement("td"); tr.append(td); return td; };
    const check = document.createElement("input"); check.type = "checkbox";
    check.setAttribute("aria-label", "Chọn " + (row.tieu_de || "video")); check.checked = checkedIds.includes(row.id);
    check.addEventListener("change", () => { checkedIds = check.checked ? [...new Set([...checkedIds, row.id])] : checkedIds.filter(id => id !== row.id); render(); persist(); }); cell().append(check);
    const field = (key, type = "text", multiline = false) => {
      const el = document.createElement(multiline ? "textarea" : "input");
      if (!multiline) el.type = type;
      el.value = row[key]; el.setAttribute("aria-label", { tieu_de: "Tiêu đề", hashtag: "Hashtag", video: "Đường dẫn video", gio_dang: "Giờ đăng" }[key]);
      if (type === "datetime-local") el.step = "300";
      el.addEventListener("input", () => {
        row[key] = el.value;
        if (key === "gio_dang") row.scheduleKind = "manual";
        if (key === "video") row.variantChoice = "manual";
        persist();
      });
      if (key === "gio_dang") el.addEventListener("change", () => { updateSchedule(); persist(); render(); });
      return el;
    };
    const episode = document.createElement("span"); episode.className = "episode";
    episode.textContent = episodeNumber(row) !== null ? `TẬP ${episodeNumber(row)}` : "VIDEO";
    const title = field("tieu_de", "text", true);
    // New scripts have no youtube_upload.json yet; show which folder the row is.
    if (row.thu_muc) title.placeholder = row.thu_muc.split(/[\\/]/).at(-1);
    cell().append(episode, title, field("hashtag"));
    const variant = document.createElement("select"); variant.className = "video-select"; variant.setAttribute("aria-label", "Phiên bản video");
    const kind = videoKind(row);
    for (const [value, title] of [["dai", "Full"], ["nua", "Nửa video"], ["ngan", "Short"]]) {
      // Each option shows its length; a file over 60 minutes is named but cannot be chosen.
      const seconds = row.thoi_luong?.[value], tooLong = seconds > TIKTOK_MAX_SECONDS;
      const detail = Number.isFinite(seconds) ? ` (${formatDuration(seconds)}${tooLong ? " · quá 60 phút" : ""})`
        : Object.keys(row.variants || {}).length && !row.variants[value] ? " (chưa có)" : "";
      const option = new Option(title + detail, value);
      option.disabled = tooLong && kind !== value;
      variant.add(option);
    }
    if (!kind) variant.add(new Option(row.video ? "File tùy chọn" : "Chưa có video", ""));
    variant.value = kind;
    variant.addEventListener("change", () => changeVariant(variant.value, [row.id]).catch(showError));
    const details = document.createElement("details"); details.className = "file-detail";
    const filename = document.createElement("summary"); filename.textContent = row.video.split(/[\\/]/).at(-1) || "Đường dẫn video"; filename.title = row.video;
    const path = field("video", "text", true); path.className = "path"; details.append(filename, path);
    cell().append(variant, details);
    cell().append(field("gio_dang", "datetime-local"));
    const group = statusGroup(row);
    const status = document.createElement("span"); status.className = "status " + group;
    const statusIcon = document.createElement("i"); statusIcon.dataset.lucide = ({ error: "circle-alert", done: row.trang_thai === "đã lên lịch" ? "calendar-check" : "circle-check", running: "loader-circle", scheduled: "calendar-clock", review: "eye", waiting: "clock-3", novideo: "file-x" })[group];
    status.append(statusIcon, document.createTextNode(names[row.trang_thai] || row.trang_thai)); status.title = row.ghi_chu;
    const source = document.createElement("span"); source.className = "status-source"; source.textContent = ({ json: "JSON cũ", local: "Extension", receipt: "Biên nhận", tiktok: "TikTok" })[row.statusOrigin] || "";
    const statusCell = cell(); statusCell.append(status, source);
    if ((group === "error" || (row.statusOrigin === "tiktok" && group === "review")) && row.ghi_chu) {
      const note = document.createElement("div"); note.className = "status-note"; note.textContent = row.ghi_chu;
      statusCell.append(note);
    }
    const remove = document.createElement("button"); remove.title = "Xóa dòng"; remove.setAttribute("aria-label", "Xóa dòng");
    const icon = document.createElement("i"); icon.dataset.lucide = "trash-2"; remove.append(icon);
    remove.addEventListener("click", () => {
      // Hidden from automatic scans only; Cập nhật kịch bản brings it back.
      const key = rowKey(row);
      if (key && !ignoredFolders.includes(key)) ignoredFolders.push(key);
      rows = rows.filter(item => item.id !== row.id);
      checkedIds = checkedIds.filter(id => id !== row.id);
      render(); persist();
    });
    cell().append(remove); $("rows").append(tr);
  }
  $("empty").hidden = visible.length > 0; $("empty").textContent = rows.length ? "Không có video phù hợp" : "Chưa có video";
  $("count").textContent = visible.length === rows.length ? `${rows.length} video` : `${visible.length} / ${rows.length} video`;
  $("total-count").textContent = rows.length;
  $("scheduled-count").textContent = rows.filter(row => row.gio_dang).length;
  $("done-count").textContent = rows.filter(row => statusGroup(row) === "done").length;
  $("attention-count").textContent = rows.filter(row => ["error", "review"].includes(statusGroup(row))).length;
  const hidden = checkedIds.filter(id => !visible.some(row => row.id === id)).length;
  $("selection-count").textContent = `${checkedIds.length} đã chọn` + (hidden ? ` (${hidden} đang ẩn)` : "");
  $("select-all").checked = visible.length > 0 && visible.every(row => checkedIds.includes(row.id));
  $("select-all").indeterminate = !$("select-all").checked && visible.some(row => checkedIds.includes(row.id));
  icons(); setBusy(busy);
}
const STUDIO_PATH = /\/(tiktokstudio\/(upload|content)|creator-center\/upload)\/?$/;
// TikTok tabs that are open but not on the upload / content page: named in the error so the user knows where to go.
let otherTikTokTabs = [];
async function refreshTabs() {
  const previous = $("tab").value;
  const tiktok = (await chrome.tabs.query({})).filter(tab => isTikTok(tab.url));
  const tabs = tiktok.filter(tab => STUDIO_PATH.test(new URL(tab.url).pathname));
  otherTikTokTabs = tiktok.filter(tab => !tabs.includes(tab));
  $("tab").replaceChildren();
  for (const tab of tabs) $("tab").add(new Option(`${tab.title} (#${tab.id})`, tab.id));
  if (tabs.some(tab => String(tab.id) === previous)) $("tab").value = previous;
  $("connection-status").textContent = tabs.length ? tabs.length + " tab Studio" : otherTikTokTabs.length ? "Tab TikTok chưa ở trang Tải lên / Nội dung" : "Chưa có tab Studio";
  return tabs;
}
// Opening or navigating a TikTok tab after the panel is up must fill the box without pressing refresh.
let tabRefreshTimer = 0;
function scheduleTabRefresh() { clearTimeout(tabRefreshTimer); tabRefreshTimer = setTimeout(() => refreshTabs().catch(() => {}), 300); }
chrome.tabs.onUpdated.addListener((id, info) => { if (info.url || info.status === "complete" || info.title) scheduleTabRefresh(); });
chrome.tabs.onRemoved.addListener(scheduleTabRefresh);
function noStudioTabMessage(type) {
  const where = type === "checkPosts" ? "trang Nội dung (tiktok.com/tiktokstudio/content)" : "trang Tải lên hoặc Nội dung của TikTok Studio";
  const open = otherTikTokTabs.length ? `Có ${otherTikTokTabs.length} tab TikTok nhưng đang ở trang khác (${otherTikTokTabs.map(tab => new URL(tab.url).pathname).join(", ")}). ` : "";
  return `Chưa thấy ${where} trong profile này. ${open}Bấm «Mở Studio» ở đầu bảng (hoặc chuyển tab TikTok sang trang đó) rồi chạy lại.`;
}
function progress(value, restored = false) {
  if (!value) return;
  const history = restored ? `Lần chạy trước · bản ${value.version || "không rõ"}` : "";
  // A queue summary (no row id) lists every skipped video; a single failure shows its last line.
  const failed = value.failed || [];
  const alert = value.status === "error" || failed.length ? [history, ...(value.queue ? value.log : [value.log.at(-1)])].filter(Boolean).join("\n") : "";
  $("operation-error").hidden = !alert;
  $("operation-error").textContent = alert;
  $("state").textContent = (restored ? "Lần chạy trước: " : "") + (names[value.status] || value.status) + (failed.length ? ` · bỏ qua ${failed.length} video lỗi` : "");
  $("log").textContent = [history, restored ? "" : queueNote, ...value.log].filter(Boolean).join("\n");
  $("log").scrollTop = $("log").scrollHeight;
  const row = rows.find(item => item.id === value.rowId);
  if (row) { row.trang_thai = value.status; row.ghi_chu = value.log.at(-1) || ""; row.statusOrigin = "local"; persist(); render(); }
}
async function execute(type) {
  if (busy || variantBusy) return;
  // The box may be stale (tab opened after the panel): look again before refusing.
  if (!$("tab").value) await refreshTabs();
  if (!$("tab").value) throw new Error(noStudioTabMessage(type));
  if (!["inspect", "checkPosts"].includes(type) && checkedIds.length !== 1 && !(type === "prepare" && $("publish").checked && checkedIds.length)) throw new Error("Chạy nhiều video cần bật Bấm Đăng / Lên lịch.");
  // 18/12/2026: read the folders again right before uploading (auto scan may be off): facebook.mp4
  // is renamed "[Full] …" after the YouTube upload, and a row scanned before its vertical video
  // was rendered may still hold YOUTUBE.mp4. Deleted rows stay deleted (not a manual scan).
  if (["prepare", "fill"].includes(type)) {
    await scan(false, false, true);
    if (!checkedIds.length) throw new Error("Dòng đang chọn không còn trong danh sách sau khi quét lại thư mục. Tích chọn lại video cần đăng.");
  }
  const row = rows.find(item => item.id === checkedIds[0]);
  if (type !== "inspect" && !row) throw new Error("Chọn một video.");
  setBusy(true);
  $("operation-error").hidden = true;
  $("operation-error").textContent = "";
  $("state").textContent = "Đang bắt đầu";
  $("log").textContent = `${new Date().toLocaleTimeString("vi-VN")}  Bắt đầu thao tác · v${version}`;
  queueNote = "";
  try {
    await persist();
    const request = structuredClone({ type, tabId: Number($("tab").value), row,
      rows: ["prepare", "checkPosts"].includes(type) ? rows.filter(item => checkedIds.includes(item.id)) : undefined,
      publish: !["inspect", "checkPosts"].includes(type) && $("publish").checked, schedule: $("schedule").checked, selectors });
    if (request.publish && request.rows) {
      // One script without its video (or a row TikTok already lists) must not stop the other videos.
      const { submissions = {} } = await chrome.storage.local.get("submissions");
      const skipped = [];
      request.rows = request.rows.filter(item => {
        const reason = queueSkipReason(item, { repost: $("repost").checked, submissions });
        if (reason) skipped.push(`${item.tieu_de || item.thu_muc?.split(/[\\/]/).at(-1) || item.video || "(dòng trống)"}: ${reason}`);
        return !reason;
      });
      if (!request.rows.length) {
        // Everything selected is already posted, scheduled or still without its video: nothing goes to TikTok.
        queueNote = `Bỏ qua ${skipped.length} dòng, không còn video để chạy:\n` + skipped.join("\n");
        $("state").textContent = "Không có video để chạy";
        $("log").textContent += "\n" + queueNote;
        return;
      }
      request.row = request.rows[0];
      if (skipped.length) {
        queueNote = `Bỏ qua ${skipped.length} dòng, chạy ${request.rows.length} video:\n` + skipped.join("\n");
        $("log").textContent += "\n" + queueNote;
      }
    }
    if (request.publish && $("repost").checked) {
      $("repost").checked = false;
      const { submissions = {} } = await chrome.storage.local.get("submissions");
      const selectedRows = request.rows || [request.row];
      const existing = selectedRows.filter(item => submissions[episodeKey(item.video) || item.video.toLowerCase()]);
      if (existing.length) {
        const details = existing.map(item => `${item.tieu_de || item.video}\n${item.video}\nLịch mới: ${request.schedule ? item.gio_dang.replace("T", " ") : "Đăng ngay"}`).join("\n\n");
        if (!confirm(`Đăng lại ${existing.length} video đã từng bấm Đăng / Lên lịch?\n\n${details}\n\nVideo có thể đã được đăng hoặc lên lịch. Tiếp tục có thể tạo bài trùng. Biên nhận cũ vẫn được giữ.`)) {
          $("state").textContent = "Đã hủy"; $("log").textContent = "Đã hủy yêu cầu đăng lại. Chưa thao tác trên TikTok.";
          return;
        }
        request.repostReceipts = Object.fromEntries(existing.map(item => {
          const key = episodeKey(item.video) || item.video.toLowerCase();
          return [key, submissions[key]];
        }));
      }
    }
    const response = await chrome.runtime.sendMessage(request);
    if (!response?.ok) throw new Error(response?.error || "Mất kết nối extension.");
    if (response.diagnostic) download(response.diagnostic, "tiktok-dom.json");
  } finally { setBusy(false); }
}
function updateSchedule() {
  const result = syncSchedule(rows, scheduleSource, new Date(), postAnchors(tiktokList), slotsForCount(scanSettings.slots));
  $("schedule-status").textContent = result.slots
    ? `Khung giờ: ${result.slots}${result.slotsFrom === "panel" ? ` (${scanSettings.slots} khung chọn trên bảng)` : ""} · xếp bù chỗ trống từ hôm nay${result.anchor ? ` · Mốc cuối: ${result.anchor.replace("T", " ")} (${result.anchorFrom === "tiktok" ? "lịch trên TikTok" : "danh_sach.json"})` : ""}`
    : (result.notes[0] || "Chưa đọc lịch từ danh_sach.json.");
  if (result.slots && result.notes.length) $("schedule-status").textContent += " · " + result.notes.join("; ");
  return result;
}
// Chrome starts chay_quet.py itself once cai_bo_quet.bat registered it; no window to keep open.
function nativeScan(request) {
  return new Promise((resolve, reject) => {
    if (!chrome.runtime.sendNativeMessage) { reject(new Error("Chrome không hỗ trợ native messaging.")); return; }
    const timer = setTimeout(() => reject(new Error("Bộ quét không trả lời sau 20 giây.")), 20_000);
    chrome.runtime.sendNativeMessage(NATIVE_HOST, request, response => {
      clearTimeout(timer);
      const error = chrome.runtime.lastError;
      if (error) reject(new Error(error.message)); else resolve(response);
    });
  });
}
async function fetchScan(kind) {
  let nativeError;
  try {
    const data = await nativeScan({ kind, hashtags: scanSettings.hashtags });
    if (!data?.ok) throw Object.assign(new Error(data?.error || "Không quét được thư mục."), { fromScanner: true });
    return data;
  } catch (error) {
    if (error.fromScanner) throw error;
    nativeError = error.message;
  }
  // Older setups keep chay_quet.py running on port 8771.
  const params = new URLSearchParams({ kind, hashtags: scanSettings.hashtags });
  let response;
  try {
    response = await fetch(`http://127.0.0.1:8771/api/scan?${params}`, {
      headers: { "X-Omni": "gptcode-scanner" }, signal: AbortSignal.timeout(15_000), cache: "no-store",
    });
  } catch {
    throw new Error(`Chưa chạy được bộ quét. Bấm đúp gptcode\\cai_bo_quet.bat một lần, Reload extension rồi bấm lại. (${nativeError})`);
  }
  const data = await response.json();
  if (!response.ok || !data.ok) throw new Error(data.error || "Không quét được thư mục.");
  return data;
}
async function readTikTokPosts() {
  const windowId = (await chrome.windows.getCurrent().catch(() => null))?.id;
  // `date`: the planned time tells the reader how far down TikTok's date-sorted list the post can be.
  const targets = rows.map(row => ({ title: row.tieu_de, episode: episodeNumber(row), date: row.gio_dang || "" })).filter(item => item.title.trim());
  const response = await chrome.runtime.sendMessage({ type: "readPosts", windowId, targets });
  if (!response?.ok) throw new Error(response?.error || "Mất kết nối extension.");
  return response.list;
}
// Judgements from TikTok replace older run results so reopening the panel does not revert them.
async function judgeRows(targets) {
  const judged = applyPostList(targets, tiktokList);
  const { rowResults = {}, submissions = {} } = await chrome.storage.local.get(["rowResults", "submissions"]);
  const update = {};
  if (judged.changedIds.some(id => rowResults[id])) {
    for (const id of judged.changedIds) delete rowResults[id];
    update.rowResults = rowResults;
  }
  // A title TikTok lists settles a click whose result was never read; the receipt still blocks a repeat post.
  for (const row of targets) {
    if (row.statusOrigin !== "tiktok" || !row.postEvidence || !row.video) continue;
    const key = episodeKey(row.video) || row.video.toLowerCase();
    const receipt = submissions[key];
    if (!receipt || receipt.state === "success") continue;
    submissions[key] = { ...receipt, state: "success", postEvidence: row.postEvidence };
    update.submissions = submissions;
  }
  // The list read may stop before an older episode (virtualized table, newest posts only).
  // A success receipt then keeps its verdict instead of the row dropping back to "chưa thấy".
  for (const row of targets) {
    const receipt = row.video && submissions[episodeKey(row.video) || row.video.toLowerCase()];
    if (judged.verdicts[row.id] !== "unknown" || receipt?.state !== "success" || statusGroup(row) === "done") continue;
    const scheduled = receipt.postEvidence ? receipt.postEvidence.kind === "scheduled" : receipt.schedule === true;
    row.trang_thai = scheduled ? "đã lên lịch" : "đã đăng";
    row.ghi_chu = `Biên nhận ${receipt.at ? new Date(receipt.at).toLocaleString("vi-VN") : "đã lưu"}: `
      + ([receipt.postEvidence?.stage, receipt.postEvidence?.url].filter(Boolean).join(" · ") || "đã bấm Đăng / Lên lịch") + " · TikTok chưa đọc tới tập này";
    row.statusOrigin = "receipt";
    if (!row.gio_dang && receipt.date) row.gio_dang = receipt.date;
    rowResults[row.id] = { trang_thai: row.trang_thai, ghi_chu: row.ghi_chu, statusOrigin: row.statusOrigin };
    update.rowResults = rowResults; judged.changedIds.push(row.id);
  }
  if (Object.keys(update).length) await chrome.storage.local.set(update);
  return judged;
}
async function changeVariant(kind, ids = checkedIds) {
  if (busy || scanBusy || !ids.length || !["dai", "nua", "ngan"].includes(kind)) return;
  scanBusy = true; variantBusy = true; setBusy(busy);
  try {
    const data = await fetchScan(kind);
    const result = switchVariants(rows, ids, kind, importQueue(data));
    await persist();
    const name = ({ dai: "full", nua: "nửa video", ngan: "short" })[kind];
    $("log").textContent = `Đã đổi ${result.changed} video sang bản ${name}.`;
    if (result.missing.length) $("log").textContent += `\nKhông có bản ${name}:\n` + result.missing.join("\n");
  } finally { scanBusy = false; variantBusy = false; render(); if (pendingAdopt) adoptSaved().catch(showError); }
}
/* manual: a button press, so rows deleted from the list come back (unless TikTok already has them).
   withTikTok: Cập nhật kịch bản, which also reads the scheduled/published posts on TikTok. */
async function scan(manual = false, withTikTok = false, beforeRun = false) {
  if (busy || scanBusy) return;
  if (!manual && !beforeRun && (!scanSettings.auto || document.activeElement?.closest("#rows, .scan-tools, #slot-count"))) return;
  scanBusy = true; setBusy(busy);
  $("scan-status").textContent = "Đang quét kịch_bản...";
  if (manual) $("update-status").textContent = $("scan-status").textContent;
  try {
    const data = await fetchScan(scanSettings.kind);
    // Do not mutate the queue if an upload started or the user began editing during fetch.
    if (busy || (!manual && !beforeRun && document.activeElement?.closest("#rows"))) {
      $("scan-status").textContent = "Chờ hoàn tất thao tác để cập nhật danh sách."; return;
    }
    const incoming = importQueue(data);
    const checkedBefore = [...checkedIds];
    const ignoredBefore = ignoredFolders;
    if (manual) ignoredFolders = [];
    const removed = pruneMissingFolders(rows, data);
    checkedIds = checkedIds.filter(id => rows.some(row => row.id === id));
    selected = checkedIds[0] || "";
    const known = new Set(rows.map(row => row.id));
    const result = mergeScan(rows, incoming, ignoredFolders);
    scheduleSource = data.schedule || null;
    const statusChanges = syncStatuses(rows, scheduleSource);
    let tiktokError = "";
    if (withTikTok) {
      await persist(); render();
      $("scan-status").textContent = $("update-status").textContent = "Đang đọc danh sách bài đã lên lịch / đã đăng trên TikTok (mở tạm một tab)...";
      try {
        tiktokList = await readTikTokPosts();
        await chrome.storage.local.set({ tiktokPosts: tiktokList });
      } catch (error) { tiktokError = error.message; }
      if (busy) { $("scan-status").textContent = "Chờ hoàn tất thao tác để cập nhật danh sách."; return; }
    }
    // A fresh read judges every row; an older cached list only labels rows added just now,
    // so it cannot undo a post the extension made after that list was read.
    const judged = await judgeRows(withTikTok && !tiktokError ? rows : rows.filter(row => !known.has(row.id)));
    // Episodes TikTok already has never come back onto the list, not even after Cập nhật kịch bản.
    const { submissions = {} } = await chrome.storage.local.get("submissions");
    const dropped = dropPosted(rows, known, submissions);
    const restored = manual ? ignoredBefore.filter(key => rows.some(row => !known.has(row.id) && rowKey(row) === key)).length : 0;
    const scheduling = updateSchedule();
    if (removed || result.added || result.updated || scheduling.changed || statusChanges || judged.changedIds.length || manual) { await persist(); render(); }
    $("scan-status").textContent = `${data.muc.length} kịch bản · thêm ${result.added - dropped} · cập nhật ${result.updated} · ${new Date().toLocaleTimeString("vi-VN")} · ${data.root}`;
    if (dropped) $("scan-status").textContent += ` · bỏ ${dropped} tập đã đăng`;
    if (restored) $("scan-status").textContent += ` · lấy lại ${restored} dòng đã xóa`;
    if (withTikTok && tiktokError) $("scan-status").textContent += ` · Chưa đối chiếu được TikTok: ${tiktokError}`;
    else if (withTikTok) {
      $("scan-status").textContent += ` · TikTok: đọc ${tiktokList.posts.length}${tiktokList.total ? "/" + tiktokList.total : ""} bài · đã lên lịch ${judged.scheduled} · đã đăng ${judged.published} · chưa đăng ${judged.waiting}`
        + (judged.review ? ` · cần xem ${judged.review}` : "") + (judged.unknown ? ` · ${judged.unknown} tập cũ chưa đọc tới` : "");
    } else if (tiktokList?.readAt) $("scan-status").textContent += ` · TikTok đọc lúc ${new Date(tiktokList.readAt).toLocaleString("vi-VN")}`;
    if (removed) $("scan-status").textContent += ` · bỏ ${removed} dòng có thư mục đã xóa`;
    // A checked row that the scan dropped leaves the buttons locked; say why instead of going quiet.
    const lostSelection = checkedBefore.filter(id => !rows.some(row => row.id === id)).length;
    if (lostSelection) $("scan-status").textContent += ` · ${lostSelection} dòng đang chọn không còn trong danh sách, tích chọn lại video cần đăng`;
    if (data.folders_complete === undefined) $("scan-status").textContent += " · Khởi động lại chay_quet.py để đồng bộ thư mục đã xóa";
    if (scheduling.restored || scheduling.assigned) $("scan-status").textContent += ` · lấy lại ${scheduling.restored} lịch · xếp mới ${scheduling.assigned} lịch`;
    if (data.ghi_chu?.length) $("scan-status").textContent += " · " + data.ghi_chu.join("; ");
  } catch (error) { $("scan-status").textContent = error.message; }
  finally {
    scanBusy = false; setBusy(busy);
    // The source panel is collapsed on narrow side panels; keep the button's result in view.
    if (manual) $("update-status").textContent = $("scan-status").textContent;
    if (pendingAdopt) adoptSaved().catch(showError);
  }
}
function on(id, fn) { $(id).addEventListener("click", () => Promise.resolve().then(fn).catch(showError)); }
on("update", () => scan(true, true));
on("scan", () => scan(true));
on("clear-selection", () => { checkedIds = []; render(); persist(); });
on("variant-half", () => changeVariant("nua"));
on("variant-full", () => changeVariant("dai"));
on("variant-short", () => changeVariant("ngan"));
$("search").addEventListener("input", render);
$("status-filter").addEventListener("change", render);
$("select-all").addEventListener("change", () => {
  const ids = visibleRows().map(row => row.id);
  checkedIds = $("select-all").checked ? [...new Set([...checkedIds, ...ids])] : checkedIds.filter(id => !ids.includes(id));
  render(); persist();
});
for (const id of ["scan-kind", "scan-hashtags", "auto-scan"]) {
  $(id).addEventListener("change", () => {
    scanSettings = { ...scanSettings, auto: $("auto-scan").checked, kind: $("scan-kind").value, hashtags: $("scan-hashtags").value.trim(),
      kindByUser: scanSettings.kindByUser || id === "scan-kind" };
    persist();
    if (scanSettings.auto || id === "scan-kind") scan(true);
  });
}
// Picking a slot count reflows every auto-scheduled video right away; posted rows and manual times stay.
for (const input of document.querySelectorAll('input[name="slot-count"]')) {
  input.addEventListener("change", () => {
    scanSettings = { ...scanSettings, slots: slotRadio() };
    updateSchedule(); render(); persist();
  });
}
on("refresh", refreshTabs);
$("publish").addEventListener("change", () => { if (!$("publish").checked) $("repost").checked = false; setBusy(busy); });
$("repost").addEventListener("change", () => setBusy(busy));
on("popout", () => chrome.windows.create({ url: chrome.runtime.getURL("dashboard.html"), type: "popup", width: 1080, height: 820 }));
on("last-diagnostic", async () => {
  const { lastDiagnostic } = await chrome.storage.local.get("lastDiagnostic");
  if (!lastDiagnostic) throw new Error("Chưa có chẩn đoán lỗi đã lưu.");
  download(lastDiagnostic, "tiktok-dom-error.json");
});
on("receipts", async () => download((await chrome.storage.local.get("submissions")).submissions || {}, "tiktok-bien-nhan.json"));
on("open", async () => { await chrome.tabs.create({ url: TIKTOK_UPLOAD_URL, active: false }); await refreshTabs(); });
on("import", () => $("json-file").click());
on("export", () => download({ muc: rows }, "danh_sach_extension.json"));
on("add", () => { const row = importQueue([{}])[0]; rows.push(row); checkedIds = [row.id]; $("search").value = ""; $("status-filter").value = "all"; render(); persist(); });
on("prepare", () => execute("prepare"));
on("fill", () => execute("fill"));
on("check-posts", () => execute("checkPosts"));
on("inspect", () => execute("inspect"));
on("stop", () => chrome.runtime.sendMessage({ type: "stop" }));
on("reviewed", async () => {
  const { rowResults = {} } = await chrome.storage.local.get("rowResults");
  for (const row of rows.filter(item => checkedIds.includes(item.id))) {
    row.trang_thai = "done"; row.ghi_chu = "Người dùng đánh dấu đã xử lý"; row.statusOrigin = "local";
    rowResults[row.id] = { trang_thai: row.trang_thai, ghi_chu: row.ghi_chu, statusOrigin: "local" };
  }
  await chrome.storage.local.set({ rowResults }); persist(); render();
});
$("json-file").addEventListener("change", async event => {
  try {
    const file = event.target.files[0]; if (!file) return;
    const data = JSON.parse(await file.text());
    const incoming = importQueue(data);
    const known = new Map(rows.filter(row => rowKey(row)).map(row => [rowKey(row), row]));
    const added = incoming.filter(row => {
      const key = rowKey(row), existing = known.get(key);
      if (key && existing) {
        if ((!existing.gio_dang || existing.scheduleKind === "auto") && row.gio_dang) { existing.gio_dang = row.gio_dang; existing.scheduleKind = "json"; }
        return false;
      }
      known.set(key, row); return true;
    });
    rows.push(...added); syncStatuses(rows, { muc: incoming });
    await persist(); render();
    $("log").textContent = `Đã thêm ${added.length} video.`;
  } catch (error) { showError(error); } finally { event.target.value = ""; }
});
for (const input of document.querySelectorAll("[data-key]")) {
  input.addEventListener("change", () => { selectors[input.dataset.key] = input.value.trim(); persist(); });
}
const ownStamp = stamp => String(stamp || "").startsWith(viewId + ":");
// Take the other page's list, but never under an edit, scan or variant switch in progress here.
async function adoptSaved() {
  if (scanBusy || variantBusy || document.activeElement?.closest("#rows, .scan-tools, #slot-count, #selectors")) { pendingAdopt = true; return; }
  pendingAdopt = false;
  const saved = await chrome.storage.local.get(["rows", "rowsStamp", "scanSettings", "ignoredFolders", "selectors", "scheduleSource", "tiktokPosts"]);
  if (ownStamp(saved.rowsStamp)) return;
  rows = saved.rows || []; ignoredFolders = saved.ignoredFolders || []; selectors = saved.selectors || {};
  scheduleSource = saved.scheduleSource || scheduleSource; tiktokList = saved.tiktokPosts || tiktokList;
  scanSettings = { ...scanSettings, ...saved.scanSettings };
  $("auto-scan").checked = scanSettings.auto; $("scan-kind").value = scanSettings.kind; $("scan-hashtags").value = scanSettings.hashtags; showSlotRadio();
  for (const input of document.querySelectorAll("[data-key]")) input.value = selectors[input.dataset.key] || "";
  updateSchedule(); render();
}
document.addEventListener("focusout", () => setTimeout(() => { if (pendingAdopt) adoptSaved().catch(showError); }));
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  if (changes.tiktokPosts?.newValue) tiktokList = changes.tiktokPosts.newValue;
  if (changes.rowsStamp && !ownStamp(changes.rowsStamp.newValue)) adoptSaved().catch(showError);
  if (changes.progress) { progress(changes.progress.newValue); if (changes.progress.newValue?.status === "running") setBusy(true); }
  if (changes.rowResults?.newValue) {
    for (const row of rows) Object.assign(row, changes.rowResults.newValue?.[row.id] || {});
    render(); persist();
  }
});
async function init() {
  const saved = await chrome.storage.local.get(["rows", "selected", "checkedIds", "selectors", "progress", "scanSettings", "ignoredFolders", "rowResults", "tiktokPosts", "scheduleSource"]);
  rows = saved.rows || []; selected = saved.selected || rows[0]?.id || ""; selectors = saved.selectors || {};
  tiktokList = saved.tiktokPosts || null; scheduleSource = saved.scheduleSource || null;
  for (const row of rows) Object.assign(row, saved.rowResults?.[row.id] || {});
  checkedIds = saved.checkedIds || (saved.selected ? [saved.selected] : []);
  scanSettings = { ...scanSettings, ...saved.scanSettings }; ignoredFolders = saved.ignoredFolders || [];
  // 10/12/2026: Full is the default; a stored Nửa video / Short choice from older versions is reset once
  // unless the user picked it in the menu themselves (kindByUser).
  if (!scanSettings.kindByUser && scanSettings.kind !== "dai") scanSettings.kind = "dai";
  $("auto-scan").checked = scanSettings.auto; $("scan-kind").value = scanSettings.kind; $("scan-hashtags").value = scanSettings.hashtags; showSlotRadio();
  for (const input of document.querySelectorAll("[data-key]")) input.value = selectors[input.dataset.key] || "";
  const status = await chrome.runtime.sendMessage({ type: "status" });
  checkBuild(status);
  busy = status.running;
  if (saved.progress?.status === "running" && !busy) {
    saved.progress.status = "stopped";
    saved.progress.log.push("Phiên trước đã gián đoạn. Kiểm tra bản nháp trên TikTok trước khi tiếp tục.");
  }
  // A newly opened page (side panel or separate window) recomputes dates right away, even with auto-scan off.
  if (updateSchedule().changed) await persist();
  render(); progress(saved.progress, !busy); await refreshTabs();
  initialized = true; await scan();
}
init().catch(showError);
setInterval(() => { if (initialized) scan(); }, 30_000);
setInterval(async () => {
  if (!busy) return;
  try {
    const status = await chrome.runtime.sendMessage({ type: "status" });
    checkBuild(status);
    if (!status.running) setBusy(false);
  } catch { setBusy(false); }
}, 1500);
