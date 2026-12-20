const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[c]));

// Urutan indeks 0..5 sesuai src/model.rs: ["etanol", "etilena", "amonia", "asetaldehida", "aseton", "toluena"]
const GAS_META = [
    { idx: 0, key: 'etanol',       name: 'Ethanol',      formula: 'C₂H₅OH',  short: 'EtOH', color: '#3182ce' },
    { idx: 1, key: 'etilena',      name: 'Ethylene',     formula: 'C₂H₄',    short: 'C₂H₄', color: '#805ad5' },
    { idx: 2, key: 'amonia',       name: 'Ammonia',      formula: 'NH₃',     short: 'NH₃',  color: '#38a169' },
    { idx: 3, key: 'asetaldehida', name: 'Acetaldehyde', formula: 'CH₃CHO',  short: 'MeCH', color: '#dd6b20' },
    { idx: 4, key: 'aseton',       name: 'Acetone',      formula: 'C₃H₆O',   short: 'Ace',  color: '#319795' },
    { idx: 5, key: 'toluena',      name: 'Toluene',      formula: 'C₇H₈',    short: 'Tol',  color: '#e53e3e' }
];

const GAS_BY_KEY = Object.fromEntries(GAS_META.map((g) => [g.key, g]));

const DLQ_DISPLAY = {
    json_tidak_sah: 'invalid_json',
    versi_tidak_dikenal: 'unknown_schema_version',
    id_tidak_cocok: 'device_id_mismatch',
    terlalu_besar: 'payload_too_large',
    tipe_salah: 'invalid_field_type',
    subtopik_tidak_dikenal: 'unknown_subtopic'
};
const SEVERITY_DISPLAY = {
    kritis: 'critical',
    peringatan: 'warning',
    info: 'info'
};

const fmtGas = (lbl) => {
    const g = GAS_BY_KEY[String(lbl ?? '').toLowerCase()];
    return g ? g.name : (lbl || '--');
};
const fmtDlqReason = (r) => {
    const s = String(r ?? '');
    if (s.startsWith('medan_hilang:')) return 'missing_field:' + s.slice('medan_hilang:'.length);
    return DLQ_DISPLAY[s] || s;
};
const fmtSeverity = (t) => SEVERITY_DISPLAY[String(t ?? '').toLowerCase()] || t || 'info';

// --- 1. CHART.JS SETUP (Original Theme + Per-Gas Mode) ---
const ctx = document.getElementById('sensorChart').getContext('2d');
const gradient = ctx.createLinearGradient(0, 0, 0, 350);
gradient.addColorStop(0, 'rgba(49, 130, 206, 0.45)');
gradient.addColorStop(1, 'rgba(49, 130, 206, 0.0)');

const sensorChart = new Chart(ctx, {
    type: 'line',
    data: {
        labels: [],
        datasets: []
    },
    options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
            legend: { labels: { font: { family: 'Outfit' }, color: '#4a5568' } }
        },
        scales: {
            x: { grid: { display: false }, ticks: { font: { family: 'Outfit' }, color: '#718096' } },
            y: {
                position: 'left',
                min: 0,
                max: 100,
                grid: { color: 'rgba(0,0,0,0.05)' },
                ticks: { font: { family: 'Outfit' }, color: '#3182ce' }
            },
            y1: {
                position: 'right',
                min: 0,
                display: true,
                grid: { drawOnChartArea: false },
                ticks: { font: { family: 'Outfit' }, color: '#ed8936' }
            }
        }
    }
});

let cachedTelemetry = [];
let cachedHistoryRows = [];
let chartMode = 'overall'; // 'overall' | 'pergas'
let selectedGasKey = '';   // '' = all gases, or 'etanol'..'toluena'

function renderStateBadge(status, alasan) {
    if (status === 'online') return '<span class="badge b-online">Online (boot)</span>';
    if (alasan === 'shutdown') return '<span class="badge b-shutdown">Graceful Offline (shutdown)</span>';
    return '<span class="badge b-will">Connection Lost (will)</span>';
}

function formatUtcShort(iso) {
    if (!iso) return '--';
    return iso.replace('T', ' ').replace(/\.\d+Z$/, 'Z');
}

function setSelectedGas(gasKey) {
    selectedGasKey = (selectedGasKey === gasKey) ? '' : gasKey;
    document.getElementById('history-gas').value = selectedGasKey;
    document.getElementById('btn-gas-all').classList.toggle('active', selectedGasKey === '');
    if (selectedGasKey) {
        chartMode = 'pergas';
        syncChartModeButtons();
    }
    renderGasCards();
    renderChart();
    renderHistoryTable();
}

function syncChartModeButtons() {
    document.getElementById('btn-chart-overall').classList.toggle('active', chartMode === 'overall');
    document.getElementById('btn-chart-pergas').classList.toggle('active', chartMode === 'pergas');
}

function renderGasCards() {
    const grid = document.getElementById('gas-cards-grid');
    const latest = cachedTelemetry[0] || null;
    const totalRows = cachedTelemetry.length;

    grid.innerHTML = GAS_META.map((g) => {
        const liveProb = (latest && Array.isArray(latest.skor) && latest.skor.length > g.idx)
            ? Math.max(0, Math.min(100, latest.skor[g.idx] * 100))
            : 0;
        const isDetected = latest && String(latest.label ?? '').toLowerCase() === g.key;
        const isSelected = selectedGasKey === g.key;

        const matching = cachedTelemetry.filter((r) => String(r.label ?? '').toLowerCase() === g.key);
        const count = matching.length;
        const sharePct = totalRows > 0 ? Math.round((count / totalRows) * 100) : 0;
        const avgConf = count > 0
            ? (matching.reduce((acc, r) => {
                const s = (Array.isArray(r.skor) && r.skor.length > g.idx) ? r.skor[g.idx] * 100 : 0;
                return acc + s;
            }, 0) / count).toFixed(1) + '%'
            : '--';
        const lastSeen = count > 0 ? (matching[0].ts_received || '').slice(11, 19) + ' UTC' : 'Not seen';

        return `
            <div class="gas-item-card ${isDetected ? 'is-detected' : ''} ${isSelected ? 'is-selected' : ''}"
                 style="--gas-color: ${g.color};"
                 data-gas-key="${g.key}">
                <div class="gas-top-row">
                    <div class="gas-title-wrap">
                        <div class="gas-dot-icon">${g.short}</div>
                        <div>
                            <div class="gas-name">${g.name}</div>
                            <div class="gas-formula">${g.formula} · Class #${g.idx}</div>
                        </div>
                    </div>
                    ${isDetected
                        ? '<span class="badge b-online">DETECTED</span>'
                        : '<span class="badge b-shutdown">Standby</span>'}
                </div>
                <div class="gas-prob-row">
                    <span class="gas-prob-val">${liveProb.toFixed(1)}%</span>
                    <span class="gas-prob-lbl">Live probability</span>
                </div>
                <div class="gas-bar-track">
                    <div class="gas-bar-fill" style="width: ${liveProb.toFixed(1)}%;"></div>
                </div>
                <div class="gas-meta-row">
                    <span><strong>${count}</strong> hits (${sharePct}%) · Avg ${avgConf}</span>
                    <span>${esc(lastSeen)}</span>
                </div>
            </div>`;
    }).join('');

    grid.querySelectorAll('.gas-item-card').forEach((el) => {
        el.addEventListener('click', () => setSelectedGas(el.getAttribute('data-gas-key') || ''));
    });
}

function renderChart() {
    const hours = document.getElementById('filter-hours').value;
    const includeSyn = document.getElementById('filter-synthetic').checked;
    const chartSlice = cachedTelemetry.slice(0, 50);
    const ordered = [...chartSlice].reverse();
    sensorChart.data.labels = ordered.map((r) => (r.ts_received || '').slice(11, 19));

    if (chartMode === 'overall') {
        document.getElementById('chart-title').textContent = 'D3 — Inference Confidence & Latency Trend';
        sensorChart.options.scales.y1.display = true;
        sensorChart.data.datasets = [
            {
                label: 'Confidence Score (%)',
                borderColor: '#3182ce',
                backgroundColor: gradient,
                data: ordered.map((r) =>
                    Array.isArray(r.skor) && r.skor.length ? +(Math.max(...r.skor) * 100).toFixed(2) : 0
                ),
                fill: true,
                tension: 0.35,
                borderWidth: 2,
                pointBackgroundColor: '#3182ce',
                pointBorderColor: '#fff',
                pointBorderWidth: 2,
                pointRadius: 3,
                yAxisID: 'y'
            },
            {
                label: 'Latency (ms)',
                borderColor: '#ed8936',
                borderDash: [5, 4],
                data: ordered.map((r) => +(r.latensi_inferensi_us / 1000).toFixed(3)),
                fill: false,
                tension: 0.35,
                borderWidth: 2,
                pointRadius: 2,
                yAxisID: 'y1'
            }
        ];
    } else {
        const activeMeta = selectedGasKey
            ? GAS_META.filter((g) => g.key === selectedGasKey)
            : GAS_META;
        document.getElementById('chart-title').textContent = selectedGasKey
            ? `D3 — ${GAS_BY_KEY[selectedGasKey].name} (${GAS_BY_KEY[selectedGasKey].formula}) Probability Trend`
            : 'D3 — All 6 Gases Probability Trend (%)';
        sensorChart.options.scales.y1.display = false;
        sensorChart.data.datasets = activeMeta.map((g) => ({
            label: `${g.name} (${g.formula}) %`,
            borderColor: g.color,
            backgroundColor: g.color + '22',
            data: ordered.map((r) =>
                (Array.isArray(r.skor) && r.skor.length > g.idx)
                    ? +(r.skor[g.idx] * 100).toFixed(2)
                    : 0
            ),
            fill: activeMeta.length === 1,
            tension: 0.35,
            borderWidth: 2,
            pointRadius: activeMeta.length === 1 ? 3 : 2,
            yAxisID: 'y'
        }));
    }

    sensorChart.update('none');
    document.getElementById('chart-meta').textContent =
        `${chartSlice.length} samples (${hours}h, synthetic=${includeSyn})`;
}

function renderHistoryTable() {
    const tblHistory = document.getElementById('tbl-history');
    const gasFilter = document.getElementById('history-gas').value;
    const query = (document.getElementById('history-search').value || '').trim().toLowerCase();

    const filtered = cachedHistoryRows.filter((r) => {
        if (gasFilter && String(r.label ?? '').toLowerCase() !== gasFilter) return false;
        if (!query) return true;
        return [r.device_id, r.label, fmtGas(r.label), r.fw_version, r.mode, r.sumber_cuplikan, r.ts_received]
            .some((v) => String(v ?? '').toLowerCase().includes(query));
    });

    document.getElementById('history-meta').textContent =
        (gasFilter || query)
            ? `${filtered.length} / ${cachedHistoryRows.length} rows`
            : `${filtered.length} rows`;

    tblHistory.innerHTML = filtered.length ? filtered.map((r) => {
        const g = GAS_BY_KEY[String(r.label ?? '').toLowerCase()];
        const badgeStyle = g
            ? `background:${g.color}22; color:${g.color};`
            : '';
        const labelText = g ? `${g.name} (${g.formula})` : fmtGas(r.label);
        const conf = Array.isArray(r.skor) && r.skor.length
            ? (Math.max(...r.skor) * 100).toFixed(1) + '%'
            : '--';
        const breakdownTitle = Array.isArray(r.skor) && r.skor.length === 6
            ? GAS_META.map((m) => `${m.name}: ${(r.skor[m.idx] * 100).toFixed(1)}%`).join(' | ')
            : '';
        const latMs = (r.latensi_inferensi_us / 1000).toFixed(2);
        const modeBadges = `<span class="badge b-info">${esc(r.mode)}</span>` +
            (r.synthetic ? ' <span class="badge b-warn">synthetic</span>' : '');
        return `
            <tr title="${esc(breakdownTitle)}">
                <td><code>${esc(formatUtcShort(r.ts_received))}</code></td>
                <td><code>${esc(r.device_id)}</code></td>
                <td><span class="badge b-online" style="${badgeStyle}">${esc(labelText)}</span></td>
                <td><strong>${conf}</strong></td>
                <td>${latMs} ms <span class="text-muted">(${r.latensi_inferensi_us} µs)</span></td>
                <td><code>${esc(r.fw_version)}</code></td>
                <td>${modeBadges}</td>
                <td><code>${esc((r.sumber_cuplikan ?? '--').replace(':baris', ':row'))}</code></td>
            </tr>`;
    }).join('') : '<tr><td colspan="8" class="text-muted">No matching telemetry records found.</td></tr>';
}

async function fetchJson(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`${url} -> HTTP ${res.status}`);
    return res.json();
}

async function refreshAll() {
    const hours = document.getElementById('filter-hours').value;
    const includeSyn = document.getElementById('filter-synthetic').checked;
    const historyLimit = Number(document.getElementById('history-limit').value) || 50;
    const fetchLimit = Math.max(100, historyLimit);

    try {
        const [stats, devices, telemetry, ota, alarms, dlq] = await Promise.all([
            fetchJson('/api/v1/ingestion/stats'),
            fetchJson('/api/v1/devices'),
            fetchJson(`/api/v1/telemetry?hours=${hours}&include_synthetic=${includeSyn}&limit=${fetchLimit}`),
            fetchJson('/api/v1/ota/campaigns'),
            fetchJson('/api/v1/alarms'),
            fetchJson('/api/v1/dead-letters')
        ]);

        cachedTelemetry = telemetry;
        cachedHistoryRows = telemetry.slice(0, historyLimit);

        // D5: Ingestion KPI
        const tot = stats.total || { diterima: 0, ditolak: 0, duplikat: 0 };
        document.getElementById('val-ingestion').textContent = `${tot.diterima} / ${tot.ditolak} / ${tot.duplikat}`;

        // Header status & KPI from latest telemetry
        if (telemetry.length > 0) {
            const latest = telemetry[0];
            const maxScore = Array.isArray(latest.skor) && latest.skor.length
                ? (Math.max(...latest.skor) * 100).toFixed(1) + '%'
                : '--';
            document.getElementById('val-label').textContent = `${fmtGas(latest.label)} (${maxScore})`;
            document.getElementById('val-inference').textContent = `${(latest.latensi_inferensi_us / 1000).toFixed(2)} ms`;
            document.getElementById('val-firmware').textContent = latest.fw_version || '--';
        }
        if (devices.length > 0) {
            const d0 = devices[0];
            document.getElementById('connection-status').textContent =
                d0.status === 'online'
                    ? `Edge Online · ${d0.device_id}`
                    : `Offline (${d0.alasan}) · ${d0.device_id}`;
        }

        // 6-Gas Channels Cards, Chart, and History Table
        renderGasCards();
        renderChart();
        renderHistoryTable();

        // D1 & D2: Devices
        const tblDev = document.getElementById('tbl-devices');
        tblDev.innerHTML = devices.length ? devices.map((d) => `
            <tr>
                <td><code>${esc(d.device_id)}</code></td>
                <td>${esc(d.tenant)}</td>
                <td>${renderStateBadge(d.status, d.alasan)}</td>
                <td><code>${esc(d.fw_version)}</code></td>
                <td>${esc(d.slot_aktif)}</td>
                <td>${esc(d.mode)}</td>
                <td>${esc(formatUtcShort(d.last_seen_utc))}</td>
            </tr>`).join('') : '<tr><td colspan="7" class="text-muted">No devices have reported state/online yet.</td></tr>';

        // D4: OTA Campaigns
        const tblOta = document.getElementById('tbl-ota');
        tblOta.innerHTML = ota.length ? ota.map((c) => `
            <tr>
                <td><code>${esc(c.campaign_id)}</code></td>
                <td><code>${esc(c.device_id)}</code></td>
                <td>${esc(c.fw_version)}</td>
                <td>${esc(c.state_terakhir)} ${c.mandek ? '<span class="badge b-will">STALLED</span>' : ''}</td>
                <td>${c.chunk_diterima}/${c.chunk_total}</td>
                <td>${c.lama_detik}s</td>
            </tr>`).join('') : '<tr><td colspan="6" class="text-muted">No OTA campaigns recorded yet.</td></tr>';

        // D6: Alarms
        const tblAlarm = document.getElementById('tbl-alarms');
        tblAlarm.innerHTML = alarms.length ? alarms.map((a) => {
            const cls = a.tingkat === 'kritis' ? 'b-will' : (a.tingkat === 'peringatan' ? 'b-warn' : 'b-info');
            const jenisEn = a.jenis === 'latensi_tinggi' ? 'high_latency' : a.jenis;
            return `
                <tr>
                    <td>${esc(formatUtcShort(a.ts_received))}</td>
                    <td><code>${esc(a.device_id)}</code></td>
                    <td><span class="badge ${cls}">${esc(fmtSeverity(a.tingkat))}</span></td>
                    <td><code>${esc(jenisEn)}</code></td>
                    <td>${a.nilai_pemicu} / ${a.ambang}</td>
                    <td>${esc(a.pesan)}</td>
                </tr>`;
        }).join('') : '<tr><td colspan="6" class="text-muted">No alarms recorded.</td></tr>';

        // D5: Dead Letter Queue
        const tblDlq = document.getElementById('tbl-dlq');
        tblDlq.innerHTML = dlq.length ? dlq.slice(0, 12).map((d) => `
            <tr>
                <td>${d.id}</td>
                <td>${esc(formatUtcShort(d.ts_received))}</td>
                <td><code>${esc(d.topic)}</code></td>
                <td><span class="badge b-will">${esc(fmtDlqReason(d.alasan))}</span></td>
                <td><code>${esc((d.raw_payload || '').slice(0, 80))}</code></td>
            </tr>`).join('') : '<tr><td colspan="5" class="text-muted">No rejected messages.</td></tr>';
    } catch (err) {
        console.error('Failed to refresh dashboard:', err);
    }
}

document.getElementById('btn-gas-all').addEventListener('click', () => {
    selectedGasKey = '';
    document.getElementById('history-gas').value = '';
    document.getElementById('btn-gas-all').classList.add('active');
    renderGasCards();
    renderChart();
    renderHistoryTable();
});

document.getElementById('btn-chart-overall').addEventListener('click', () => {
    chartMode = 'overall';
    syncChartModeButtons();
    renderChart();
});

document.getElementById('btn-chart-pergas').addEventListener('click', () => {
    chartMode = 'pergas';
    syncChartModeButtons();
    renderChart();
});

document.getElementById('history-gas').addEventListener('change', (e) => {
    selectedGasKey = e.target.value;
    document.getElementById('btn-gas-all').classList.toggle('active', selectedGasKey === '');
    renderGasCards();
    if (chartMode === 'pergas') renderChart();
    renderHistoryTable();
});

document.getElementById('firmware-file').addEventListener('change', (e) => {
    const f = e.target.files[0];
    document.getElementById('file-label-text').innerHTML = f
        ? `<i class="fa-solid fa-file-code"></i> ${esc(f.name)}`
        : '<i class="fa-solid fa-file-code"></i> Choose Firmware (.bin)';
});

document.getElementById('btn-upload-ota').addEventListener('click', async () => {
    const file = document.getElementById('firmware-file').files[0];
    const version = document.getElementById('ota-version').value.trim();
    const msg = document.getElementById('ota-status-msg');
    if (!file || !version) {
        msg.textContent = 'Please enter a version and select a .bin file first.';
        return;
    }
    const fd = new FormData();
    fd.append('device_id', 'g01-b01');
    fd.append('version', version);
    fd.append('file', file);
    msg.textContent = 'Uploading firmware...';
    try {
        const res = await fetch('/api/ota/upload', { method: 'POST', body: fd });
        msg.textContent = res.ok
            ? `OTA v${version} dispatched successfully.`
            : `Upload failed (HTTP ${res.status}).`;
        refreshAll();
    } catch (err) {
        msg.textContent = `Error: ${err.message}`;
    }
});

document.getElementById('btn-generate-pdf').addEventListener('click', async () => {
    const btn = document.getElementById('btn-generate-pdf');
    const origHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Generating...';
    try {
        const today = new Date().toISOString().slice(0, 10);
        const res = await fetch(`/api/v1/report/pdf?awal=2026-12-01&akhir=${today}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `iot5_report_${today}.pdf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    } catch (err) {
        alert(`Failed to generate PDF: ${err.message}`);
    } finally {
        btn.disabled = false;
        btn.innerHTML = origHtml;
    }
});

document.getElementById('btn-refresh').addEventListener('click', refreshAll);
document.getElementById('filter-hours').addEventListener('change', refreshAll);
document.getElementById('filter-synthetic').addEventListener('change', refreshAll);
document.getElementById('history-limit').addEventListener('change', refreshAll);
document.getElementById('history-search').addEventListener('input', renderHistoryTable);

refreshAll();
setInterval(refreshAll, 5000);
