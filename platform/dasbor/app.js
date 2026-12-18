const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[c]));

const ctx = document.getElementById('inferenceChart').getContext('2d');
const inferenceChart = new Chart(ctx, {
  type: 'line',
  data: {
    labels: [],
    datasets: [
      { label: 'Skor Maks (%)', data: [], borderColor: '#38bdf8', backgroundColor: 'rgba(56,189,248,0.15)', yAxisID: 'y', tension: 0.25, fill: true },
      { label: 'Latensi (ms)', data: [], borderColor: '#fbbf24', borderDash: [5, 4], yAxisID: 'y1', tension: 0.25 }
    ]
  },
  options: {
    responsive: true,
    maintainAspectRatio: false,
    scales: {
      x: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.1)' } },
      y: { min: 0, max: 100, position: 'left', ticks: { color: '#38bdf8' }, title: { display: true, text: 'Skor (%)', color: '#38bdf8' } },
      y1: { min: 0, position: 'right', grid: { drawOnChartArea: false }, ticks: { color: '#fbbf24' }, title: { display: true, text: 'Latensi (ms)', color: '#fbbf24' } }
    },
    plugins: { legend: { labels: { color: '#e2e8f0' } } }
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

    // D5: KPI
    const tot = stats.total || { diterima: 0, ditolak: 0, duplikat: 0 };
    document.getElementById('kpi-diterima').textContent = tot.diterima;
    document.getElementById('kpi-ditolak').textContent = tot.ditolak;
    document.getElementById('kpi-duplikat').textContent = tot.duplikat;
    const denom = tot.diterima + tot.ditolak;
    const rejRate = denom > 0 ? ((tot.ditolak / denom) * 100).toFixed(2) : '0.00';
    document.getElementById('kpi-laju-tolak').textContent = `${rejRate}%`;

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
        <td>${esc(d.last_seen_utc)}</td>
      </tr>`).join('') : '<tr><td colspan="7" class="muted">Belum ada perangkat melaporkan state/online.</td></tr>';

    // D3: Chart & table
    const ordered = [...telemetry].reverse();
    inferenceChart.data.labels = ordered.map((r) => (r.ts_received || '').slice(11, 19));
    inferenceChart.data.datasets[0].data = ordered.map((r) => {
      if (!Array.isArray(r.skor) || !r.skor.length) return 0;
      return +(Math.max(...r.skor) * 100).toFixed(2);
    });
    inferenceChart.data.datasets[1].data = ordered.map((r) => +(r.latensi_inferensi_us / 1000).toFixed(3));
    inferenceChart.update('none');
    document.getElementById('chart-meta').textContent = `${telemetry.length} baris ditampilkan (rentang ${hours} jam, sintetis=${includeSyn})`;

    const tblTel = document.getElementById('tbl-telemetry');
    tblTel.innerHTML = telemetry.length ? telemetry.slice(0, 15).map((r) => {
      const maxScore = Array.isArray(r.skor) && r.skor.length ? (Math.max(...r.skor) * 100).toFixed(1) + '%' : '-';
      return `
        <tr>
          <td>${esc(r.ts_received)}</td>
          <td><code>${esc(r.device_id)}</code></td>
          <td>${esc(r.mode)}</td>
          <td>${r.synthetic ? '<span class="badge b-warn">synthetic</span>' : 'nyata'}</td>
          <td><strong>${esc(r.label ?? '-')}</strong></td>
          <td>${maxScore}</td>
          <td>${esc(r.latensi_inferensi_us)}</td>
          <td><code>${esc(r.sumber_cuplikan)}</code></td>
        </tr>`;
    }).join('') : '<tr><td colspan="8" class="muted">Belum ada data telemetri untuk filter ini.</td></tr>';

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
      </tr>`).join('') : '<tr><td colspan="6" class="muted">Belum ada kampanye OTA tercatat.</td></tr>';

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
    }).join('') : '<tr><td colspan="6" class="muted">Tidak ada alarm.</td></tr>';

    // D5: DLQ
    const tblDlq = document.getElementById('tbl-dlq');
    tblDlq.innerHTML = dlq.length ? dlq.slice(0, 15).map((d) => `
      <tr>
        <td>${d.id}</td>
        <td>${esc(d.ts_received)}</td>
        <td><code>${esc(d.topic)}</code></td>
        <td><span class="badge b-will">${esc(d.alasan)}</span></td>
        <td><code>${esc((d.raw_payload || '').slice(0, 90))}</code></td>
      </tr>`).join('') : '<tr><td colspan="5" class="muted">Tidak ada penolakan.</td></tr>';
  } catch (err) {
    console.error('Gagal memuat data dasbor:', err);
  }
}

document.getElementById('btn-refresh').addEventListener('click', refreshAll);
document.getElementById('filter-hours').addEventListener('change', refreshAll);
document.getElementById('filter-synthetic').addEventListener('change', refreshAll);

refreshAll();
setInterval(refreshAll, 5000);
