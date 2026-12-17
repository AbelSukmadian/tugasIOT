-- Skema Basis Data Platform IoT5 (Kelas 5C) — Kontrak v1.0
-- Memisahkan tabel telemetri bervolume tinggi, kejadian/alarm, surat mati (DLQ),
-- status perangkat 3-keadaan, dan registri/kampanye OTA.

CREATE TABLE IF NOT EXISTS device_states (
    device_id          TEXT PRIMARY KEY,
    tenant             TEXT NOT NULL DEFAULT 'g01',
    status             TEXT NOT NULL CHECK (status IN ('online', 'offline')),
    alasan             TEXT NOT NULL CHECK (alasan IN ('boot', 'shutdown', 'will')),
    slot_aktif         TEXT NOT NULL CHECK (slot_aktif IN ('A', 'B')),
    fw_version         TEXT NOT NULL,
    mode               TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    last_seen_utc      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS telemetry_inference (
    id                   BIGSERIAL PRIMARY KEY,
    schema_version       TEXT NOT NULL,
    device_id            TEXT NOT NULL,
    msg_id               TEXT NOT NULL,
    ts_device            TIMESTAMPTZ NOT NULL,
    ts_received          TIMESTAMPTZ NOT NULL DEFAULT now(),
    ts_sync              BOOLEAN NOT NULL,
    uptime_ms            BIGINT NOT NULL,
    fw_version           TEXT NOT NULL,
    mode                 TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic            BOOLEAN NOT NULL DEFAULT FALSE,
    di_luar_rentang      BOOLEAN NOT NULL DEFAULT FALSE,
    model_id             TEXT NOT NULL,
    model_sha256         TEXT NOT NULL,
    tugas                TEXT NOT NULL,
    label                TEXT,
    label_idx            INTEGER,
    skor                 JSONB,
    nilai                JSONB,
    nilai_satuan         TEXT,
    latensi_inferensi_us INTEGER NOT NULL,
    sumber_cuplikan      TEXT NOT NULL,
    CONSTRAINT uq_telemetry_inference_dedup UNIQUE (device_id, msg_id)
);

CREATE INDEX IF NOT EXISTS idx_ti_device_ts ON telemetry_inference (device_id, ts_received DESC);
CREATE INDEX IF NOT EXISTS idx_ti_filter_report ON telemetry_inference (synthetic, mode, di_luar_rentang, ts_received);

CREATE TABLE IF NOT EXISTS telemetry_raw (
    id              BIGSERIAL PRIMARY KEY,
    schema_version  TEXT NOT NULL,
    device_id       TEXT NOT NULL,
    msg_id          TEXT NOT NULL,
    ts_device       TIMESTAMPTZ NOT NULL,
    ts_received     TIMESTAMPTZ NOT NULL DEFAULT now(),
    ts_sync         BOOLEAN NOT NULL,
    uptime_ms       BIGINT NOT NULL,
    fw_version      TEXT NOT NULL,
    mode            TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic       BOOLEAN NOT NULL DEFAULT FALSE,
    di_luar_rentang BOOLEAN NOT NULL DEFAULT FALSE,
    kanal           JSONB NOT NULL,
    nilai_adc       JSONB NOT NULL,
    resistansi_kohm JSONB NOT NULL,
    suhu_c          REAL,
    kelembapan_rh   REAL
);

CREATE INDEX IF NOT EXISTS idx_tr_device_ts ON telemetry_raw (device_id, ts_received DESC);

CREATE TABLE IF NOT EXISTS telemetry_health (
    id                  BIGSERIAL PRIMARY KEY,
    schema_version      TEXT NOT NULL,
    device_id           TEXT NOT NULL,
    msg_id              TEXT NOT NULL,
    ts_device           TIMESTAMPTZ NOT NULL,
    ts_received         TIMESTAMPTZ NOT NULL DEFAULT now(),
    ts_sync             BOOLEAN NOT NULL,
    uptime_ms           BIGINT NOT NULL,
    fw_version          TEXT NOT NULL,
    mode                TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic           BOOLEAN NOT NULL DEFAULT FALSE,
    heap_bebas_byte     INTEGER NOT NULL,
    rssi_dbm            INTEGER NOT NULL,
    reconnect_count     INTEGER NOT NULL,
    publish_gagal_count INTEGER NOT NULL,
    reset_reason        TEXT NOT NULL,
    slot_aktif          TEXT NOT NULL,
    CONSTRAINT uq_telemetry_health_dedup UNIQUE (device_id, msg_id)
);

CREATE INDEX IF NOT EXISTS idx_th_device_ts ON telemetry_health (device_id, ts_received DESC);

CREATE TABLE IF NOT EXISTS events_alarm (
    id             BIGSERIAL PRIMARY KEY,
    schema_version TEXT NOT NULL,
    device_id      TEXT NOT NULL,
    msg_id         TEXT NOT NULL,
    ts_device      TIMESTAMPTZ NOT NULL,
    ts_received    TIMESTAMPTZ NOT NULL DEFAULT now(),
    fw_version     TEXT NOT NULL,
    mode           TEXT NOT NULL CHECK (mode IN ('replay', 'live')),
    synthetic      BOOLEAN NOT NULL DEFAULT FALSE,
    jenis          TEXT NOT NULL,
    tingkat        TEXT NOT NULL CHECK (tingkat IN ('info', 'peringatan', 'kritis')),
    nilai_pemicu   DOUBLE PRECISION NOT NULL,
    ambang         DOUBLE PRECISION NOT NULL,
    pesan          TEXT NOT NULL,
    CONSTRAINT uq_events_alarm_dedup UNIQUE (device_id, msg_id)
);

CREATE INDEX IF NOT EXISTS idx_ea_device_ts ON events_alarm (device_id, ts_received DESC);

-- Tabel Surat Mati (Dead Letter Queue — Bagian 11.2)
CREATE TABLE IF NOT EXISTS dead_letters (
    id                   BIGSERIAL PRIMARY KEY,
    ts_received          TIMESTAMPTZ NOT NULL DEFAULT now(),
    topic                TEXT NOT NULL,
    alasan               TEXT NOT NULL,
    expected_schema_ver  TEXT NOT NULL DEFAULT '1.0',
    raw_payload          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dl_ts ON dead_letters (ts_received DESC);

-- Penghitung Kesehatan Penerimaan (diterima, ditolak, duplikat) per perangkat per jam
CREATE TABLE IF NOT EXISTS ingestion_counters (
    bucket_hour TIMESTAMPTZ NOT NULL,
    device_id   TEXT NOT NULL,
    diterima    BIGINT NOT NULL DEFAULT 0,
    ditolak     BIGINT NOT NULL DEFAULT 0,
    duplikat    BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket_hour, device_id)
);

-- Registri Firmware & Riwayat Kampanye OTA (Bagian 10.3)
CREATE TABLE IF NOT EXISTS firmware_registry (
    fw_version       TEXT PRIMARY KEY,
    fw_version_code  INTEGER NOT NULL UNIQUE,
    filename         TEXT NOT NULL,
    fw_sha256        TEXT NOT NULL,
    fw_size_byte     INTEGER NOT NULL,
    chunk_size_byte  INTEGER NOT NULL DEFAULT 1024,
    chunk_count      INTEGER NOT NULL,
    catatan          TEXT NOT NULL DEFAULT '',
    uploaded_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ota_campaigns (
    campaign_id         TEXT PRIMARY KEY,
    device_id           TEXT NOT NULL,
    fw_version          TEXT NOT NULL REFERENCES firmware_registry(fw_version),
    state_terakhir      TEXT NOT NULL DEFAULT 'OFFERED',
    alasan_terakhir     TEXT,
    chunk_diterima      INTEGER NOT NULL DEFAULT 0,
    chunk_total         INTEGER NOT NULL DEFAULT 0,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ota_status_log (
    id                  BIGSERIAL PRIMARY KEY,
    campaign_id         TEXT NOT NULL,
    device_id           TEXT NOT NULL,
    msg_id              TEXT NOT NULL,
    ts_device           TIMESTAMPTZ NOT NULL,
    ts_received         TIMESTAMPTZ NOT NULL DEFAULT now(),
    state               TEXT NOT NULL,
    state_sebelumnya    TEXT,
    alasan              TEXT,
    chunk_diterima      INTEGER NOT NULL DEFAULT 0,
    chunk_total         INTEGER NOT NULL DEFAULT 0,
    fw_version_berjalan TEXT NOT NULL,
    fw_version_sasaran  TEXT,
    slot_aktif          TEXT NOT NULL,
    slot_sasaran        TEXT,
    CONSTRAINT uq_ota_status_dedup UNIQUE (device_id, msg_id)
);

CREATE INDEX IF NOT EXISTS idx_ota_log_campaign ON ota_status_log (campaign_id, ts_received ASC);
