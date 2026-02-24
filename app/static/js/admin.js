/* admin.js — Super-admin: R2 scan, format generation, catalog reconstruction */

'use strict';

// ── State ──────────────────────────────────────────────────────────────────
let _scanData = null;

// ── DOM helpers ─────────────────────────────────────────────────────────────
const $ = (id) => document.getElementById(id);

function setHidden(el, hidden) {
  el.classList.toggle('hidden', hidden);
}

// ── Scan ────────────────────────────────────────────────────────────────────

async function runScan() {
  const btn = $('scanBtn');
  btn.disabled = true;
  btn.innerHTML = `<span style="opacity:.7">${TR.scanning}</span>`;

  try {
    const res = await fetch('/api/admin/scan');
    if (!res.ok) throw new Error(await res.text());
    _scanData = await res.json();
    renderResults(_scanData);
  } catch (e) {
    showToast(TR.errorScan, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>${TR.btnScan}`;
  }
}

function renderResults(data) {
  // Stats
  $('statR2').textContent      = data.r2_total;
  $('statCatalog').textContent = data.catalog_total;
  $('statMissing').textContent = data.missing_formats.length;
  $('statRecon').textContent   = data.reconstructible.length;
  $('statOrphan').textContent  = data.orphaned_catalog.length;
  setHidden($('statsStrip'), false);

  // Missing formats
  renderMissing(data.missing_formats);

  // Reconstructible
  renderRecon(data.reconstructible);

  // Orphaned catalog
  renderOrphan(data.orphaned_catalog);

  setHidden($('scanResults'), false);
}

// ── Render: missing formats ──────────────────────────────────────────────────

function renderMissing(items) {
  const tbody = $('missingBody');
  tbody.innerHTML = '';

  if (!items.length) {
    setHidden($('missingEmpty'), false);
    setHidden($('sectionMissing').querySelector('.table-wrap'), true);
    $('generateBtn').disabled = true;
    return;
  }
  setHidden($('missingEmpty'), true);
  setHidden($('sectionMissing').querySelector('.table-wrap'), false);
  $('generateBtn').disabled = false;

  items.forEach((img) => {
    const tr = document.createElement('tr');
    const badges = img.missing
      .map((m) => `<span class="badge-missing">${esc(m)}</span>`)
      .join('');
    tr.innerHTML = `
      <td class="col-check"><input type="checkbox" name="missing_id" value="${esc(img.id)}"></td>
      <td>${esc(img.name)}</td>
      <td>${img.collection ? esc(img.collection) : '<span style="color:var(--text-muted)">—</span>'}</td>
      <td>${badges}</td>`;
    tbody.appendChild(tr);
  });
}

// ── Render: reconstructible ──────────────────────────────────────────────────

function renderRecon(items) {
  const tbody = $('reconBody');
  tbody.innerHTML = '';

  if (!items.length) {
    setHidden($('reconEmpty'), false);
    setHidden($('sectionRecon').querySelector('.table-wrap'), true);
    $('reconstructBtn').disabled = true;
    return;
  }
  setHidden($('reconEmpty'), true);
  setHidden($('sectionRecon').querySelector('.table-wrap'), false);
  $('reconstructBtn').disabled = false;

  items.forEach((item) => {
    const tr = document.createElement('tr');
    const hasThumb = item.thumbnail
      ? `<span class="badge-yes">✓ ${TR.yes}</span>`
      : `<span class="badge-no">— ${TR.no}</span>`;
    const hasWebp = item.webp
      ? `<span class="badge-yes">✓ ${TR.yes}</span>`
      : `<span class="badge-no">— ${TR.no}</span>`;
    tr.innerHTML = `
      <td class="col-check"><input type="checkbox" name="recon_uuid" value="${esc(item.uuid)}"></td>
      <td class="key-mono">${esc(item.uuid)}</td>
      <td>${hasThumb}</td>
      <td>${hasWebp}</td>`;
    tbody.appendChild(tr);
  });
}

// ── Render: orphaned catalog ─────────────────────────────────────────────────

function renderOrphan(items) {
  const tbody = $('orphanBody');
  tbody.innerHTML = '';

  if (!items.length) {
    setHidden($('orphanEmpty'), false);
    setHidden($('sectionOrphan').querySelector('.table-wrap'), true);
    return;
  }
  setHidden($('orphanEmpty'), true);
  setHidden($('sectionOrphan').querySelector('.table-wrap'), false);

  items.forEach((img) => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td>${esc(img.name)}</td>
      <td>${img.collection ? esc(img.collection) : '<span style="color:var(--text-muted)">—</span>'}</td>
      <td class="key-mono">${esc(img.r2_key)}</td>`;
    tbody.appendChild(tr);
  });
}

// ── Select all / none ─────────────────────────────────────────────────────────

function selectAll(tableId, checked) {
  document.querySelectorAll(`#${tableId} input[type="checkbox"]`).forEach((cb) => {
    cb.checked = checked;
  });
}

// ── Generate missing formats ─────────────────────────────────────────────────

async function runGenerate() {
  const ids = [...document.querySelectorAll('input[name="missing_id"]:checked')].map((cb) => cb.value);
  if (!ids.length) return;

  const btn = $('generateBtn');
  btn.disabled = true;
  btn.textContent = TR.generating;

  try {
    const res = await csrfFetch('/api/admin/generate-formats', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ image_ids: ids }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    const ok = data.results.filter((r) => r.status === 'ok').length;
    showToast(`${TR.doneGenerated} (${ok}/${ids.length})`, 'success');
    // Re-scan to refresh state
    await runScan();
  } catch {
    showToast(TR.errorGenerate, 'error');
    btn.disabled = false;
    btn.textContent = TR.btnGenerate;
  }
}

// ── Reconstruct catalog entries ──────────────────────────────────────────────

async function runReconstruct() {
  const uuids = [...document.querySelectorAll('input[name="recon_uuid"]:checked')].map((cb) => cb.value);
  if (!uuids.length) return;

  const btn = $('reconstructBtn');
  btn.disabled = true;
  btn.textContent = TR.reconstructing;

  try {
    const res = await csrfFetch('/api/admin/reconstruct', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ uuids }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    const ok = data.results.filter((r) => r.status === 'ok').length;
    showToast(`${TR.doneReconstructed} (${ok}/${uuids.length})`, 'success');
    await runScan();
  } catch {
    showToast(TR.errorReconstruct, 'error');
    btn.disabled = false;
    btn.textContent = TR.btnReconstruct;
  }
}

// ── Audit log ─────────────────────────────────────────────────────────────────

async function loadAudit() {
  const btn = $('refreshAuditBtn');
  if (btn) btn.disabled = true;

  try {
    const res = await fetch('/api/admin/audit?limit=100');
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    renderAudit(data.entries);
  } catch {
    $('auditBody').innerHTML = `<tr><td colspan="4" class="admin-empty">${esc(TR.errorAudit)}</td></tr>`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

function renderAudit(entries) {
  const tbody = $('auditBody');
  tbody.innerHTML = '';

  if (!entries.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="admin-empty">${esc(TR.noAudit)}</td></tr>`;
    return;
  }

  entries.forEach((e) => {
    const tr = document.createElement('tr');
    const details = Object.entries(e)
      .filter(([k]) => !['ts', 'action', 'user'].includes(k))
      .map(([k, v]) => `<span class="audit-detail"><b>${esc(k)}</b>: ${fmtAuditValue(k, v)}</span>`)
      .join('');
    tr.innerHTML = `
      <td class="key-mono" style="white-space:nowrap">${fmtTimestamp(e.ts)}</td>
      <td><span class="audit-action">${esc(e.action)}</span></td>
      <td>${esc(e.user)}</td>
      <td class="audit-details">${details}</td>`;
    tbody.appendChild(tr);
  });
}

function fmtTimestamp(ts) {
  try {
    return new Date(ts).toISOString().replace('T', ' ').slice(0, 19);
  } catch {
    return esc(ts);
  }
}

function fmtAuditValue(key, v) {
  if (v === null || v === undefined) return '<span style="color:var(--text-dim)">—</span>';
  // changes: {field: {from, to}} — render as "field: old → new"
  if (key === 'changes' && typeof v === 'object') {
    return Object.entries(v)
      .map(([field, diff]) => {
        const from = diff.from !== null && diff.from !== undefined ? esc(String(diff.from)) : '<i style="color:var(--text-dim)">∅</i>';
        const to   = diff.to   !== null && diff.to   !== undefined ? esc(String(diff.to))   : '<i style="color:var(--text-dim)">∅</i>';
        return `<span style="white-space:nowrap">${esc(field)}: ${from} → ${to}</span>`;
      })
      .join(', ');
  }
  // Arrays: join with comma
  if (Array.isArray(v)) return esc(v.join(', '));
  // Plain objects: key=value pairs
  if (typeof v === 'object') {
    return Object.entries(v).map(([k2, v2]) => `${esc(k2)}=${esc(String(v2))}`).join(', ');
  }
  return esc(String(v));
}

// ── Soft-deleted images ───────────────────────────────────────────────────────

async function loadDeleted() {
  const btn = $('refreshDeletedBtn');
  if (btn) btn.disabled = true;

  try {
    const res = await fetch('/api/admin/deleted');
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    renderDeleted(data.images || []);
  } catch {
    $('deletedBody').innerHTML = `<tr><td colspan="4" class="admin-empty">${esc(TR.errorDeleted)}</td></tr>`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

function renderDeleted(items) {
  const tbody = $('deletedBody');
  const tableWrap = $('deletedTableWrap');
  const emptyMsg = $('deletedEmpty');

  tbody.innerHTML = '';

  if (!items.length) {
    setHidden(tableWrap, true);
    setHidden(emptyMsg, false);
    $('purgeR2Btn').disabled = true;
    $('purgeAllBtn').disabled = true;
    return;
  }

  setHidden(tableWrap, false);
  setHidden(emptyMsg, true);
  $('purgeR2Btn').disabled = false;
  $('purgeAllBtn').disabled = false;

  items.forEach((img) => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td class="col-check"><input type="checkbox" name="deleted_id" value="${esc(img.id)}"></td>
      <td>${esc(img.original_name || img.id)}</td>
      <td>${img.collection ? esc(img.collection) : '<span style="color:var(--text-muted)">—</span>'}</td>
      <td class="key-mono" style="white-space:nowrap">${fmtTimestamp(img.deleted_at)}</td>`;
    tbody.appendChild(tr);
  });
}

async function runPurge(purgeAll) {
  const ids = [...document.querySelectorAll('input[name="deleted_id"]:checked')].map((cb) => cb.value);
  if (!ids.length) return;

  const btn = purgeAll ? $('purgeAllBtn') : $('purgeR2Btn');
  const otherBtn = purgeAll ? $('purgeR2Btn') : $('purgeAllBtn');
  btn.disabled = true;
  otherBtn.disabled = true;
  btn.textContent = TR.purging;

  try {
    const res = await csrfFetch('/api/admin/hard-delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ image_ids: ids, purge_catalog: purgeAll }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    const ok = data.results.filter((r) => r.status === 'ok').length;
    showToast(`${purgeAll ? TR.donePurgeAll : TR.donePurgeR2} (${ok}/${ids.length})`, 'success');
    await loadDeleted();
  } catch {
    showToast(TR.errorPurge, 'error');
    btn.disabled = false;
    otherBtn.disabled = false;
    btn.textContent = purgeAll ? TR.btnPurgeAll : TR.btnPurgeR2;
  }
}

// Auto-load audit log and deleted images on page load
document.addEventListener('DOMContentLoaded', () => {
  loadAudit();
  loadDeleted();
});

// ── Utilities ─────────────────────────────────────────────────────────────────

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
