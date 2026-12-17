//! Modul penyusunan muatan & pembatasan laju (rate limiting) Kontrak MQTT v1.0.

use crate::akuisisi::ModeOperasi;
use crate::inferensi::HasilInferensi;
use crate::model::{JUMLAH_KELAS, MODEL_ID, MODEL_SHA256};
use serde::Serialize;

pub const SCHEMA_VERSION: &str = "1.0";
pub const MAX_PAYLOAD_BYTES: usize = 4096;

#[derive(Serialize)]
pub struct MuatanInference<'a> {
    pub schema_version: &'static str,
    pub device_id: &'a str,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'a str,
    pub mode: &'static str,
    pub synthetic: bool,

    pub model_id: &'static str,
    pub model_sha256: &'static str,
    pub tugas: &'static str,
    pub label: &'static str,
    pub label_idx: usize,
    pub skor: [f32; JUMLAH_KELAS],
    pub nilai: Option<()>,
    pub nilai_satuan: Option<&'static str>,
    pub latensi_inferensi_us: u64,
    pub sumber_cuplikan: &'a str,
}

#[derive(Serialize)]
pub struct MuatanHealth<'a> {
    pub schema_version: &'static str,
    pub device_id: &'a str,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'a str,
    pub mode: &'static str,
    pub synthetic: bool,

    pub heap_bebas_byte: u32,
    pub rssi_dbm: i32,
    pub reconnect_count: u32,
    pub publish_gagal_count: u32,
    pub reset_reason: &'static str,
    pub slot_aktif: &'static str,
}

#[derive(Serialize)]
pub struct MuatanStateOnline<'a> {
    pub schema_version: &'static str,
    pub device_id: &'a str,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'a str,
    pub mode: &'static str,
    pub synthetic: bool,

    pub status: &'static str,
    pub alasan: &'static str,
    pub slot_aktif: &'static str,
}

pub struct PembatasLaju {
    interval_min_ms: u64,
    terakhir_ms: u64,
}

impl PembatasLaju {
    pub fn new(interval_min_ms: u64) -> Self {
        Self {
            interval_min_ms,
            terakhir_ms: 0,
        }
    }

    pub fn boleh_kirim(&mut self, sekarang_ms: u64) -> bool {
        if self.terakhir_ms == 0 || sekarang_ms.saturating_sub(self.terakhir_ms) >= self.interval_min_ms {
            self.terakhir_ms = sekarang_ms;
            true
        } else {
            false
        }
    }
}

pub fn susun_inference<'a>(
    device_id: &'a str,
    msg_id: String,
    ts: String,
    ts_sync: bool,
    uptime_ms: u64,
    fw_version: &'a str,
    mode: ModeOperasi,
    hasil: &HasilInferensi,
    latensi_us: u64,
    sumber_cuplikan: &'a str,
) -> MuatanInference<'a> {
    MuatanInference {
        schema_version: SCHEMA_VERSION,
        device_id,
        msg_id,
        ts,
        ts_sync,
        uptime_ms,
        fw_version,
        mode: mode.as_str(),
        synthetic: false,
        model_id: MODEL_ID,
        model_sha256: MODEL_SHA256,
        tugas: "klasifikasi",
        label: hasil.label,
        label_idx: hasil.label_idx,
        skor: hasil.skor,
        nilai: None,
        nilai_satuan: None,
        latensi_inferensi_us: latensi_us,
        sumber_cuplikan,
    }
}

pub fn susun_state_online<'a>(
    device_id: &'a str,
    msg_id: String,
    ts: String,
    ts_sync: bool,
    uptime_ms: u64,
    fw_version: &'a str,
    mode: ModeOperasi,
    status: &'static str,
    alasan: &'static str,
    slot_aktif: &'static str,
) -> MuatanStateOnline<'a> {
    MuatanStateOnline {
        schema_version: SCHEMA_VERSION,
        device_id,
        msg_id,
        ts,
        ts_sync,
        uptime_ms,
        fw_version,
        mode: mode.as_str(),
        synthetic: false,
        status,
        alasan,
        slot_aktif,
    }
}
