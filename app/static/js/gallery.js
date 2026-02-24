/* gallery.js — search, filter, pagination, modal, delete, tag/name/collection edit */

const PER_PAGE = 20;
let currentPage = 1;
let currentImageId = null;
let currentImageIndex = -1;
let currentImageTags = [];
let currentImageCollection = null;
let allKnownTags = [];
let allKnownCollections = [];
let renderedImages = [];
let debounceTimer = null;

// ── Init ──────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  loadCollections();
  fetchGallery();

  document.getElementById('searchInput').addEventListener('input', () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => { currentPage = 1; fetchGallery(); }, 350);
  });

  ['sortBy', 'collectionFilter'].forEach(id =>
    document.getElementById(id).addEventListener('change', () => { currentPage = 1; fetchGallery(); })
  );

  // Date inputs with mutual constraints
  document.getElementById('dateFrom').addEventListener('change', function() {
    document.getElementById('dateTo').min = this.value;
    if (document.getElementById('dateTo').value && document.getElementById('dateTo').value < this.value) {
      document.getElementById('dateTo').value = this.value;
    }
    currentPage = 1; fetchGallery();
  });
  document.getElementById('dateTo').addEventListener('change', function() {
    document.getElementById('dateFrom').max = this.value;
    currentPage = 1; fetchGallery();
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { closeModal(); return; }
    if (!currentImageId) return;
    if (e.key === 'ArrowRight') navigateModal(1);
    if (e.key === 'ArrowLeft')  navigateModal(-1);
  });

  document.getElementById('tagsEditInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); saveTags(); }
    if (e.key === 'Escape') cancelTagEdit();
  });
  document.getElementById('tagsEditInput').addEventListener('input', onTagInputChange);

  document.getElementById('renameInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); saveName(); }
    if (e.key === 'Escape') cancelName();
  });

  document.getElementById('collectionEditInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); saveCollection(); }
    if (e.key === 'Escape') cancelCollection();
  });
});

// ── Collection color (deterministic hue from name) ─────────────
function collectionColor(name) {
  let hash = 0;
  for (let i = 0; i < name.length; i++) {
    hash = (hash * 31 + name.charCodeAt(i)) & 0xffffffff;
  }
  const hue = Math.abs(hash) % 360;
  return {
    bg:     `hsla(${hue},70%,60%,0.15)`,
    border: `hsla(${hue},70%,70%,0.35)`,
    text:   `hsl(${hue},85%,85%)`,
  };
}

// ── Collections ───────────────────────────────────────────────
async function loadCollections() {
  try {
    const res = await fetch('/api/collections');
    if (!res.ok) return;
    const { collections } = await res.json();
    allKnownCollections = collections;
    populateCollectionFilter(collections);
    populateCollectionDatalist(collections);
  } catch { /* silent */ }
}

function populateCollectionFilter(collections) {
  const sel = document.getElementById('collectionFilter');
  const current = sel.value;
  while (sel.options.length > 1) sel.remove(1);
  collections.forEach(c => {
    const opt = document.createElement('option');
    opt.value = c; opt.textContent = c;
    sel.appendChild(opt);
  });
  if (current) sel.value = current;
}

function populateCollectionDatalist(collections) {
  const dl = document.getElementById('modalCollectionSuggestions');
  if (!dl) return;
  dl.innerHTML = collections.map(c => `<option value="${escHtml(c)}">`).join('');
}

// ── Active filter indicator ────────────────────────────────────
function updateFilterIndicator() {
  const hasSearch = document.getElementById('searchInput').value.trim() !== '';
  const hasDate   = document.getElementById('dateFrom').value || document.getElementById('dateTo').value;
  const hasColl   = document.getElementById('collectionFilter').value !== '';
  const hasSort   = document.getElementById('sortBy').value !== '-uploaded_at';
  document.querySelector('.gallery-controls')
    .classList.toggle('has-filters', !!(hasSearch || hasDate || hasColl || hasSort));
}

// ── Fetch ─────────────────────────────────────────────────────
async function fetchGallery() {
  updateFilterIndicator();
  const grid = document.getElementById('galleryGrid');
  grid.innerHTML = `
    <div class="skeleton-grid">
      ${Array(8).fill('<div class="skeleton-card"><div class="skeleton-thumb"></div><div class="skeleton-meta"><div class="skeleton-text"></div><div class="skeleton-text short"></div></div></div>').join('')}
    </div>
  `;

  const params = new URLSearchParams({
    page: currentPage,
    per_page: PER_PAGE,
    sort_by: document.getElementById('sortBy').value,
  });
  const search = document.getElementById('searchInput').value.trim();
  const dateFrom = document.getElementById('dateFrom').value;
  const dateTo = document.getElementById('dateTo').value;
  const collection = document.getElementById('collectionFilter').value;
  if (search) params.set('search', search);
  if (dateFrom) params.set('date_from', dateFrom + 'T00:00:00Z');
  if (dateTo) params.set('date_to', dateTo + 'T23:59:59Z');
  if (collection) params.set('collection', collection);

  try {
    const res = await fetch('/api/images?' + params);
    if (!res.ok) throw new Error(t('gallery.server_error'));
    const data = await res.json();
    renderGallery(data);
  } catch (err) {
    grid.innerHTML = `<div class="empty-state"><p class="text-danger">${t('gallery.error_prefix')}${escHtml(err.message)}</p></div>`;
  }
}

// ── Render ────────────────────────────────────────────────────
function renderGallery({ images, total, page, per_page }) {
  const grid = document.getElementById('galleryGrid');
  const countEl = document.getElementById('galleryCount');
  countEl.textContent = t('gallery.count', total);
  renderedImages = images;

  const filtersActive = document.getElementById('searchInput').value.trim() ||
    document.getElementById('dateFrom').value || document.getElementById('dateTo').value ||
    document.getElementById('collectionFilter').value;

  if (!images.length) {
    grid.innerHTML = filtersActive
      ? `<div class="empty-state empty-state--filtered">
           <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
             <circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
           </svg>
           <h3>${t('gallery.no_results_h3')}</h3>
           <p>${t('gallery.no_results_p')}</p>
           <button class="btn btn-ghost" onclick="resetFilters()">${t('gallery.reset_filters')}</button>
         </div>`
      : `<div class="empty-state empty-state--virgin">
           <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
             <polyline points="16 16 12 12 8 16"/><line x1="12" y1="12" x2="12" y2="21"/>
             <path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3"/>
           </svg>
           <h3>${t('gallery.empty_h3')}</h3>
           <p>${t('gallery.empty_p')}</p>
           <a href="/upload" class="btn btn-primary">${t('gallery.upload_cta')}</a>
         </div>`;
    renderPagination(0, page, per_page);
    return;
  }

  grid.innerHTML = '';
  images.forEach(img => grid.appendChild(createCard(img)));
  renderPagination(total, page, per_page);

  // Enrich autocomplete
  const tagSet = new Set(allKnownTags);
  images.forEach(img => img.tags.forEach(tag => tagSet.add(tag)));
  allKnownTags = [...tagSet];

  const colSet = new Set(allKnownCollections);
  images.forEach(img => { if (img.collection) colSet.add(img.collection); });
  if (colSet.size !== allKnownCollections.length) {
    allKnownCollections = [...colSet];
    populateCollectionFilter(allKnownCollections);
    populateCollectionDatalist(allKnownCollections);
  }
}

function createCard(img) {
  const div = document.createElement('div');
  div.className = 'gallery-item';
  div.tabIndex = 0;
  div.setAttribute('role', 'button');
  div.setAttribute('aria-label', img.original_name);
  div.onclick = () => openModal(img);
  div.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openModal(img); } });

  const thumbSrc = img.thumbnail_cdn_url || img.cdn_url;
  const locale = window.LANG === 'en' ? 'en-GB' : 'fr-FR';
  const date = new Date(img.uploaded_at).toLocaleDateString(locale, {
    day: '2-digit', month: 'short', year: 'numeric'
  });
  const tags = img.tags.map(tag => `<span class="tag-chip">${escHtml(tag)}</span>`).join('');

  let collectionBadge = '';
  if (img.collection) {
    const { bg, border, text } = collectionColor(img.collection);
    collectionBadge = `<span class="collection-badge" style="background:${bg};border-color:${border};color:${text}">${escHtml(img.collection)}</span>`;
  }

  div.innerHTML = `
    <div class="gallery-thumb-wrap">
      <img class="gallery-thumb" src="${escHtml(thumbSrc)}" alt="${escHtml(img.original_name)}" loading="lazy">
      <div class="gallery-hover-overlay">
        <button class="btn btn-sm btn-primary copy-quick-btn" onclick="event.stopPropagation(); copyUrlQuick(this, '${escHtml(img.cdn_url)}');" title="Copy URL">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
            <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2-2v1"></path>
          </svg>
        </button>
      </div>
    </div>
    <div class="gallery-meta">
      ${collectionBadge}
      <div class="gallery-name" title="${escHtml(img.original_name)}">${escHtml(img.original_name)}</div>
      <div class="gallery-date">
        <span class="gallery-size">${formatBytes(img.size_bytes)}</span>
        <span class="gallery-dot" style="opacity:0.5;margin:0 4px">•</span>
        <span>${date}</span>
      </div>
      ${tags ? `<div class="gallery-tags">${tags}</div>` : ''}
    </div>`;
  return div;
}

// ── Pagination ────────────────────────────────────────────────
function renderPagination(total, page, per_page) {
  const el = document.getElementById('pagination');
  const totalPages = Math.ceil(total / per_page);
  if (totalPages <= 1) { el.classList.add('hidden'); return; }
  el.classList.remove('hidden');
  el.innerHTML = '';

  el.appendChild(mkPageBtn('←', page > 1, () => goPage(page - 1)));

  pageRange(page, totalPages).forEach(p => {
    if (p === '…') {
      const s = document.createElement('span');
      s.className = 'page-info'; s.textContent = '…';
      el.appendChild(s);
    } else {
      el.appendChild(mkPageBtn(p, true, () => goPage(p), p === page));
    }
  });

  el.appendChild(mkPageBtn('→', page < totalPages, () => goPage(page + 1)));

  const info = document.createElement('span');
  info.className = 'page-info';
  info.textContent = `${(page - 1) * per_page + 1}–${Math.min(page * per_page, total)} / ${total}`;
  el.appendChild(info);
}

function mkPageBtn(label, enabled, onClick, active = false) {
  const btn = document.createElement('button');
  btn.className = 'page-btn' + (active ? ' active' : '');
  btn.textContent = label;
  btn.disabled = !enabled;
  if (enabled) btn.onclick = onClick;
  return btn;
}

function goPage(p) { currentPage = p; fetchGallery(); window.scrollTo({ top: 0, behavior: 'smooth' }); }

function pageRange(current, total) {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const pages = [1];
  if (current > 3) pages.push('…');
  for (let p = Math.max(2, current - 1); p <= Math.min(total - 1, current + 1); p++) pages.push(p);
  if (current < total - 2) pages.push('…');
  pages.push(total);
  return pages;
}

// ── Modal ─────────────────────────────────────────────────────
function openModal(img) {
  currentImageId = img.id;
  currentImageIndex = renderedImages.findIndex(i => i.id === img.id);
  currentImageTags = [...(img.tags || [])];
  currentImageCollection = img.collection || null;

  // Image panel — set ambient background
  const modalImgEl = document.getElementById('modalImg');
  modalImgEl.src = img.cdn_url;
  modalImgEl.alt = img.original_name;
  document.querySelector('.modal-img-wrap').style.setProperty(
    '--modal-bg-url', `url('${img.cdn_url.replace(/'/g, "\\'")}')`
  );

  document.getElementById('modalName').textContent = img.original_name;
  document.getElementById('downloadBtn').href = img.cdn_url;
  document.getElementById('downloadBtn').download = img.original_name;

  const locale = window.LANG === 'en' ? 'en-GB' : 'fr-FR';
  const date = new Date(img.uploaded_at).toLocaleString(locale);
  document.getElementById('modalDate').textContent = date;
  document.getElementById('modalSize').textContent = formatBytes(img.size_bytes);
  document.getElementById('modalDims').textContent =
    img.width && img.height ? `${img.width}×${img.height}` : '';
  document.getElementById('modalUploader').textContent = img.uploaded_by;

  // Collection display with color
  const colEl = document.getElementById('modalCollection');
  if (img.collection) {
    const { bg, border, text } = collectionColor(img.collection);
    colEl.textContent = img.collection;
    colEl.style.cssText = `background:${bg};border:1px solid ${border};color:${text};border-radius:999px;padding:0.1rem 0.5rem;font-style:normal`;
  } else {
    colEl.textContent = '—';
    colEl.style.cssText = '';
  }
  cancelCollection();

  // Tags
  renderModalTags(currentImageTags);
  cancelTagEdit();

  // Multi-format URLs
  renderModalUrls(img);

  // Reset rename
  cancelName();

  // Prev/Next nav button state
  updateModalNav();

  // Admin-only controls (global admin or collection admin for this image)
  const editable = IS_ADMIN || (img.collection && COLLECTION_ADMIN_FOR.includes(img.collection));
  document.getElementById('modalDeleteWrap').classList.toggle('hidden', !editable);
  document.getElementById('renameBtn').classList.toggle('hidden', !editable);
  document.getElementById('editCollectionBtn').classList.toggle('hidden', !editable);
  document.getElementById('editTagsBtn').classList.toggle('hidden', !editable);

  document.getElementById('imageModal').classList.remove('hidden');
  document.body.style.overflow = 'hidden';
}

function updateModalNav() {
  const prev = document.querySelector('.modal-prev');
  const next = document.querySelector('.modal-next');
  if (prev) prev.disabled = (currentImageIndex <= 0);
  if (next) next.disabled = (currentImageIndex >= renderedImages.length - 1);
}

function navigateModal(delta) {
  const next = currentImageIndex + delta;
  if (next < 0 || next >= renderedImages.length) return;
  openModal(renderedImages[next]);
}

function closeModal() {
  cancelTagEdit(); cancelName(); cancelCollection();
  document.getElementById('imageModal').classList.add('hidden');
  document.body.style.overflow = '';
  currentImageId = null;
  currentImageIndex = -1;
  currentImageTags = [];
  currentImageCollection = null;
}

// ── Multi-format URLs ─────────────────────────────────────────
function renderModalUrls(img) {
  const container = document.getElementById('modalUrls');
  container.innerHTML = '';

  const formats = [];
  const origExt = img.mime_type.split('/')[1].toUpperCase();
  const origLabel = img.width && img.height
    ? `${origExt} · ${img.width}×${img.height} · ${formatBytes(img.size_bytes)}`
    : origExt;
  formats.push({ label: origLabel, badgeClass: 'original', url: img.cdn_url });

  if (img.webp_cdn_url) {
    formats.push({ label: t('modal.webp_label'), badgeClass: 'webp', url: img.webp_cdn_url });
  }
  if (img.thumbnail_cdn_url) {
    formats.push({ label: t('modal.thumb_label'), badgeClass: 'thumb', url: img.thumbnail_cdn_url });
  }

  formats.forEach(({ label, badgeClass, url }) => {
    const row = document.createElement('div');
    row.className = 'url-format-row';
    row.innerHTML = `
      <span class="url-format-badge ${badgeClass}">${escHtml(badgeClass.toUpperCase())}</span>
      <div class="url-row" style="flex:1;display:flex;gap:0.4rem;align-items:center;" title="${escHtml(label)}">
        <input type="text" readonly value="${escHtml(url)}" class="url-input">
        <button class="btn btn-sm btn-primary" onclick="copyUrlFromBtn(this)">${t('modal.copy')}</button>
      </div>`;
    container.appendChild(row);
  });
}

function copyUrlFromBtn(btn) {
  const input = btn.previousElementSibling;
  copyToClipboard(input.value).then(() => {
    const orig = t('modal.copy');
    btn.textContent = t('modal.copied');
    btn.style.cssText = 'background:var(--success);color:#fff;min-width:72px';
    const row = btn.closest('.url-format-row');
    if (row) { row.style.background = 'var(--success-light)'; row.style.borderRadius = '6px'; }
    setTimeout(() => {
      btn.textContent = orig;
      btn.style.cssText = '';
      if (row) row.style.background = '';
    }, 2000);
  });
}

// ── Rename ────────────────────────────────────────────────────
function editName() {
  const input = document.getElementById('renameInput');
  input.value = document.getElementById('modalName').textContent;
  document.getElementById('renameForm').classList.remove('hidden');
  document.getElementById('renameBtn').classList.add('hidden');
  input.focus(); input.select();
}

function cancelName() {
  document.getElementById('renameForm').classList.add('hidden');
  document.getElementById('renameBtn').classList.remove('hidden');
}

async function saveName() {
  const val = document.getElementById('renameInput').value.trim();
  if (!val || !currentImageId) return;
  const btn = document.querySelector('#renameForm .btn-primary');
  btn.disabled = true;
  try {
    const res = await csrfFetch('/api/images/' + currentImageId, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ original_name: val }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.status);
    document.getElementById('modalName').textContent = val;
    cancelName();
    showToast(t('modal.name_saved'));
    fetchGallery();
  } catch (err) {
    showToast(t('modal.error_prefix') + err.message, 'error');
  } finally {
    btn.disabled = false;
  }
}

// ── Collection edit ───────────────────────────────────────────
function editCollection() {
  const input = document.getElementById('collectionEditInput');
  input.value = currentImageCollection || '';
  populateCollectionDatalist(allKnownCollections);
  document.getElementById('collectionEditForm').classList.remove('hidden');
  document.getElementById('editCollectionBtn').classList.add('hidden');
  input.focus();
}

function cancelCollection() {
  document.getElementById('collectionEditForm').classList.add('hidden');
  document.getElementById('editCollectionBtn').classList.remove('hidden');
}

async function saveCollection() {
  if (!currentImageId) return;
  const val = document.getElementById('collectionEditInput').value.trim() || null;
  const btn = document.querySelector('#collectionEditForm .btn-primary');
  btn.disabled = true;
  try {
    const res = await csrfFetch('/api/images/' + currentImageId, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ collection: val }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.status);
    currentImageCollection = val;
    const colEl = document.getElementById('modalCollection');
    if (val) {
      const { bg, border, text } = collectionColor(val);
      colEl.textContent = val;
      colEl.style.cssText = `background:${bg};border:1px solid ${border};color:${text};border-radius:999px;padding:0.1rem 0.5rem;font-style:normal`;
    } else {
      colEl.textContent = '—';
      colEl.style.cssText = '';
    }
    if (val && !allKnownCollections.includes(val)) {
      allKnownCollections.push(val);
      populateCollectionFilter(allKnownCollections);
      populateCollectionDatalist(allKnownCollections);
    }
    cancelCollection();
    showToast(t('modal.collection_saved'));
    fetchGallery();
  } catch (err) {
    showToast(t('modal.error_prefix') + err.message, 'error');
  } finally {
    btn.disabled = false;
  }
}

// ── Tag editing ───────────────────────────────────────────────
function renderModalTags(tags) {
  const el = document.getElementById('modalTags');
  el.innerHTML = tags.length
    ? tags.map(tag => `<span class="tag-chip">${escHtml(tag)}</span>`).join('')
    : `<span class="no-tags">${t('gallery.no_tags')}</span>`;
}

function editTags() {
  document.getElementById('tagsEditInput').value = currentImageTags.join(', ');
  document.getElementById('tagsEditForm').classList.remove('hidden');
  document.getElementById('editTagsBtn').classList.add('hidden');
  document.getElementById('tagsEditInput').focus();
}

function cancelTagEdit() {
  document.getElementById('tagsEditForm').classList.add('hidden');
  document.getElementById('tagsSuggestions').classList.add('hidden');
  document.getElementById('editTagsBtn').classList.remove('hidden');
}

async function saveTags() {
  if (!currentImageId) return;
  const tags = document.getElementById('tagsEditInput').value
    .split(',').map(tag => tag.trim()).filter(Boolean);
  const btn = document.querySelector('#tagsEditForm .btn-primary');
  btn.textContent = t('modal.saving'); btn.disabled = true;
  try {
    const res = await csrfFetch('/api/images/' + currentImageId, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tags }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.status);
    currentImageTags = tags;
    tags.forEach(tag => { if (!allKnownTags.includes(tag)) allKnownTags.push(tag); });
    renderModalTags(tags);
    cancelTagEdit();
    showToast(t('modal.tags_saved'));
    fetchGallery();
  } catch (err) {
    showToast(t('modal.error_prefix') + err.message, 'error');
  } finally {
    btn.textContent = t('modal.save_btn'); btn.disabled = false;
  }
}

// ── Tag autocomplete ──────────────────────────────────────────
function onTagInputChange(e) {
  const lastTag = e.target.value.split(',').pop().trim().toLowerCase();
  const suggestEl = document.getElementById('tagsSuggestions');
  if (!lastTag) { suggestEl.classList.add('hidden'); return; }

  const matches = allKnownTags
    .filter(tag => tag.toLowerCase().startsWith(lastTag) && !currentImageTags.includes(tag))
    .slice(0, 6);

  if (!matches.length) { suggestEl.classList.add('hidden'); return; }
  suggestEl.innerHTML = matches
    .map(tag => `<button type="button" class="suggest-item" onclick="applySuggestion('${escHtml(tag)}')">${escHtml(tag)}</button>`)
    .join('');
  suggestEl.classList.remove('hidden');
}

function applySuggestion(tag) {
  const input = document.getElementById('tagsEditInput');
  const parts = input.value.split(',');
  parts[parts.length - 1] = ' ' + tag;
  input.value = parts.join(',').replace(/^,\s*/, '') + ', ';
  document.getElementById('tagsSuggestions').classList.add('hidden');
  input.focus();
}

// ── Delete ────────────────────────────────────────────────────
async function confirmDelete() {
  if (!currentImageId) return;
  if (!confirm(t('modal.delete_confirm'))) return;
  try {
    const res = await csrfFetch('/api/images/' + currentImageId, { method: 'DELETE' });
    if (res.ok || res.status === 204) {
      closeModal();
      showToast(t('modal.delete_toast'));
      fetchGallery();
    } else {
      const data = await res.json().catch(() => ({}));
      showToast(t('modal.delete_error') + (data.detail || res.status), 'error');
    }
  } catch (err) {
    showToast(t('modal.network_error') + err.message, 'error');
  }
}

// ── Clipboard ─────────────────────────────────────────────────
// ── Quick Copy from Hover ──────────────────────────────────────
function copyUrlQuick(btn, url) {
  copyToClipboard(url).then(() => {
    const origHtml = btn.innerHTML;
    btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"></polyline></svg>';
    btn.classList.add('btn-success', 'glow');
    showToast(t('modal.copied') || 'Copied!');
    setTimeout(() => {
      btn.innerHTML = origHtml;
      btn.classList.remove('btn-success', 'glow');
    }, 2000);
  });
}

function copyToClipboard(text) {
  if (navigator.clipboard && navigator.clipboard.writeText)
    return navigator.clipboard.writeText(text);
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.cssText = 'position:fixed;opacity:0;top:0;left:0';
  document.body.appendChild(ta);
  ta.focus(); ta.select();
  document.execCommand('copy');
  document.body.removeChild(ta);
  return Promise.resolve();
}

// ── Filters reset ─────────────────────────────────────────────
function resetFilters() {
  document.getElementById('searchInput').value = '';
  document.getElementById('dateFrom').value = '';
  document.getElementById('dateTo').value = '';
  document.getElementById('sortBy').value = '-uploaded_at';
  document.getElementById('collectionFilter').value = '';
  currentPage = 1;
  fetchGallery();
}

// ── Helpers ───────────────────────────────────────────────────
function escHtml(str) {
  return String(str).replace(/[&<>"']/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])
  );
}

function formatBytes(b) {
  if (b < 1024) return b + ' B';
  if (b < 1024 * 1024) return (b / 1024).toFixed(1) + ' KB';
  return (b / (1024 * 1024)).toFixed(1) + ' MB';
}
