/* dashboard.js — Cloudflare Analytics Dashboard */

'use strict';

let _currentDays = 30;
let _chart = null;
let _overviewData = null;   // last loaded overview payload
let _selectedPath = null;   // currently filtered path (null = overview)

// ── Init ──────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => loadData(30));

// ── Period selector ───────────────────────────────────────────────────────────
function setPeriod(days) {
  if (days === _currentDays) return;
  _currentDays = days;
  document.querySelectorAll('.period-btn:not(#btnBackOverview)').forEach((btn) => {
    btn.classList.toggle('active', Number(btn.dataset.days) === days);
  });
  loadData(days);
}

// ── Data fetching ─────────────────────────────────────────────────────────────
async function loadData(days) {
  document.getElementById('loadingState').classList.remove('hidden');
  document.getElementById('dashContent').classList.add('hidden');
  document.getElementById('notConfigured').classList.add('hidden');

  try {
    const res = await fetch(`/api/analytics?days=${days}`);
    if (res.status === 503) {
      document.getElementById('loadingState').classList.add('hidden');
      document.getElementById('notConfigured').classList.remove('hidden');
      return;
    }
    if (!res.ok) {
      const body = await res.text();
      throw new Error(`HTTP ${res.status}: ${body}`);
    }
    const data = await res.json();
    _overviewData = data;
    render(data);
  } catch (err) {
    document.getElementById('loadingState').classList.add('hidden');
    console.error('Analytics load error:', err);
    showToast('Error loading analytics: ' + (err?.message || String(err)), 'error', 8000);
  }
}

// ── Render ────────────────────────────────────────────────────────────────────
function render(data) {
  _resetChartState();
  renderStats(data.summary, data.countries.length);
  renderChart(data.daily);
  renderTopImages(data.top_paths);
  renderCountries(data.countries);
  document.getElementById('loadingState').classList.add('hidden');
  document.getElementById('dashContent').classList.remove('hidden');
}

function renderStats(summary, countryCount) {
  document.getElementById('dStatReq').textContent      = fmtNum(summary.total_requests);
  document.getElementById('dStatBw').textContent       = fmtBytes(summary.total_bytes);
  document.getElementById('dStatCache').textContent    = summary.cache_hit_rate + '%';
  document.getElementById('dStatCountries').textContent = countryCount;
}

// ── Traffic chart (Chart.js) ──────────────────────────────────────────────────
function renderChart(daily) {
  const labels   = daily.map((d) => fmtDate(d.date));
  const requests = daily.map((d) => d.requests);
  const cached   = daily.map((d) => d.cached_requests);

  const sparse = daily.length > 30;
  const cfg    = _chartTheme();

  if (_chart) _chart.destroy();

  const ctx = document.getElementById('trafficChart').getContext('2d');
  _chart = new Chart(ctx, {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: TR_DASH.legendTotal,
          data: requests,
          borderColor: '#0d9488',
          backgroundColor: 'rgba(13,148,136,0.08)',
          borderWidth: 2,
          pointRadius: sparse ? 0 : 3,
          pointHoverRadius: 5,
          tension: 0.35,
          fill: true,
        },
        {
          label: TR_DASH.legendCached,
          data: cached,
          borderColor: '#3b82f6',
          backgroundColor: 'rgba(59,130,246,0.06)',
          borderWidth: 2,
          pointRadius: sparse ? 0 : 3,
          pointHoverRadius: 5,
          tension: 0.35,
          fill: true,
        },
      ],
    },
    options: _chartOptions(cfg),
  });
}

function renderChartHourly(hourly, name) {
  const labels   = hourly.map((h) => {
    const d = new Date(h.hour);
    return d.toLocaleTimeString(LANG === 'fr' ? 'fr-FR' : 'en-US', {
      hour: '2-digit', minute: '2-digit', timeZone: 'UTC',
    });
  });
  const requests = hourly.map((h) => h.requests);
  const cfg      = _chartTheme();

  if (_chart) _chart.destroy();

  const ctx = document.getElementById('trafficChart').getContext('2d');
  _chart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: name,
        data: requests,
        backgroundColor: 'rgba(244,129,32,0.55)',
        borderColor: '#F48120',
        borderWidth: 1,
        borderRadius: 3,
      }],
    },
    options: _chartOptions(cfg),
  });
}

function _chartTheme() {
  const isDark = document.documentElement.dataset.theme !== 'light';
  return {
    grid:     isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)',
    tick:     isDark ? 'rgba(255,255,255,0.35)' : 'rgba(0,0,0,0.4)',
    ttBg:     isDark ? '#1a1f2e' : '#fff',
    ttText:   isDark ? '#fff' : '#111',
    ttMuted:  isDark ? 'rgba(255,255,255,0.6)' : 'rgba(0,0,0,0.55)',
    ttBorder: isDark ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.08)',
  };
}

function _chartOptions(cfg) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: { display: false },
      tooltip: {
        backgroundColor: cfg.ttBg,
        titleColor: cfg.ttText,
        bodyColor: cfg.ttMuted,
        borderColor: cfg.ttBorder,
        borderWidth: 1,
        padding: 10,
        callbacks: { label: (ctx) => ` ${ctx.dataset.label}: ${fmtNum(ctx.raw)}` },
      },
    },
    scales: {
      x: { grid: { color: cfg.grid }, ticks: { color: cfg.tick, maxTicksLimit: 12, font: { size: 11 } } },
      y: { grid: { color: cfg.grid }, ticks: { color: cfg.tick, font: { size: 11 }, callback: fmtNum }, beginAtZero: true },
    },
  };
}

// ── Path drill-down ───────────────────────────────────────────────────────────
async function loadPathDetail(path, name) {
  _selectedPath = path;

  // Highlight selected row
  document.querySelectorAll('#topImagesBody tr').forEach((row) => {
    row.classList.toggle('row-selected', row.dataset.path === path);
  });

  // Switch chart header to detail mode
  document.getElementById('chartTitle').textContent = name;
  document.getElementById('chartLegend').classList.add('hidden');
  document.getElementById('btnBackOverview').classList.remove('hidden');

  try {
    const res = await fetch(`/api/analytics/path-detail?path=${encodeURIComponent(path)}`);
    if (!res.ok) throw new Error(await res.text());
    const detail = await res.json();
    renderChartHourly(detail.hourly, name);
    renderCountries(detail.countries || []);
  } catch (err) {
    console.error('Path detail error:', err);
    showToast('Error: ' + (err?.message || String(err)), 'error', 5000);
    resetToOverview();
  }
}

function resetToOverview() {
  _selectedPath = null;
  _resetChartState();
  if (_overviewData) {
    renderChart(_overviewData.daily);
    renderCountries(_overviewData.countries);
  }
}

function _resetChartState() {
  _selectedPath = null;
  document.getElementById('btnBackOverview')?.classList.add('hidden');
  document.getElementById('chartLegend')?.classList.remove('hidden');
  const title = document.getElementById('chartTitle');
  if (title) title.textContent = TR_DASH.chartTitle;
  document.querySelectorAll('#topImagesBody tr').forEach((r) => r.classList.remove('row-selected'));
}

// ── Top images table ──────────────────────────────────────────────────────────
function renderTopImages(paths) {
  const tbody = document.getElementById('topImagesBody');
  const empty = document.getElementById('topImagesEmpty');
  tbody.innerHTML = '';

  if (!paths.length) {
    empty.classList.remove('hidden');
    return;
  }
  empty.classList.add('hidden');

  paths.forEach((item) => {
    const tr    = document.createElement('tr');
    const name  = item.name || item.path.split('/').pop();
    tr.dataset.path = item.path;
    tr.onclick = () => loadPathDetail(item.path, name);

    const thumb = item.thumbnail_cdn_url
      ? `<img src="${esc(item.thumbnail_cdn_url)}" class="thumb-mini" loading="lazy" alt="">`
      : `<div class="thumb-placeholder">
           <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" opacity=".4">
             <rect x="3" y="3" width="18" height="18" rx="2"/>
             <circle cx="8.5" cy="8.5" r="1.5"/>
             <polyline points="21 15 16 10 5 21"/>
           </svg>
         </div>`;
    tr.innerHTML = `
      <td>${thumb}</td>
      <td>
        <div style="font-size:0.82rem;color:var(--text);font-weight:500">${esc(name)}</div>
        ${item.collection ? `<div style="font-size:0.72rem;color:var(--text-muted)">${esc(item.collection)}</div>` : ''}
      </td>
      <td class="req-count">${fmtNum(item.requests)}</td>`;
    tbody.appendChild(tr);
  });
}

// ── Countries ─────────────────────────────────────────────────────────────────
function renderCountries(countries) {
  const list  = document.getElementById('countriesList');
  const empty = document.getElementById('countriesEmpty');
  list.innerHTML = '';

  if (!countries.length) {
    empty.classList.remove('hidden');
    return;
  }
  empty.classList.add('hidden');

  const max = countries[0]?.requests || 1;
  countries.forEach((c) => {
    const pct = Math.round((c.requests / max) * 100);
    const div = document.createElement('div');
    div.className = 'country-row';
    div.innerHTML = `
      <span class="country-name">${esc(c.country)}</span>
      <div class="country-bar-wrap">
        <div class="country-bar" style="width:${pct}%"></div>
      </div>
      <span class="country-count">${fmtNum(c.requests)}</span>`;
    list.appendChild(div);
  });
}

// ── Formatters ────────────────────────────────────────────────────────────────
function fmtNum(n) {
  if (n === null || n === undefined) return '—';
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M';
  if (n >= 1_000)     return (n / 1_000).toFixed(1) + 'K';
  return String(n);
}

function fmtBytes(b) {
  if (b === null || b === undefined) return '—';
  if (b >= 1e9) return (b / 1e9).toFixed(1) + ' GB';
  if (b >= 1e6) return (b / 1e6).toFixed(1) + ' MB';
  if (b >= 1e3) return (b / 1e3).toFixed(1) + ' KB';
  return b + ' B';
}

function fmtDate(dateStr) {
  const d = new Date(dateStr + 'T00:00:00Z');
  return d.toLocaleDateString(LANG === 'fr' ? 'fr-FR' : 'en-US', {
    month: 'short', day: 'numeric', timeZone: 'UTC',
  });
}

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
