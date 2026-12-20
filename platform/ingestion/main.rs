use axum::{
    extract::{DefaultBodyLimit, Multipart, Query, State},
    http::{header, StatusCode},
    response::IntoResponse,
    routing::{get, post},
    Json, Router,
};
use chrono::{DateTime, Utc};
use rumqttc::{AsyncClient, Event, MqttOptions, Packet, QoS};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sqlx::{FromRow, PgPool};
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;
use tokio::fs;
use tower_http::{
    cors::{Any, CorsLayer},
    services::ServeDir,
};

const OTA_DIR: &str = "/home/iotRust/tinyml-backend/ota_files";
const SCHEMA_PATH: &str = "/home/iotRust/tinyml-backend/skema/muatan_v1.0.json";
const BASE_URL: &str = "https://iotrust.duckdns.org";

#[derive(Clone)]
struct DeclaredSchema {
    expected_version: String,
    max_payload_bytes: usize,
    common_required: Vec<String>,
    topic_required: HashMap<String, Vec<String>>,
}

impl DeclaredSchema {
    fn load(path: &str) -> Self {
        let raw = std::fs::read_to_string(path)
            .unwrap_or_else(|e| panic!("Gagal membaca berkas skema {}: {}", path, e));
        let v: Value = serde_json::from_str(&raw).expect("Skema JSON tidak sah");
        let max_payload_bytes = v
            .get("max_payload_bytes")
            .and_then(|x| x.as_u64())
            .unwrap_or(4096) as usize;
        let defs = v.get("$defs").expect("$defs wajib ada di skema");
        let expected_version = defs["common"]["properties"]["schema_version"]["const"]
            .as_str()
            .unwrap_or("1.0")
            .to_string();

        let extract_req = |node: &Value| -> Vec<String> {
            node.get("required")
                .and_then(|a| a.as_array())
                .map(|arr| {
                    arr.iter()
                        .filter_map(|s| s.as_str().map(|x| x.to_string()))
                        .collect()
                })
                .unwrap_or_default()
        };

        let common_required = extract_req(&defs["common"]);
        let mut topic_required = HashMap::new();
        for (subtopic, def_key) in [
            ("telemetry/inference", "telemetry_inference"),
            ("telemetry/raw", "telemetry_raw"),
            ("telemetry/health", "telemetry_health"),
            ("event/alarm", "event_alarm"),
            ("state/online", "state_online"),
            ("ota/status", "ota_status"),
        ] {
            if let Some(all_of) = defs[def_key].get("allOf").and_then(|x| x.as_array()) {
                let mut reqs = Vec::new();
                for item in all_of {
                    reqs.extend(extract_req(item));
                }
                topic_required.insert(subtopic.to_string(), reqs);
            }
        }
        if let Some(ota_ack_def) = defs.get("ota_ack") {
            topic_required.insert("ota/ack".to_string(), extract_req(ota_ack_def));
        }

        Self {
            expected_version,
            max_payload_bytes,
            common_required,
            topic_required,
        }
    }
}

#[derive(Clone)]
struct AppState {
    db: PgPool,
    mqtt: AsyncClient,
    schema: Arc<DeclaredSchema>,
}

#[derive(Debug, Serialize, FromRow)]
struct LegacyTelemetryRow {
    device_id: String,
    label: Option<String>,
    confidence: f32,
    inference_time_ms: i32,
    ram_usage_kb: i32,
    temperature: Option<f32>,
    humidity: Option<f32>,
    firmware_version: Option<String>,
    recorded_at: DateTime<Utc>,
}

#[derive(Debug, Serialize, FromRow)]
struct InferenceRow {
    device_id: String,
    msg_id: String,
    ts_device: DateTime<Utc>,
    ts_received: DateTime<Utc>,
    ts_sync: bool,
    fw_version: String,
    mode: String,
    synthetic: bool,
    di_luar_rentang: bool,
    model_id: String,
    label: Option<String>,
    label_idx: Option<i32>,
    skor: Option<Value>,
    latensi_inferensi_us: i32,
    sumber_cuplikan: String,
}

#[derive(Debug, Serialize, FromRow)]
struct DeviceStateRow {
    device_id: String,
    tenant: String,
    status: String,
    alasan: String,
    slot_aktif: String,
    fw_version: String,
    mode: String,
    last_seen_utc: DateTime<Utc>,
}

#[derive(Debug, Serialize, FromRow)]
struct CounterRow {
    bucket_hour: DateTime<Utc>,
    device_id: String,
    diterima: i64,
    ditolak: i64,
    duplikat: i64,
}

#[derive(Debug, Serialize, FromRow)]
struct DeadLetterRow {
    id: i64,
    ts_received: DateTime<Utc>,
    topic: String,
    alasan: String,
    expected_schema_ver: String,
    raw_payload: String,
}

#[derive(Debug, Serialize, FromRow)]
struct AlarmRow {
    device_id: String,
    ts_received: DateTime<Utc>,
    jenis: String,
    tingkat: String,
    nilai_pemicu: f64,
    ambang: f64,
    pesan: String,
}

#[derive(Deserialize)]
struct TelemetryQuery {
    include_synthetic: Option<bool>,
    limit: Option<i64>,
    hours: Option<i64>,
}

#[derive(Debug, Serialize, FromRow)]
struct OtaCampaignRow {
    campaign_id: String,
    device_id: String,
    fw_version: String,
    state_terakhir: String,
    alasan_terakhir: Option<String>,
    chunk_diterima: i32,
    chunk_total: i32,
    started_at: DateTime<Utc>,
    updated_at: DateTime<Utc>,
    lama_detik: i64,
    mandek: bool,
}

#[derive(Deserialize)]
struct ReportQuery {
    awal: Option<String>,
    akhir: Option<String>,
}

#[derive(Serialize)]
struct LegacyOtaCommand {
    version: String,
    url: String,
}

fn sanitize_text(input: &str, max_len: usize) -> String {
    input
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || matches!(c, ' ' | '-' | '_' | '.' | ':' | ',' | '/'))
        .take(max_len)
        .collect()
}

async fn bump_counter(db: &PgPool, device_id: &str, accepted: i64, rejected: i64, dup: i64) {
    let _ = sqlx::query(
        "INSERT INTO ingestion_counters (bucket_hour, device_id, diterima, ditolak, duplikat)
         VALUES (date_trunc('hour', now()), $1, $2, $3, $4)
         ON CONFLICT (bucket_hour, device_id)
         DO UPDATE SET
            diterima = ingestion_counters.diterima + EXCLUDED.diterima,
            ditolak  = ingestion_counters.ditolak  + EXCLUDED.ditolak,
            duplikat = ingestion_counters.duplikat + EXCLUDED.duplikat",
    )
    .bind(device_id)
    .bind(accepted)
    .bind(rejected)
    .bind(dup)
    .execute(db)
    .await;
}

async fn write_dead_letter(
    db: &PgPool,
    topic: &str,
    device_id: &str,
    alasan: &str,
    expected_ver: &str,
    raw_payload: &str,
) {
    let truncated: String = raw_payload.chars().take(8192).collect();
    let _ = sqlx::query(
        "INSERT INTO dead_letters (topic, alasan, expected_schema_ver, raw_payload)
         VALUES ($1, $2, $3, $4)",
    )
    .bind(topic)
    .bind(alasan)
    .bind(expected_ver)
    .bind(truncated)
    .execute(db)
    .await;
    bump_counter(db, device_id, 0, 1, 0).await;
}

async fn handle_iot5_message(
    db: &PgPool,
    schema: &DeclaredSchema,
    topic: &str,
    payload: &[u8],
) {
    // Pola: iot5/{tenant}/{device_id}/{kategori}/{subtopik}
    let parts: Vec<&str> = topic.split('/').collect();
    if parts.len() != 5 || parts[0] != "iot5" {
        return;
    }
    let tenant = parts[1];
    let topic_device_id = parts[2];
    let subtopic = format!("{}/{}", parts[3], parts[4]);

    // V6: Batas ukuran muatan (tolak tanpa proses sebagian)
    if payload.len() > schema.max_payload_bytes {
        let preview = String::from_utf8_lossy(&payload[..payload.len().min(256)]);
        write_dead_letter(
            db,
            topic,
            topic_device_id,
            "terlalu_besar",
            &schema.expected_version,
            &format!("[{} bytes] {}", payload.len(), preview),
        )
        .await;
        return;
    }

    let raw_str = String::from_utf8_lossy(payload).to_string();

    // V1: JSON sah
    let v: Value = match serde_json::from_slice::<Value>(payload) {
        Ok(val) if val.is_object() => val,
        _ => {
            write_dead_letter(
                db,
                topic,
                topic_device_id,
                "json_tidak_sah",
                &schema.expected_version,
                &raw_str,
            )
            .await;
            return;
        }
    };

    // V2: schema_version dikenal
    match v.get("schema_version").and_then(|x| x.as_str()) {
        Some(ver) if ver == schema.expected_version => {}
        _ => {
            write_dead_letter(
                db,
                topic,
                topic_device_id,
                "versi_tidak_dikenal",
                &schema.expected_version,
                &raw_str,
            )
            .await;
            return;
        }
    }

    // Khusus ota/ack (Lampiran B.3): skema ota_ack tidak mewarisi #/$defs/common (tanpa msg_id)
    if subtopic == "ota/ack" {
        if let Some(reqs) = schema.topic_required.get("ota/ack") {
            for field in reqs {
                if v.get(field).is_none() {
                    write_dead_letter(
                        db,
                        topic,
                        topic_device_id,
                        &format!("medan_hilang:{}", field),
                        &schema.expected_version,
                        &raw_str,
                    )
                    .await;
                    return;
                }
            }
        }
        let device_id = match v["device_id"].as_str() {
            Some(s) => s,
            None => {
                write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                return;
            }
        };
        if device_id != topic_device_id {
            write_dead_letter(db, topic, topic_device_id, "id_tidak_cocok", &schema.expected_version, &raw_str).await;
            return;
        }
        let campaign_id = sanitize_text(v["campaign_id"].as_str().unwrap_or(""), 64);
        let seq = match v["seq"].as_i64() {
            Some(n) if n >= 0 => n as i32,
            _ => {
                write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                return;
            }
        };
        let diterima = v["diterima"].as_bool().unwrap_or(false);
        let hash_ok = v["chunk_hash_cocok"].as_bool().unwrap_or(false);
        if diterima && hash_ok && !campaign_id.is_empty() {
            let _ = sqlx::query(
                "UPDATE ota_campaigns
                 SET chunk_diterima = GREATEST(chunk_diterima, $1), updated_at = now()
                 WHERE campaign_id = $2",
            )
            .bind(seq + 1)
            .bind(&campaign_id)
            .execute(db)
            .await;
        }
        bump_counter(db, device_id, 1, 0, 0).await;
        return;
    }

    // V3: Medan wajib umum & spesifik subtopik dari skema terdeklarasi
    for field in &schema.common_required {
        if v.get(field).is_none() {
            write_dead_letter(
                db,
                topic,
                topic_device_id,
                &format!("medan_hilang:{}", field),
                &schema.expected_version,
                &raw_str,
            )
            .await;
            return;
        }
    }
    if let Some(reqs) = schema.topic_required.get(&subtopic) {
        for field in reqs {
            if v.get(field).is_none() {
                write_dead_letter(
                    db,
                    topic,
                    topic_device_id,
                    &format!("medan_hilang:{}", field),
                    &schema.expected_version,
                    &raw_str,
                )
                .await;
                return;
            }
        }
    }

    // V4 & V5: Cek tipe medan umum + kecocokan device_id
    let device_id = match v["device_id"].as_str() {
        Some(s) => s,
        None => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };
    if device_id != topic_device_id {
        write_dead_letter(db, topic, topic_device_id, "id_tidak_cocok", &schema.expected_version, &raw_str).await;
        return;
    }

    let msg_id = match v["msg_id"].as_str() {
        Some(s) if !s.is_empty() => s,
        _ => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };
    let ts_str = match v["ts"].as_str() {
        Some(s) => s,
        None => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };
    let ts_sync = match v["ts_sync"].as_bool() {
        Some(b) => b,
        None => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };
    let ts_device = if ts_sync {
        match DateTime::parse_from_rfc3339(ts_str) {
            Ok(dt) => dt.with_timezone(&Utc),
            Err(_) => {
                write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                return;
            }
        }
    } else {
        Utc::now()
    };
    let uptime_ms = match v["uptime_ms"].as_i64() {
        Some(n) if n >= 0 => n,
        _ => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };
    let fw_version = match v["fw_version"].as_str() {
        Some(s) => sanitize_text(s, 32),
        None => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };
    let mode = match v["mode"].as_str() {
        Some(m @ ("replay" | "live")) => m,
        _ => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };
    let synthetic = match v["synthetic"].as_bool() {
        Some(b) => b,
        None => {
            write_dead_letter(db, topic, topic_device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
            return;
        }
    };

    match subtopic.as_str() {
        "telemetry/inference" => {
            let model_id = match v["model_id"].as_str() {
                Some(s) => sanitize_text(s, 64),
                None => {
                    write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                    return;
                }
            };
            let model_sha256 = match v["model_sha256"].as_str() {
                Some(s) if s.len() == 64 => s,
                _ => {
                    write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                    return;
                }
            };
            let tugas = match v["tugas"].as_str() {
                Some(s @ ("klasifikasi" | "regresi")) => s,
                _ => {
                    write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                    return;
                }
            };
            let latensi = match v["latensi_inferensi_us"].as_i64() {
                Some(n) => n as i32,
                None => {
                    write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                    return;
                }
            };
            let sumber_cuplikan = match v["sumber_cuplikan"].as_str() {
                Some(s) => sanitize_text(s, 128),
                None => {
                    write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await;
                    return;
                }
            };
            let label = v["label"].as_str().map(|s| sanitize_text(s, 64));
            let label_idx = v["label_idx"].as_i64().map(|n| n as i32);
            let skor = if v["skor"].is_null() { None } else { Some(v["skor"].clone()) };
            let nilai = if v["nilai"].is_null() { None } else { Some(v["nilai"].clone()) };
            let nilai_satuan = v["nilai_satuan"].as_str().map(|s| sanitize_text(s, 16));

            // V8: Cek rentang numerik
            let mut out_of_range = latensi < 0;
            if let Some(Value::Array(arr)) = &skor {
                if arr.iter().any(|x| x.as_f64().map(|f| !(0.0..=1.0).contains(&f)).unwrap_or(true)) {
                    out_of_range = true;
                }
            }

            let res = sqlx::query(
                "INSERT INTO telemetry_inference (
                    schema_version, device_id, msg_id, ts_device, ts_sync, uptime_ms,
                    fw_version, mode, synthetic, di_luar_rentang,
                    model_id, model_sha256, tugas, label, label_idx, skor, nilai, nilai_satuan,
                    latensi_inferensi_us, sumber_cuplikan
                 ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20)
                 ON CONFLICT (device_id, msg_id) DO NOTHING",
            )
            .bind(&schema.expected_version)
            .bind(device_id)
            .bind(msg_id)
            .bind(ts_device)
            .bind(ts_sync)
            .bind(uptime_ms)
            .bind(&fw_version)
            .bind(mode)
            .bind(synthetic)
            .bind(out_of_range)
            .bind(&model_id)
            .bind(model_sha256)
            .bind(tugas)
            .bind(label)
            .bind(label_idx)
            .bind(skor)
            .bind(nilai)
            .bind(nilai_satuan)
            .bind(latensi)
            .bind(&sumber_cuplikan)
            .execute(db)
            .await;

            match res {
                Ok(r) if r.rows_affected() == 0 => {
                    // V7: Duplikat dibuang & dicatat di penghitung duplikat
                    bump_counter(db, device_id, 0, 0, 1).await;
                }
                Ok(_) => {
                    bump_counter(db, device_id, 1, 0, 0).await;
                    let _ = sqlx::query(
                        "UPDATE device_states SET fw_version = $1, mode = $2, last_seen_utc = now(), updated_at = now()
                         WHERE device_id = $3",
                    )
                    .bind(&fw_version)
                    .bind(mode)
                    .bind(device_id)
                    .execute(db)
                    .await;
                }
                Err(e) => eprintln!("DB insert telemetry_inference error: {e}"),
            }
        }
        "telemetry/health" => {
            let heap = match v["heap_bebas_byte"].as_i64() { Some(n) if n >= 0 => n as i32, _ => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let rssi = match v["rssi_dbm"].as_i64() { Some(n) => n as i32, _ => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let reconn = v["reconnect_count"].as_i64().unwrap_or(0) as i32;
            let pub_fail = v["publish_gagal_count"].as_i64().unwrap_or(0) as i32;
            let reset_reason = sanitize_text(v["reset_reason"].as_str().unwrap_or("UNKNOWN"), 64);
            let slot_aktif = match v["slot_aktif"].as_str() { Some(s @ ("A" | "B")) => s, _ => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };

            let res = sqlx::query(
                "INSERT INTO telemetry_health (
                    schema_version, device_id, msg_id, ts_device, ts_sync, uptime_ms,
                    fw_version, mode, synthetic, heap_bebas_byte, rssi_dbm,
                    reconnect_count, publish_gagal_count, reset_reason, slot_aktif
                 ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                 ON CONFLICT (device_id, msg_id) DO NOTHING",
            )
            .bind(&schema.expected_version).bind(device_id).bind(msg_id).bind(ts_device).bind(ts_sync)
            .bind(uptime_ms).bind(&fw_version).bind(mode).bind(synthetic)
            .bind(heap).bind(rssi).bind(reconn).bind(pub_fail).bind(&reset_reason).bind(slot_aktif)
            .execute(db).await;

            match res {
                Ok(r) if r.rows_affected() == 0 => bump_counter(db, device_id, 0, 0, 1).await,
                Ok(_) => bump_counter(db, device_id, 1, 0, 0).await,
                Err(e) => eprintln!("DB insert telemetry_health error: {e}"),
            }
        }
        "state/online" => {
            let status = match v["status"].as_str() { Some(s @ ("online" | "offline")) => s, _ => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let alasan = match v["alasan"].as_str() { Some(s @ ("boot" | "shutdown" | "will")) => s, _ => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let slot_aktif = match v["slot_aktif"].as_str() { Some(s @ ("A" | "B")) => s, _ => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };

            let _ = sqlx::query(
                "INSERT INTO device_states (device_id, tenant, status, alasan, slot_aktif, fw_version, mode, last_seen_utc, updated_at)
                 VALUES ($1,$2,$3,$4,$5,$6,$7,now(),now())
                 ON CONFLICT (device_id) DO UPDATE SET
                   status = EXCLUDED.status,
                   alasan = EXCLUDED.alasan,
                   slot_aktif = EXCLUDED.slot_aktif,
                   fw_version = EXCLUDED.fw_version,
                   mode = EXCLUDED.mode,
                   last_seen_utc = now(),
                   updated_at = now()",
            )
            .bind(device_id).bind(tenant).bind(status).bind(alasan).bind(slot_aktif).bind(&fw_version).bind(mode)
            .execute(db).await;
            bump_counter(db, device_id, 1, 0, 0).await;
        }
        "event/alarm" => {
            let jenis = match v["jenis"].as_str() { Some(s) => sanitize_text(s, 32), None => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let tingkat = match v["tingkat"].as_str() { Some(s @ ("info" | "peringatan" | "kritis")) => s, _ => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let nilai_pemicu = match v["nilai_pemicu"].as_f64() { Some(n) => n, None => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let ambang = match v["ambang"].as_f64() { Some(n) => n, None => { write_dead_letter(db, topic, device_id, "tipe_salah", &schema.expected_version, &raw_str).await; return; } };
            let pesan = sanitize_text(v["pesan"].as_str().unwrap_or(""), 200);

            let res = sqlx::query(
                "INSERT INTO events_alarm (schema_version, device_id, msg_id, ts_device, fw_version, mode, synthetic, jenis, tingkat, nilai_pemicu, ambang, pesan)
                 VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
                 ON CONFLICT (device_id, msg_id) DO NOTHING",
            )
            .bind(&schema.expected_version).bind(device_id).bind(msg_id).bind(ts_device).bind(&fw_version)
            .bind(mode).bind(synthetic).bind(&jenis).bind(tingkat).bind(nilai_pemicu).bind(ambang).bind(&pesan)
            .execute(db).await;

            match res {
                Ok(r) if r.rows_affected() == 0 => bump_counter(db, device_id, 0, 0, 1).await,
                Ok(_) => bump_counter(db, device_id, 1, 0, 0).await,
                Err(e) => eprintln!("DB insert events_alarm error: {e}"),
            }
        }
        "ota/ack" => {
            let campaign_id = sanitize_text(v["campaign_id"].as_str().unwrap_or(""), 64);
            let seq = v["seq"].as_i64().unwrap_or(0) as i32;
            let diterima = v["diterima"].as_bool().unwrap_or(false);
            if diterima && !campaign_id.is_empty() {
                let _ = sqlx::query(
                    "UPDATE ota_campaigns
                     SET chunk_diterima = GREATEST(chunk_diterima, $1), updated_at = now()
                     WHERE campaign_id = $2",
                )
                .bind(seq + 1)
                .bind(&campaign_id)
                .execute(db)
                .await;
            }
        }
        "ota/status" => {
            let campaign_id = sanitize_text(v["campaign_id"].as_str().unwrap_or(""), 64);
            let state = sanitize_text(v["state"].as_str().unwrap_or(""), 32);
            let state_prev = v["state_sebelumnya"].as_str().map(|s| sanitize_text(s, 32));
            let alasan = v["alasan"].as_str().map(|s| sanitize_text(s, 64));
            let chunk_rx = v["chunk_diterima"].as_i64().unwrap_or(0) as i32;
            let chunk_tot = v["chunk_total"].as_i64().unwrap_or(0) as i32;
            let fw_run = sanitize_text(v["fw_version_berjalan"].as_str().unwrap_or(&fw_version), 32);
            let fw_tgt = v["fw_version_sasaran"].as_str().map(|s| sanitize_text(s, 32));
            let slot_act = sanitize_text(v["slot_aktif"].as_str().unwrap_or("A"), 4);
            let slot_tgt = v["slot_sasaran"].as_str().map(|s| sanitize_text(s, 4));

            let res = sqlx::query(
                "INSERT INTO ota_status_log (
                    campaign_id, device_id, msg_id, ts_device, state, state_sebelumnya, alasan,
                    chunk_diterima, chunk_total, fw_version_berjalan, fw_version_sasaran, slot_aktif, slot_sasaran
                 ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                 ON CONFLICT (device_id, msg_id) DO NOTHING",
            )
            .bind(&campaign_id).bind(device_id).bind(msg_id).bind(ts_device).bind(&state).bind(state_prev)
            .bind(&alasan).bind(chunk_rx).bind(chunk_tot).bind(&fw_run).bind(&fw_tgt).bind(&slot_act).bind(slot_tgt)
            .execute(db).await;

            let fw_camp = fw_tgt.as_deref().unwrap_or(&fw_run);
            if !campaign_id.is_empty() && campaign_id != "none" {
                let _ = sqlx::query(
                    "INSERT INTO ota_campaigns (campaign_id, device_id, fw_version, state_terakhir, alasan_terakhir, chunk_diterima, chunk_total, started_at, updated_at)
                     VALUES ($1,$2,$3,$4,$5,$6,$7,now(),now())
                     ON CONFLICT (campaign_id) DO UPDATE SET
                       state_terakhir = EXCLUDED.state_terakhir,
                       alasan_terakhir = EXCLUDED.alasan_terakhir,
                       chunk_diterima = EXCLUDED.chunk_diterima,
                       chunk_total = GREATEST(ota_campaigns.chunk_total, EXCLUDED.chunk_total),
                       updated_at = now()",
                )
                .bind(&campaign_id)
                .bind(device_id)
                .bind(fw_camp)
                .bind(&state)
                .bind(&alasan)
                .bind(chunk_rx)
                .bind(chunk_tot)
                .execute(db)
                .await;
            } else if matches!(state.as_str(), "IDLE" | "CONFIRMED" | "SELF_TEST") {
                // Pasca-reboot, RAM ESP32 kosong sehingga campaign_id="none"; selesaikan kampanye REBOOTING terbaru
                let next_st = if state == "IDLE" { "CONFIRMED" } else { state.as_str() };
                let _ = sqlx::query(
                    "UPDATE ota_campaigns
                     SET state_terakhir = $1, alasan_terakhir = COALESCE($2, 'kampanye_selesai'), updated_at = now()
                     WHERE campaign_id = (
                       SELECT campaign_id FROM ota_campaigns
                       WHERE device_id = $3 AND state_terakhir IN ('REBOOTING', 'SELF_TEST')
                       ORDER BY updated_at DESC LIMIT 1
                     )",
                )
                .bind(next_st)
                .bind(&alasan)
                .bind(device_id)
                .execute(db)
                .await;
            }

            match res {
                Ok(r) if r.rows_affected() == 0 => bump_counter(db, device_id, 0, 0, 1).await,
                Ok(_) => bump_counter(db, device_id, 1, 0, 0).await,
                Err(e) => eprintln!("DB insert ota_status_log error: {e}"),
            }
        }
        _ => {}
    }
}

#[tokio::main]
async fn main() {
    dotenvy::dotenv().ok();
    let schema = Arc::new(DeclaredSchema::load(SCHEMA_PATH));
    let db_url = std::env::var("DATABASE_URL").expect("DATABASE_URL is required");
    let pool = PgPool::connect(&db_url).await.expect("database connection failed");

    let mut opts = MqttOptions::new(
        "backend_5c_ingestor",
        std::env::var("MQTT_HOST").expect("MQTT_HOST is required"),
        1883,
    );
    opts.set_credentials(
        std::env::var("MQTT_USER").expect("MQTT_USER is required"),
        std::env::var("MQTT_PASS").expect("MQTT_PASS is required"),
    );
    opts.set_keep_alive(Duration::from_secs(30));

    let (mqtt_client, mut eventloop) = AsyncClient::new(opts, 64);
    let topics: [&str; 5] = [
        "iot5/+/+/telemetry/#",
        "iot5/+/+/event/#",
        "iot5/+/+/state/#",
        "iot5/+/+/ota/status",
        "iot5/+/+/ota/ack",
    ];
    for topic_filter in topics {
        mqtt_client
            .subscribe(topic_filter, QoS::AtLeastOnce)
            .await
            .expect("MQTT subscription failed");
    }

    let db_clone = pool.clone();
    let schema_clone = schema.clone();
    let mqtt_sub = mqtt_client.clone();
    tokio::spawn(async move {
        loop {
            match eventloop.poll().await {
                Ok(Event::Incoming(Packet::ConnAck(_))) => {
                    // Auto-resubscribe setiap kali broker tersambung ulang (ketahanan I6)
                    for topic_filter in topics {
                        let _ = mqtt_sub.subscribe(topic_filter, QoS::AtLeastOnce).await;
                    }
                }
                Ok(Event::Incoming(Packet::Publish(p))) => {
                    if p.topic.starts_with("iot5/") {
                        handle_iot5_message(&db_clone, &schema_clone, &p.topic, &p.payload).await;
                    }
                }
                Ok(_) => {}
                Err(e) => {
                    eprintln!("MQTT error: {e:?}");
                    tokio::time::sleep(Duration::from_secs(1)).await;
                }
            }
        }
    });

    let state = AppState {
        db: pool,
        mqtt: mqtt_client,
        schema,
    };

    let app = Router::new()
        .route("/api/telemetry", get(get_legacy_telemetry))
        .route("/api/ota/upload", post(upload_legacy_ota))
        .route("/api/v1/telemetry", get(get_v1_telemetry))
        .route("/api/v1/devices", get(get_devices))
        .route("/api/v1/ingestion/stats", get(get_ingestion_stats))
        .route("/api/v1/dead-letters", get(get_dead_letters))
        .route("/api/v1/alarms", get(get_alarms))
        .route("/api/v1/ota/campaigns", get(get_ota_campaigns))
        .route("/api/v1/report/pdf", get(generate_report_pdf))
        .nest_service("/ota", ServeDir::new(OTA_DIR))
        .with_state(state)
        .layer(CorsLayer::new().allow_origin(Any).allow_methods(Any))
        .layer(DefaultBodyLimit::max(20 * 1024 * 1024));

    let listener = tokio::net::TcpListener::bind("0.0.0.0:8080")
        .await
        .expect("could not bind HTTP listener");
    axum::serve(listener, app).await.expect("HTTP server failed");
}

async fn get_legacy_telemetry(State(state): State<AppState>) -> Result<Json<Vec<LegacyTelemetryRow>>, StatusCode> {
    let rows = sqlx::query_as::<_, LegacyTelemetryRow>(
        "SELECT device_id, label, confidence, inference_time_ms, ram_usage_kb, temperature, humidity, firmware_version, recorded_at
         FROM telemetry ORDER BY recorded_at DESC LIMIT 20",
    )
    .fetch_all(&state.db)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    Ok(Json(rows))
}

async fn get_v1_telemetry(
    State(state): State<AppState>,
    Query(q): Query<TelemetryQuery>,
) -> Result<Json<Vec<InferenceRow>>, StatusCode> {
    let include_syn = q.include_synthetic.unwrap_or(false);
    let limit = q.limit.unwrap_or(50).clamp(1, 500);
    let hours = q.hours.unwrap_or(168).clamp(1, 720);
    let rows = sqlx::query_as::<_, InferenceRow>(
        "SELECT device_id, msg_id, ts_device, ts_received, ts_sync, fw_version, mode, synthetic, di_luar_rentang,
                model_id, label, label_idx, skor, latensi_inferensi_us, sumber_cuplikan
         FROM telemetry_inference
         WHERE ($1 = TRUE OR synthetic = FALSE)
           AND ts_received >= now() - ($3 * interval '1 hour')
         ORDER BY ts_received DESC LIMIT $2",
    )
    .bind(include_syn)
    .bind(limit)
    .bind(hours)
    .fetch_all(&state.db)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    Ok(Json(rows))
}

async fn get_ota_campaigns(State(state): State<AppState>) -> Result<Json<Vec<OtaCampaignRow>>, StatusCode> {
    let rows = sqlx::query_as::<_, OtaCampaignRow>(
        "SELECT campaign_id, device_id, fw_version, state_terakhir, alasan_terakhir,
                chunk_diterima, chunk_total, started_at, updated_at,
                EXTRACT(EPOCH FROM (now() - updated_at))::BIGINT AS lama_detik,
                (state_terakhir IN ('OFFERED','DOWNLOADING','VERIFYING','REBOOTING','SELF_TEST')
                 AND EXTRACT(EPOCH FROM (now() - updated_at)) > 120) AS mandek
         FROM ota_campaigns ORDER BY started_at DESC LIMIT 50",
    )
    .fetch_all(&state.db)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    Ok(Json(rows))
}

async fn get_devices(State(state): State<AppState>) -> Result<Json<Vec<DeviceStateRow>>, StatusCode> {
    let rows = sqlx::query_as::<_, DeviceStateRow>(
        "SELECT device_id, tenant, status, alasan, slot_aktif, fw_version, mode, last_seen_utc
         FROM device_states ORDER BY device_id ASC",
    )
    .fetch_all(&state.db)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    Ok(Json(rows))
}

async fn get_ingestion_stats(State(state): State<AppState>) -> Result<Json<Value>, StatusCode> {
    let rows = sqlx::query_as::<_, CounterRow>(
        "SELECT bucket_hour, device_id, diterima, ditolak, duplikat
         FROM ingestion_counters ORDER BY bucket_hour DESC, device_id ASC LIMIT 100",
    )
    .fetch_all(&state.db)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;

    let tot_acc: i64 = rows.iter().map(|r| r.diterima).sum();
    let tot_rej: i64 = rows.iter().map(|r| r.ditolak).sum();
    let tot_dup: i64 = rows.iter().map(|r| r.duplikat).sum();
    Ok(Json(json!({
        "schema_version": state.schema.expected_version,
        "total": { "diterima": tot_acc, "ditolak": tot_rej, "duplikat": tot_dup },
        "per_jam": rows
    })))
}

async fn get_dead_letters(State(state): State<AppState>) -> Result<Json<Vec<DeadLetterRow>>, StatusCode> {
    let rows = sqlx::query_as::<_, DeadLetterRow>(
        "SELECT id, ts_received, topic, alasan, expected_schema_ver, raw_payload
         FROM dead_letters ORDER BY id DESC LIMIT 50",
    )
    .fetch_all(&state.db)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    Ok(Json(rows))
}

async fn get_alarms(State(state): State<AppState>) -> Result<Json<Vec<AlarmRow>>, StatusCode> {
    let rows = sqlx::query_as::<_, AlarmRow>(
        "SELECT device_id, ts_received, jenis, tingkat, nilai_pemicu, ambang, pesan
         FROM events_alarm ORDER BY id DESC LIMIT 50",
    )
    .fetch_all(&state.db)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    Ok(Json(rows))
}

fn valid_iso_date(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() == 10
        && b[4] == b'-'
        && b[7] == b'-'
        && b.iter().enumerate().all(|(i, c)| i == 4 || i == 7 || c.is_ascii_digit())
}

async fn generate_report_pdf(Query(q): Query<ReportQuery>) -> Result<impl IntoResponse, StatusCode> {
    let today = Utc::now().format("%Y-%m-%d").to_string();
    let awal = q.awal.unwrap_or_else(|| "2026-12-01".to_string());
    let akhir = q.akhir.unwrap_or(today);
    if !valid_iso_date(&awal) || !valid_iso_date(&akhir) {
        return Err(StatusCode::BAD_REQUEST);
    }

    let status = tokio::process::Command::new("/bin/bash")
        .arg("/home/iotRust/laporan_otomatis/jalankan.sh")
        .arg(&awal)
        .arg(&akhir)
        .current_dir("/home/iotRust/laporan_otomatis")
        .status()
        .await
        .map_err(|e| {
            eprintln!("Gagal menjalankan jalankan.sh: {e}");
            StatusCode::INTERNAL_SERVER_ERROR
        })?;

    if !status.success() {
        eprintln!("jalankan.sh keluar dengan status: {status}");
        return Err(StatusCode::INTERNAL_SERVER_ERROR);
    }

    let tgl = Utc::now().format("%Y%m%d").to_string();
    let pdf_path = format!("/home/iotRust/laporan_otomatis/hasil/laporan_{tgl}.pdf");
    let pdf_bytes = fs::read(&pdf_path).await.map_err(|e| {
        eprintln!("Gagal membaca PDF {pdf_path}: {e}");
        StatusCode::INTERNAL_SERVER_ERROR
    })?;

    let filename = format!("attachment; filename=\"laporan_iot5_{awal}_sd_{akhir}.pdf\"");
    Ok((
        [
            (header::CONTENT_TYPE, "application/pdf".to_string()),
            (header::CONTENT_DISPOSITION, filename),
        ],
        pdf_bytes,
    ))
}

fn parse_version_code(version: &str) -> u32 {
    let clean = version.trim_start_matches('v').split('-').next().unwrap_or("1.0.0");
    let parts: Vec<u32> = clean.split('.').filter_map(|p| p.parse::<u32>().ok()).collect();
    match parts.as_slice() {
        [maj, min, pat] => maj * 10000 + min * 100 + pat,
        [maj, min] => maj * 10000 + min * 100,
        [maj] => maj * 10000,
        _ => 10001,
    }
}

fn base64_encode(input: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity((input.len() + 2) / 3 * 4);
    for chunk in input.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = if chunk.len() > 1 { chunk[1] as u32 } else { 0 };
        let b2 = if chunk.len() > 2 { chunk[2] as u32 } else { 0 };
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((n >> 18) & 63) as usize] as char);
        out.push(TABLE[((n >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 { TABLE[((n >> 6) & 63) as usize] as char } else { '=' });
        out.push(if chunk.len() > 2 { TABLE[(n & 63) as usize] as char } else { '=' });
    }
    out
}

fn sha256_hex(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];
    let mut padded = data.to_vec();
    let bit_len = (data.len() as u64) * 8;
    padded.push(0x80);
    while padded.len() % 64 != 56 {
        padded.push(0x00);
    }
    padded.extend_from_slice(&bit_len.to_be_bytes());
    for block in padded.chunks_exact(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([block[4 * i], block[4 * i + 1], block[4 * i + 2], block[4 * i + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g; g = f; f = e; e = d.wrapping_add(t1);
            d = c; c = b; b = a; a = t1.wrapping_add(t2);
        }
        for (i, v) in [a, b, c, d, e, f, g, hh].iter().enumerate() {
            h[i] = h[i].wrapping_add(*v);
        }
    }
    h.iter().map(|x| format!("{:08x}", x)).collect()
}

async fn upload_legacy_ota(
    State(state): State<AppState>,
    mut multipart: Multipart,
) -> Result<Json<Value>, StatusCode> {
    let mut device_id = String::new();
    let mut version = String::new();
    let mut file_bytes: Option<Vec<u8>> = None;
    while let Some(field) = multipart.next_field().await.map_err(|_| StatusCode::BAD_REQUEST)? {
        match field.name().unwrap_or("") {
            "device_id" => device_id = sanitize_text(&field.text().await.map_err(|_| StatusCode::BAD_REQUEST)?, 32),
            "version" => version = field.text().await.map_err(|_| StatusCode::BAD_REQUEST)?.trim().to_string(),
            "file" => file_bytes = Some(field.bytes().await.map_err(|_| StatusCode::BAD_REQUEST)?.to_vec()),
            _ => {}
        }
    }
    if device_id.is_empty()
        || version.is_empty()
        || !version.chars().all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_'))
    {
        return Err(StatusCode::BAD_REQUEST);
    }
    let bytes = file_bytes.ok_or(StatusCode::BAD_REQUEST)?;
    if bytes.is_empty() || bytes.len() > 4 * 1024 * 1024 {
        return Err(StatusCode::BAD_REQUEST);
    }

    let filename = format!("{}.bin", version.trim_end_matches(".bin"));
    let path = format!("{OTA_DIR}/{filename}");
    fs::write(&path, &bytes).await.map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;

    let chunk_size: usize = 1024;
    let chunk_count = (bytes.len() + chunk_size - 1) / chunk_size;
    let fw_sha256 = sha256_hex(&bytes);
    let fw_version_code = parse_version_code(&version);
    let campaign_id = format!("ota-{}-{}", Utc::now().format("%Y%m%d%H%M%S"), version);
    let ts = Utc::now().format("%Y-%m-%dT%H:%M:%SZ").to_string();

    let _ = sqlx::query(
        "INSERT INTO firmware_registry (fw_version, fw_version_code, filename, fw_sha256, fw_size_byte, chunk_size_byte, chunk_count, catatan)
         VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
         ON CONFLICT (fw_version) DO UPDATE SET
           fw_sha256 = EXCLUDED.fw_sha256,
           fw_size_byte = EXCLUDED.fw_size_byte,
           chunk_count = EXCLUDED.chunk_count,
           uploaded_at = now()",
    )
    .bind(&version)
    .bind(fw_version_code as i32)
    .bind(&filename)
    .bind(&fw_sha256)
    .bind(bytes.len() as i32)
    .bind(chunk_size as i32)
    .bind(chunk_count as i32)
    .bind("Upload via Dashboard OTA v1.0")
    .execute(&state.db)
    .await;

    let _ = sqlx::query(
        "INSERT INTO ota_campaigns (campaign_id, device_id, fw_version, state_terakhir, chunk_diterima, chunk_total, started_at, updated_at)
         VALUES ($1,$2,$3,'OFFERED',0,$4,now(),now())",
    )
    .bind(&campaign_id)
    .bind(&device_id)
    .bind(&version)
    .bind(chunk_count as i32)
    .execute(&state.db)
    .await;

    // 1. Terbitkan Manifes OTA v1.0 ke iot5/g01/{device_id}/ota/offer
    let topic_offer = format!("iot5/g01/{device_id}/ota/offer");
    let topic_chunk = format!("iot5/g01/{device_id}/ota/chunk");
    let offer_payload = json!({
        "schema_version": "1.0",
        "campaign_id": campaign_id,
        "device_id": device_id,
        "ts": ts,
        "fw_version": version,
        "fw_version_code": fw_version_code,
        "fw_sha256": fw_sha256,
        "fw_size_byte": bytes.len(),
        "chunk_size_byte": chunk_size,
        "chunk_count": chunk_count,
        "chunk_encoding": "base64",
        "min_fw_version_code": 10000,
        "allow_downgrade": false,
        "timeout_unduh_s": 300,
        "timeout_self_test_s": 30
    });
    let offer_bytes = serde_json::to_vec(&offer_payload).map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    state
        .mqtt
        .publish(&topic_offer, QoS::AtLeastOnce, false, offer_bytes)
        .await
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;

    // 2. Kirim potongan biner base64 di background dengan rate control (~18 chunk/detik <= 20/detik)
    let mqtt_bg = state.mqtt.clone();
    let camp_bg = campaign_id.clone();
    let dev_bg = device_id.clone();
    tokio::spawn(async move {
        // Beri waktu 6 detik agar ESP32 selesai menghapus slot pasif (esp_ota_begin)
        tokio::time::sleep(Duration::from_secs(6)).await;
        for (seq, piece) in bytes.chunks(chunk_size).enumerate() {
            let chunk_msg = json!({
                "schema_version": "1.0",
                "campaign_id": camp_bg,
                "device_id": dev_bg,
                "seq": seq,
                "total": chunk_count,
                "data": base64_encode(piece),
                "chunk_sha256": sha256_hex(piece)
            });
            if let Ok(p) = serde_json::to_vec(&chunk_msg) {
                if let Err(e) = mqtt_bg.publish(&topic_chunk, QoS::AtLeastOnce, false, p).await {
                    eprintln!("OTA chunk {seq}/{chunk_count} gagal kirim: {e}");
                    break;
                }
            }
            tokio::time::sleep(Duration::from_millis(55)).await;
        }
    });

    Ok(Json(json!({
        "status": "ok",
        "campaign_id": campaign_id,
        "fw_version": version,
        "fw_version_code": fw_version_code,
        "fw_sha256": fw_sha256,
        "chunk_count": chunk_count,
        "topic_offer": topic_offer
    })))
}
