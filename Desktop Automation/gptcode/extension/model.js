// Build stamp: bump it on every change to a file the service worker imports (background.js, dom.js,
// driver.js, model.js, posts.js, caption.js, upload.js). Chrome keeps the worker's scripts in its
// Service Worker ScriptCache until the extension is reloaded, while the panel page and the manifest
// version are read fresh from disk: on 10/12/2026 the panel showed v0.6.12 while the worker still ran
// the 24/10 19:19 build. The panel compares its BUILD with the worker's and warns when they differ.
export const BUILD = '2026-12-18 14:30';
export const TIKTOK_UPLOAD_URL = 'https://www.tiktok.com/tiktokstudio/upload?from=creator_center&tab=video';
export const TIKTOK_CONTENT_URL = 'https://www.tiktok.com/tiktokstudio/content';
export const NO_VIDEO = "chưa có video";
// Rows in these states are not rewritten by folder scans or generated schedules.
export const LOCKED_STATUSES = ["done", "review", "running", "đã đăng", "đã chốt lịch", "đã lên lịch"];
// TikTok Studio rejects uploads longer than one hour; the scanner never offers such files.
export const TIKTOK_MAX_SECONDS = 60 * 60;

export function importQueue(data) {
  const rows = Array.isArray(data) ? data : data.muc;
  if (!Array.isArray(rows)) throw new Error("JSON phai co danh sach muc.");
  return rows.map(row => ({
    id: crypto.randomUUID(),
    tieu_de: String(row.tieu_de || ""),
    hashtag: String(row.hashtag || ""),
    video: String(row.video || ""),
    thu_muc: String(row.thu_muc || ""),
    gio_dang: String(row.gio_dang || ""),
    trang_thai: String(row.trang_thai || "cho"),
    ghi_chu: String(row.ghi_chu || ""),
    variants: Object.fromEntries(Object.entries(row.variants || {}).filter(([key, value]) => ["dai", "nua", "ngan"].includes(key) && typeof value === "string")),
    // Seconds per variant from the scanner, including files it refused for being too long.
    thoi_luong: Object.fromEntries(Object.entries(row.thoi_luong || {}).filter(([key, value]) => ["dai", "nua", "ngan"].includes(key) && Number.isFinite(value))),
    statusOrigin: row.statusOrigin === "receipt" ? "receipt" : "",
    // The scanner is waiting for the vertical Full video (rendered a few minutes after YOUTUBE.mp4).
    cho_doc: row.cho_doc === true,
  }));
}

export function validateJob(row, schedule, now = Date.now()) {
  if (!row) throw new Error("Chon mot video.");
  if (!row.video) throw new Error(`${row.tieu_de || "Tập này"}: chưa có video. Dựng video xong bấm Cập nhật kịch bản.`);
  if (!/^(?:[a-z]:[\\/]|\\\\)/i.test(row.video) || !/\.(mp4|mov|webm)$/i.test(row.video)) {
    throw new Error("Can duong dan day du den video tren Windows (mp4, mov, webm).");
  }
  const seconds = videoDuration(row);
  if (seconds > TIKTOK_MAX_SECONDS) throw new Error(`${row.tieu_de || "Tập này"}: video dài ${formatDuration(seconds)}, quá 60 phút TikTok không nhận → bỏ qua tập này.`);
  if (schedule) {
    const value = row.gio_dang;
    const date = new Date(value);
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value) || !Number.isFinite(+date)) {
      throw new Error("Can ngay va gio dang hop le.");
    }
    if (date.getDate() !== Number(value.slice(8, 10))) throw new Error("Ngay khong ton tai.");
    if (+date < now + 15 * 60_000) throw new Error("Gio dang phai cach hien tai it nhat 15 phut.");
    if (date.getMinutes() % 5) throw new Error("Phut phai la boi so cua 5.");
  }
}

export function isTikTok(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" && ["tiktok.com", "www.tiktok.com"].includes(u.hostname);
  } catch { return false; }
}

export function episodeKey(video) {
  const path = String(video || "").trim().replaceAll("/", "\\").toLowerCase();
  return path.includes("\\") ? path.slice(0, path.lastIndexOf("\\")) : "";
}

// Episode folder of a row; rows of new scripts have a folder but no video yet.
export function rowKey(row) {
  const folder = String(row?.thu_muc || "").trim().replaceAll("/", "\\").replace(/\\+$/, "").toLowerCase();
  return folder || episodeKey(row?.video);
}

export function pruneMissingFolders(rows, scan) {
  // Older/failed scans cannot prove that a folder was deleted.
  if (scan?.ok !== true || scan.folders_complete !== true || !Array.isArray(scan.folders) || !scan.root) return 0;
  const normalize = path => String(path).replaceAll("/", "\\").replace(/\\+$/, "").toLowerCase();
  const root = normalize(scan.root);
  if (!/^(?:[a-z]:\\|\\\\)/.test(root + "\\")) return 0;
  if (scan.folders.some(folder => typeof folder !== "string" || !normalize(folder).startsWith(root + "\\"))) return 0;
  const present = new Set(scan.folders.map(normalize));
  let removed = 0;
  for (let index = rows.length - 1; index >= 0; index--) {
    const folder = rows[index].thu_muc ? normalize(rows[index].thu_muc) : "";
    const path = folder ? folder + "\\" : normalize(rows[index].video);
    if (!path.startsWith(root + "\\")) continue;
    const parts = path.slice(root.length + 1).split("\\");
    if (parts.length < 2 || parts.slice(0, folder ? 1 : undefined).some(part => !part || part === "." || part === "..")) continue;
    if (!present.has(root + "\\" + parts[0])) { rows.splice(index, 1); removed++; }
  }
  return removed;
}

export function mergeScan(rows, incoming, ignored = []) {
  const byFolder = new Map(rows.map(row => [rowKey(row), row]).filter(([key]) => key));
  const excluded = new Set(ignored);
  let added = 0, updated = 0;
  for (const item of incoming) {
    const key = rowKey(item);
    if (!key || excluded.has(key)) continue;
    const current = byFolder.get(key);
    const source = { video: item.video, tieu_de: item.tieu_de, hashtag: item.hashtag };
    if (!current) {
      const row = { ...item, scanSource: source };
      rows.push(row); byFolder.set(key, row); added++;
      continue;
    }
    const before = JSON.stringify(current);
    current.variants = item.variants || {};
    current.thoi_luong = item.thoi_luong || {};
    if (item.thu_muc) current.thu_muc = item.thu_muc;
    if (LOCKED_STATUSES.includes(current.trang_thai)) {
      if (JSON.stringify(current) !== before) updated++;
      continue;
    }
    // 18/12/2026: vertical videos are back. A scan made between YOUTUBE.mp4 and its vertical
    // version took the horizontal file; once the scanner says the vertical is on its way, drop it.
    if (item.cho_doc && !item.video && current.variantChoice !== "manual" && isHorizontalFull(current.video)) {
      current.video = ""; current.trang_thai = NO_VIDEO; current.ghi_chu = item.ghi_chu;
    }
    for (const field of ["video", "tieu_de", "hashtag"]) {
      if (field === "video" && current.variantChoice) {
        const pick = chooseVariant(item, current.variantChoice);
        if (pick) current.video = pick.video;
        continue;
      }
      // A folder that lost its file keeps the last known video path.
      if (field === "video" && !item.video) continue;
      if (!current[field] || current[field] === current.scanSource?.[field] || (field === "video" && !current.scanSource)) current[field] = item[field];
    }
    if (current.trang_thai === NO_VIDEO && current.video) {
      current.trang_thai = "cho"; current.ghi_chu = "";
    } else if (!current.video && item.trang_thai === NO_VIDEO && current.statusOrigin !== "tiktok") {
      current.trang_thai = NO_VIDEO; current.ghi_chu = item.ghi_chu;
    }
    if (item.trang_thai === "đã đăng" && !["local", "tiktok"].includes(current.statusOrigin)) {
      current.trang_thai = item.trang_thai; current.ghi_chu = item.ghi_chu; current.statusOrigin = "receipt";
    }
    current.scanSource = source;
    if (JSON.stringify(current) !== before) updated++;
  }
  return { added, updated };
}

export function syncStatuses(rows, source) {
  const legacy = new Map((source?.muc || []).map(row => [episodeKey(row.video), row]));
  let changed = 0;
  for (const row of rows) {
    const saved = legacy.get(rowKey(row));
    // The TikTok post list outranks the retired tool's JSON statuses.
    if (!saved?.trang_thai || ["local", "receipt", "tiktok"].includes(row.statusOrigin)) continue;
    if (!row.statusOrigin && ["done", "review", "running", "error", "stopped"].includes(row.trang_thai)) continue;
    const note = String(saved.ghi_chu || "");
    if (row.trang_thai !== saved.trang_thai || row.ghi_chu !== note || row.statusOrigin !== "json") changed++;
    row.trang_thai = saved.trang_thai; row.ghi_chu = note; row.statusOrigin = "json";
  }
  return changed;
}

// YOUTUBE.mp4: the horizontal episode video, used for Full only when there is no vertical one.
export function isHorizontalFull(video) {
  return String(video || "").split(/[\\/]/).at(-1).toLowerCase() === "youtube.mp4";
}

export function videoKind(row) {
  const name = row.video.split(/[\\/]/).at(-1).toLowerCase();
  if (name === "short.mp4") return "ngan";
  if (name.startsWith("full ở ") || name.startsWith("tiktok")) return "nua";
  // 10/12/2026: video dọc tạm tắt → bản Full có thể là YOUTUBE.mp4 (video ngang) do bộ quét chọn.
  if (name.startsWith("[full]") || name.startsWith("facebook") || name === "youtube.mp4") return "dai";
  return "";
}

// Length in seconds of the row's chosen file, as read by the last scan (null when unknown).
export function videoDuration(row) {
  const kind = videoKind(row);
  const value = kind ? row.thoi_luong?.[kind] : undefined;
  return Number.isFinite(value) ? value : null;
}

export function formatDuration(seconds) {
  const total = Math.round(seconds), pad = value => String(value).padStart(2, "0");
  const hours = Math.floor(total / 3600), minutes = Math.floor(total % 3600 / 60), rest = total % 60;
  return hours ? `${hours}:${pad(minutes)}:${pad(rest)}` : `${minutes}:${pad(rest)}`;
}

/* Rows a scan just (re)added for episodes TikTok already has (its post list, a success receipt
   or tiktok_upload.json) leave the list again, so Cập nhật kịch bản shows only work still to
   do. Rows listed before the scan stay: a finished row keeps its place until it is deleted. */
export function dropPosted(rows, keepIds, submissions = {}) {
  let dropped = 0;
  for (let index = rows.length - 1; index >= 0; index--) {
    const row = rows[index];
    if (keepIds.has(row.id)) continue;
    const key = rowKey(row);
    if (statusGroup(row) === "done" || (key && submissions[key]?.state === "success")) { rows.splice(index, 1); dropped++; }
  }
  return dropped;
}

/* The file of the wanted kind. TikTok refuses anything over an hour; since 10/12/2026 a Full
   file that long is simply unavailable (the episode is skipped) instead of giving way to the
   Nửa video: vertical videos are off, so the half rarely exists and the user asked to skip. */
export function chooseVariant(item, kind) {
  const variants = item?.variants || {};
  if (variants[kind] && !(item?.thoi_luong?.[kind] > TIKTOK_MAX_SECONDS)) return { video: variants[kind], kind };
  return null;
}

export function switchVariants(rows, ids, kind, available) {
  const catalog = new Map(available.map(row => [rowKey(row), row]));
  const selected = new Set(ids);
  let changed = 0;
  const missing = [];
  for (const row of rows) {
    if (!selected.has(row.id)) continue;
    const source = catalog.get(rowKey(row));
    const pick = chooseVariant(source, kind);
    if (!pick) { missing.push(row.tieu_de || row.video || row.thu_muc); continue; }
    if (row.video !== pick.video) changed++;
    row.video = pick.video; row.variantChoice = kind; row.variants = source.variants; row.thoi_luong = source.thoi_luong || {};
    if (row.trang_thai === NO_VIDEO) { row.trang_thai = "cho"; row.ghi_chu = ""; }
  }
  return { changed, missing };
}

export function statusGroup(row) {
  const value = String(row.trang_thai || "").toLowerCase();
  if (/error|lỗi/.test(value)) return "error";
  if (["done", "đã đăng", "đã chốt lịch", "đã lên lịch"].includes(value)) return "done";
  if (value === NO_VIDEO) return "novideo";
  if (/^đang |^running$/.test(value)) return "running";
  if (["review", "stopped", "đã nạp", "đã điền"].includes(value)) return "review";
  if (row.gio_dang || value === "đã hẹn giờ") return "scheduled";
  return "waiting";
}

/* Why a selected row is left out of a publish queue ("" = it runs). A script without its
   video, a row TikTok already lists, or one with a click receipt would otherwise stop the
   whole queue before the first upload; skipped rows keep their place and their schedule.
   10/12/2026 (user): a row over 60 minutes, without a title, or marked lỗi by an earlier run
   is skipped even when ticked; "Cho phép đăng lại" is the explicit way to run a lỗi row again. */
export function queueSkipReason(row, { repost = false, submissions = {} } = {}) {
  const group = statusGroup(row);
  if (!row.video || group === "novideo") return "chưa có video";
  if (group === "running") return "đang chạy";
  const seconds = videoDuration(row);
  if (seconds > TIKTOK_MAX_SECONDS) return `video dài ${formatDuration(seconds)}, quá 60 phút TikTok không nhận`;
  if (!String(row.tieu_de || "").trim()) return "chưa có tiêu đề";
  if (group === "error" && !repost) return `lỗi lần trước (${String(row.ghi_chu || "").split("\n")[0].slice(0, 80) || "xem ghi chú"}); bật Cho phép đăng lại nếu muốn chạy lại`;
  if (repost) return "";
  if (group === "done") return "đã đăng / đã lên lịch trên TikTok";
  if (submissions[episodeKey(row.video) || row.video.toLowerCase()]) return "đã có biên nhận bấm Đăng / Lên lịch; bật Cho phép đăng lại nếu muốn đăng thêm";
  return "";
}
