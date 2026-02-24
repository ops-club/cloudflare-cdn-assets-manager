/* upload.js — drag & drop, preview, multi-upload with progress */

function randomId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const r = Math.random() * 16 | 0;
    return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
  });
}

const dropZone = document.getElementById('dropZone');
const fileInput = document.getElementById('fileInput');
const previewGrid = document.getElementById('previewGrid');
const uploadActions = document.getElementById('uploadActions');
const uploadBtnLabel = document.getElementById('uploadBtnLabel');
const resultsSection = document.getElementById('resultsSection');
const resultsGrid = document.getElementById('resultsGrid');

let selectedFiles = [];  // { file, id, previewEl }

// ── Collections ───────────────────────────────────────────────
async function loadCollectionSuggestions() {
  try {
    const res = await fetch('/api/collections');
    if (!res.ok) return;
    const data = await res.json();
    const dl = document.getElementById('collectionSuggestions');
    if (!dl) return;
    dl.innerHTML = '';
    (data.collections || []).forEach(c => {
      const opt = document.createElement('option');
      opt.value = c;
      dl.appendChild(opt);
    });
  } catch (_) {}
}
loadCollectionSuggestions();

// ── Drag & drop ──────────────────────────────────────────────
['dragenter', 'dragover'].forEach(e =>
  dropZone.addEventListener(e, ev => { ev.preventDefault(); dropZone.classList.add('drag-over'); })
);
['dragleave', 'drop'].forEach(e =>
  dropZone.addEventListener(e, ev => { ev.preventDefault(); dropZone.classList.remove('drag-over'); })
);
dropZone.addEventListener('drop', ev => addFiles(ev.dataTransfer.files));
dropZone.addEventListener('click', e => {
  if (e.target.tagName !== 'LABEL' && e.target.tagName !== 'INPUT') fileInput.click();
});
fileInput.addEventListener('change', () => addFiles(fileInput.files));

// ── Clipboard paste (Ctrl+V / Cmd+V) ─────────────────────────
document.addEventListener('paste', ev => {
  const items = ev.clipboardData?.items;
  if (!items) return;
  const imageFiles = [];
  for (const item of items) {
    if (item.kind === 'file' && item.type.startsWith('image/')) {
      const file = item.getAsFile();
      if (file) imageFiles.push(file);
    }
  }
  if (imageFiles.length) {
    ev.preventDefault();
    addFiles(imageFiles);
  }
});

// ── File management ───────────────────────────────────────────
function addFiles(fileList) {
  const remaining = 10 - selectedFiles.length;
  const toAdd = Array.from(fileList).slice(0, remaining);
  toAdd.forEach(file => {
    const id = randomId();
    const el = createPreviewItem(file, id);
    previewGrid.appendChild(el);
    selectedFiles.push({ file, id, previewEl: el });
  });
  updateUI();
}

function createPreviewItem(file, id) {
  const div = document.createElement('div');
  div.className = 'preview-item';
  div.dataset.id = id;

  const img = document.createElement('img');
  img.src = URL.createObjectURL(file);
  img.onload = () => URL.revokeObjectURL(img.src);

  const name = document.createElement('div');
  name.className = 'preview-name';
  name.textContent = file.name;

  const rm = document.createElement('button');
  rm.className = 'preview-remove';
  rm.textContent = '✕';
  rm.title = t('upload.remove_title');
  rm.onclick = (e) => { e.stopPropagation(); removeFile(id); };

  const bar = document.createElement('div');
  bar.className = 'progress-bar hidden';
  const fill = document.createElement('div');
  fill.className = 'progress-fill';
  fill.style.width = '0%';
  bar.appendChild(fill);

  div.append(img, name, rm, bar);
  return div;
}

function removeFile(id) {
  selectedFiles = selectedFiles.filter(f => {
    if (f.id === id) { f.previewEl.remove(); return false; }
    return true;
  });
  updateUI();
}

function clearFiles() {
  selectedFiles.forEach(f => f.previewEl.remove());
  selectedFiles = [];
  fileInput.value = '';
  updateUI();
}

function updateUI() {
  const count = selectedFiles.length;
  const remaining = 10 - count;
  previewGrid.classList.toggle('hidden', count === 0);
  uploadActions.classList.toggle('hidden', count === 0);
  uploadBtnLabel.textContent = t('upload.btn_label', count);

  // Slot counter
  const counter = document.getElementById('slotCounter');
  if (counter) {
    if (remaining === 0) {
      counter.textContent = t('slots.limit');
      counter.style.color = 'var(--warning)';
    } else if (count > 0) {
      counter.textContent = t('slots.available', remaining);
      counter.style.color = '';
    } else {
      counter.textContent = t('slots.default');
      counter.style.color = '';
    }
  }
}

// ── Upload ────────────────────────────────────────────────────
async function startUpload() {
  if (!selectedFiles.length) return;

  const btn = document.getElementById('uploadBtn');
  btn.disabled = true;
  uploadBtnLabel.textContent = t('upload.in_progress');

  const tagsRaw = document.getElementById('tagsInput').value.trim();
  const tags = tagsRaw ? tagsRaw.split(',').map(t => t.trim()).filter(Boolean) : [];
  const collection = (document.getElementById('collectionInput')?.value || '').trim();

  const form = new FormData();
  selectedFiles.forEach(f => form.append('files', f.file));
  if (tags.length) form.append('tags', JSON.stringify(tags));
  if (collection) form.append('collection', collection);

  // Show progress bars
  selectedFiles.forEach(f => {
    const bar = f.previewEl.querySelector('.progress-bar');
    bar.classList.remove('hidden');
    f.previewEl.classList.add('uploading');
  });

  try {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/images');
    xhr.setRequestHeader('X-CSRF-Token', getCsrfToken());

    xhr.upload.addEventListener('progress', e => {
      if (!e.lengthComputable) return;
      const pct = Math.round((e.loaded / e.total) * 100);
      selectedFiles.forEach(f => {
        const fill = f.previewEl.querySelector('.progress-fill');
        if (fill) fill.style.width = pct + '%';
      });
    });

    const result = await new Promise((resolve, reject) => {
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(JSON.parse(xhr.responseText));
        } else {
          try { reject(new Error(JSON.parse(xhr.responseText).detail || t('upload.network_error'))); }
          catch { reject(new Error(t('upload.network_error'))); }
        }
      };
      xhr.onerror = () => reject(new Error(t('upload.network_error')));
      xhr.send(form);
    });

    // Mark done
    selectedFiles.forEach(f => {
      f.previewEl.classList.remove('uploading');
      f.previewEl.classList.add('done');
      const fill = f.previewEl.querySelector('.progress-fill');
      if (fill) fill.style.width = '100%';
    });

    showResults(result.images);
    clearFiles();
    showToast(t('toast.uploaded', result.images.length));
  } catch (err) {
    selectedFiles.forEach(f => {
      f.previewEl.classList.remove('uploading');
      f.previewEl.classList.add('error');
    });
    showToast(t('upload.error_prefix') + err.message, 'error');
  } finally {
    btn.disabled = false;
    updateUI();
  }
}

// ── Results ───────────────────────────────────────────────────
function showResults(images) {
  resultsSection.classList.remove('hidden');
  requestAnimationFrame(() =>
    resultsSection.scrollIntoView({ behavior: 'smooth', block: 'start' })
  );
  images.forEach(img => {
    const item = document.createElement('div');
    item.className = 'result-item';

    const thumb = document.createElement('img');
    thumb.className = 'result-thumb';
    thumb.src = img.thumbnail_cdn_url || img.cdn_url;
    thumb.alt = img.original_name;

    const info = document.createElement('div');
    info.className = 'result-info';

    const name = document.createElement('div');
    name.className = 'result-name';
    name.textContent = img.original_name;
    info.appendChild(name);

    // Multi-format URL rows
    const formats = [
      { label: 'Original', url: img.cdn_url },
    ];
    if (img.webp_cdn_url) formats.push({ label: 'WebP', url: img.webp_cdn_url });
    if (img.thumbnail_cdn_url) formats.push({ label: 'Thumb', url: img.thumbnail_cdn_url });

    formats.forEach(({ label, url }) => {
      const row = document.createElement('div');
      row.className = 'url-copy-row';

      const lbl = document.createElement('span');
      lbl.className = 'url-format-label';
      lbl.textContent = label;

      const urlInput = document.createElement('input');
      urlInput.type = 'text';
      urlInput.readOnly = true;
      urlInput.value = url;
      urlInput.className = 'url-input';

      const copyBtn = document.createElement('button');
      copyBtn.className = 'btn btn-sm btn-primary';
      copyBtn.textContent = t('upload.copy');
      copyBtn.onclick = () => copyUrl(urlInput, copyBtn);

      row.append(lbl, urlInput, copyBtn);
      info.appendChild(row);
    });

    item.append(thumb, info);
    resultsGrid.prepend(item);
  });
}

// ── Clipboard ─────────────────────────────────────────────────
function copyToClipboard(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text);
  }
  // Fallback for HTTP (non-secure context)
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.cssText = 'position:fixed;opacity:0;top:0;left:0';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  document.execCommand('copy');
  document.body.removeChild(ta);
  return Promise.resolve();
}

function copyUrl(inputEl, btn) {
  const el = typeof inputEl === 'string' ? document.getElementById(inputEl) : inputEl;
  copyToClipboard(el.value).then(() => {
    const orig = t('upload.copy');
    btn.textContent = t('upload.copied');
    btn.style.background = 'var(--success)';
    setTimeout(() => { btn.textContent = orig; btn.style.background = ''; }, 2000);
  });
}

// Initialise UI state on page load
updateUI();
