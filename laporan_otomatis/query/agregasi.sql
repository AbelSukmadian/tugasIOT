-- Automated Report Aggregation Queries (IoT5 Platform — Dataset D2)
-- Filters out synthetic test messages (synthetic = FALSE) and out-of-range readings (di_luar_rentang = FALSE).

-- 1. Hourly ingestion counters
SELECT bucket_hour, device_id, diterima, ditolak, duplikat
FROM ingestion_counters
WHERE bucket_hour >= %(awal)s::timestamptz AND bucket_hour < %(akhir)s::timestamptz + interval '1 day'
ORDER BY bucket_hour ASC, device_id ASC;

-- 2. Dead Letter Queue (DLQ) rejection reasons
SELECT alasan, COUNT(*)
FROM dead_letters
WHERE ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
GROUP BY alasan ORDER BY COUNT(*) DESC;

-- 3. Valid real inference telemetry (synthetic = FALSE, di_luar_rentang = FALSE)
SELECT device_id, ts_device, ts_received, ts_sync, mode, label, label_idx,
       skor, latensi_inferensi_us, fw_version, sumber_cuplikan
FROM telemetry_inference
WHERE synthetic = FALSE
  AND di_luar_rentang = FALSE
  AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
ORDER BY ts_received ASC;

-- 4. Excluded telemetry count (synthetic = TRUE or di_luar_rentang = TRUE)
SELECT COUNT(*) AS excluded_rows
FROM telemetry_inference
WHERE (synthetic = TRUE OR di_luar_rentang = TRUE)
  AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day';

-- 5. Registered edge devices (D1 & D2)
SELECT device_id, tenant, status, alasan, slot_aktif, fw_version, mode, last_seen_utc
FROM device_states
ORDER BY device_id ASC;

-- 6. OTA firmware deployment campaigns (D4)
SELECT campaign_id, device_id, fw_version, state_terakhir, alasan_terakhir,
       chunk_diterima, chunk_total, started_at, updated_at
FROM ota_campaigns
WHERE started_at >= %(awal)s::timestamptz AND started_at < %(akhir)s::timestamptz + interval '1 day'
ORDER BY started_at DESC;

-- 7. Active & historical platform alarms (D6)
SELECT ts_received, device_id, tingkat, jenis, nilai_pemicu, ambang, pesan
FROM events_alarm
WHERE ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
ORDER BY id DESC LIMIT 10;
