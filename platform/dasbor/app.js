const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[c]));

// --- 1. SETUP GRAFIK DENGAN CHART.JS (Gaya Asli) ---
const ctx = document.getElementById('sensorChart').getContext('2d');
const gradient = ctx.createLinearGradient(0, 0, 0, 350);
gradient.addColorStop(0, 'rgba(49, 130, 206, 0.45)');
gradient.addColorStop(1, 'rgba(49, 130, 206, 0.0)');

const sensorChart = new Chart(ctx, {
    type: 'line',
    data: {
        labels: [],
        datasets: [
            {
                label: 'Confidence Score (%)',
                borderColor: '#3182ce',
                backgroundColor: gradient,
                data: [],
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
                label: 'Latensi (ms)',
                borderColor: '#ed8936',
                borderDash: [5, 4],
                data: [],
                fill: false,
                tension: 0.35,
                borderWidth: 2,
                pointRadius: 2,
                yAxisID: 'y1'
            }
        ]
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
                grid: { drawOnChartArea: false },
                ticks: { font: { family: 'Outfit' }, color: '#ed8936' }
            }
        }
    }
});

function renderStateBadge(status, alasan) {
    if (status === 'online') return '<span class="badge b-online">Daring (boot)</span>';
    if (alasan === 'shutdown') return '<span class="badge b-shutdown">Luring Terkendali (shutdown)</span>';
    return '<span class="badge b-will">Hilang Kontak (will)</span>';
}

async function fetchJson(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`${url} -> HTTP ${res.status}`);
    return res.json();
}

async function refreshAll() {
    const hours = document.getElementById('filter-hours').value;
    const includeSyn = document.getElementById('filter-synthetic').checked;

    try {
        const [stats, devices, telemetry, ota, alarms, dlq] = await Promise.all([
            fetchJson('/api/v1/ingestion/stats'),
            fetchJson('/api/v1/devices'),
            fetchJson(`/api/v1/telemetry?hours=${hours}&include_synthetic=${includeSyn}&limit=50`),
            fetchJson('/api/v1/ota/campaigns'),
            fetchJson('/api/v1/alarms'),
            fetchJson('/api/v1/dead-letters')
        ]);

        // D5: KPI Ingestion
        const tot = stats.total || { diterima: 0, ditolak: 0, duplikat: 0 };
        document.getElementById('val-ingestion').textContent = `${tot.diterima} / ${tot.ditolak} / ${tot.duplikat}`;

        // Header status & KPI dari telemetri terbaru
        if (telemetry.length > 0) {
            const latest = telemetry[0];
            const maxScore = Array.isArray(latest.skor) && latest.skor.length
                ? (Math.max(...latest.skor) * 100).toFixed(1) + '%'
                : '--';
            document.getElementById('val-label').textContent = `${latest.label ?? '--'} (${maxScore})`;
            document.getElementById('val-inference').textContent = `${(latest.latensi_inferensi_us / 1000).toFixed(2)} ms`;
            document.getElementById('val-firmware').textContent = latest.fw_version || '--';
        }
        if (devices.length > 0) {
            const d0 = devices[0];
            document.getElementById('connection-status').textContent =
                d0.status === 'online' ? `Edge Online · ${d0.device_id}` : `Offline (${d0.alasan}) · ${d0.device_id}`;
        }

        // D1 & D2: Perangkat
        const tblDev = document.getElementById('tbl-devices');
        tblDev.innerHTML = devices.length ? devices.map((d) => `
            <tr>
                <td><code>${esc(d.device_id)}</code></td>
                <td>${esc(d.tenant)}</td>
                <td>${renderStateBadge(d.status, d.alasan)}</td>
                <td><code>${esc(d.fw_version)}</code></td>
                <td>${esc(d.slot_aktif)}</td>
                <td>${esc(d.mode)}</td>
                <td>${esc(d.last_seen_utc)}</td>
            </tr>`).join('') : '<tr><td colspan="7" class="text-muted">Belum ada perangkat melaporkan state/online.</td></tr>';

        // D3: Grafik
        const ordered = [...telemetry].reverse();
        sensorChart.data.labels = ordered.map((r) => (r.ts_received || '').slice(11, 19));
        sensorChart.data.datasets[0].data = ordered.map((r) =>
            Array.isArray(r.skor) && r.skor.length ? +(Math.max(...r.skor) * 100).toFixed(2) : 0
        );
        sensorChart.data.datasets[1].data = ordered.map((r) => +(r.latensi_inferensi_us / 1000).toFixed(3));
        sensorChart.update('none');
        document.getElementById('chart-meta').textContent = `${telemetry.length} sampel (${hours} jam, sintetis=${includeSyn})`;

        // D4: OTA Campaigns
        const tblOta = document.getElementById('tbl-ota');
        tblOta.innerHTML = ota.length ? ota.map((c) => `
            <tr>
                <td><code>${esc(c.campaign_id)}</code></td>
                <td><code>${esc(c.device_id)}</code></td>
                <td>${esc(c.fw_version)}</td>
                <td>${esc(c.state_terakhir)} ${c.mandek ? '<span class="badge b-will">MANDEK</span>' : ''}</td>
                <td>${c.chunk_diterima}/${c.chunk_total}</td>
                <td>${c.lama_detik}s</td>
            </tr>`).join('') : '<tr><td colspan="6" class="text-muted">Belum ada kampanye OTA tercatat.</td></tr>';

        // D6: Alarms
        const tblAlarm = document.getElementById('tbl-alarms');
        tblAlarm.innerHTML = alarms.length ? alarms.map((a) => {
            const cls = a.tingkat === 'kritis' ? 'b-will' : (a.tingkat === 'peringatan' ? 'b-warn' : 'b-info');
            return `
                <tr>
                    <td>${esc(a.ts_received)}</td>
                    <td><code>${esc(a.device_id)}</code></td>
                    <td><span class="badge ${cls}">${esc(a.tingkat)}</span></td>
                    <td>${esc(a.jenis)}</td>
                    <td>${a.nilai_pemicu} / ${a.ambang}</td>
                    <td>${esc(a.pesan)}</td>
                </tr>`;
        }).join('') : '<tr><td colspan="6" class="text-muted">Tidak ada alarm.</td></tr>';

        // D5: DLQ
        const tblDlq = document.getElementById('tbl-dlq');
        tblDlq.innerHTML = dlq.length ? dlq.slice(0, 12).map((d) => `
            <tr>
                <td>${d.id}</td>
                <td>${esc(d.ts_received)}</td>
                <td><code>${esc(d.topic)}</code></td>
                <td><span class="badge b-will">${esc(d.alasan)}</span></td>
                <td><code>${esc((d.raw_payload || '').slice(0, 80))}</code></td>
            </tr>`).join('') : '<tr><td colspan="5" class="text-muted">Tidak ada penolakan.</td></tr>';
    } catch (err) {
        console.error('Gagal memuat dasbor:', err);
    }
}

document.getElementById('firmware-file').addEventListener('change', (e) => {
    const f = e.target.files[0];
    document.getElementById('file-label-text').innerHTML = f
        ? `<i class="fa-solid fa-file-code"></i> ${esc(f.name)}`
        : '<i class="fa-solid fa-file-code"></i> Pilih Firmware (.bin)';
});

document.getElementById('btn-upload-ota').addEventListener('click', async () => {
    const file = document.getElementById('firmware-file').files[0];
    const version = document.getElementById('ota-version').value.trim();
    const msg = document.getElementById('ota-status-msg');
    if (!file || !version) {
        msg.textContent = 'Isi versi dan pilih file .bin terlebih dahulu.';
        return;
    }
    const fd = new FormData();
    fd.append('device_id', 'g01-b01');
    fd.append('version', version);
    fd.append('file', file);
    msg.textContent = 'Mengunggah firmware...';
    try {
        const res = await fetch('/api/ota/upload', { method: 'POST', body: fd });
        msg.textContent = res.ok ? `OTA v${version} berhasil dikirim.` : `Gagal upload (HTTP ${res.status}).`;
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
        a.download = `laporan_iot5_${today}.pdf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    } catch (err) {
        alert(`Gagal membangkitkan PDF: ${err.message}`);
    } finally {
        btn.disabled = false;
        btn.innerHTML = origHtml;
    }
});

document.getElementById('btn-refresh').addEventListener('click', refreshAll);
document.getElementById('filter-hours').addEventListener('change', refreshAll);
document.getElementById('filter-synthetic').addEventListener('change', refreshAll);

refreshAll();
setInterval(refreshAll, 5000);
