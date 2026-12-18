-- Kueri agregasi resmi Laporan Otomatis IoT5 (Kelas 5C — Bagian 12)
-- Menyaring data sintetis (synthetic = FALSE) dan data di luar rentang (di_luar_rentang = FALSE).

-- 1. Kesehatan penerimaan per jam
SELECT bucket_hour, device_id, diterima, ditolak, duplikat
FROM ingestion_counters
WHERE bucket_hour >= %(awal)s::timestamptz AND bucket_hour < %(akhir)s::timestamptz + interval '1 day'
ORDER BY bucket_hour ASC, device_id ASC;

-- 2. Telemetri inferensi nyata (synthetic = FALSE, di_luar_rentang = FALSE)
SELECT device_id, ts_device, ts_received, ts_sync, mode, label, label_idx, latensi_inferensi_us
FROM telemetry_inference
WHERE synthetic = FALSE
  AND di_luar_rentang = FALSE
  AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
ORDER BY ts_received ASC;

-- 3. Jumlah baris dikecualikan (synthetic = TRUE atau di_luar_rentang = TRUE)
SELECT COUNT(*) AS baris_dikecualikan
FROM telemetry_inference
WHERE (synthetic = TRUE OR di_luar_rentang = TRUE)
  AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day';

-- 4. Ringkasan perangkat terdaftar
SELECT device_id, status, alasan, fw_version, mode, last_seen_utc
FROM device_states
ORDER BY device_id ASC;

-- 5. Ringkasan kampanye OTA (termasuk yang gagal / rollback)
SELECT campaign_id, device_id, state, alasan, ts_received
FROM ota_status_log
WHERE ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
ORDER BY ts_received ASC;
