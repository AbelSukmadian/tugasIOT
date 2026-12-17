//! Modul diagnostik perangkat: heap bebas, uptime, slot aktif OTA, alasan reset, dan penghitung galat.

use std::time::{SystemTime, UNIX_EPOCH};

pub struct Diagnostik {
    pub reconnect_count: u32,
    pub publish_gagal_count: u32,
    pub msg_counter: u64,
}

impl Diagnostik {
    pub fn new() -> Self {
        Self {
            reconnect_count: 0,
            publish_gagal_count: 0,
            msg_counter: 0,
        }
    }

    pub fn next_msg_id(&mut self, device_id: &str, uptime_ms: u64) -> String {
        self.msg_counter = self.msg_counter.wrapping_add(1);
        format!("{}-{}-{:06}", device_id, uptime_ms, self.msg_counter)
    }
}

pub fn uptime_us() -> u64 {
    unsafe { esp_idf_svc::sys::esp_timer_get_time().max(0) as u64 }
}

pub fn uptime_ms() -> u64 {
    uptime_us() / 1000
}

pub fn heap_bebas_byte() -> u32 {
    unsafe { esp_idf_svc::sys::esp_get_free_heap_size() }
}

pub fn reset_reason_str() -> &'static str {
    let reason = unsafe { esp_idf_svc::sys::esp_reset_reason() };
    match reason {
        esp_idf_svc::sys::esp_reset_reason_t_ESP_RST_POWERON => "POWERON",
        esp_idf_svc::sys::esp_reset_reason_t_ESP_RST_SW => "SW_RESTART",
        esp_idf_svc::sys::esp_reset_reason_t_ESP_RST_PANIC => "PANIC",
        esp_idf_svc::sys::esp_reset_reason_t_ESP_RST_INT_WDT => "INT_WDT",
        esp_idf_svc::sys::esp_reset_reason_t_ESP_RST_TASK_WDT => "TASK_WDT",
        esp_idf_svc::sys::esp_reset_reason_t_ESP_RST_WDT => "WDT",
        esp_idf_svc::sys::esp_reset_reason_t_ESP_RST_BROWNOUT => "BROWNOUT",
        _ => "OTHER",
    }
}

pub fn slot_aktif_str() -> &'static str {
    unsafe {
        let part = esp_idf_svc::sys::esp_ota_get_running_partition();
        if part.is_null() {
            return "A";
        }
        match (*part).subtype {
            esp_idf_svc::sys::esp_partition_subtype_t_ESP_PARTITION_SUBTYPE_APP_OTA_1 => "B",
            _ => "A",
        }
    }
}

/// Mengembalikan (ts_iso_utc, ts_sync). Jika jam sistem < tahun 2025, ts_sync = false.
pub fn waktu_utc_iso() -> (String, bool) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    // 2025-01-01T00:00:00Z = 1735689600
    let synced = secs >= 1_735_689_600;
    if !synced {
        return ("1970-01-01T00:00:00Z".to_string(), false);
    }
    // Konversi epoch detik ke ISO 8601 UTC (YYYY-MM-DDTHH:MM:SSZ) tanpa dependensi tambahan
    let (y, m, d, hh, mm, ss) = epoch_to_utc(secs);
    (format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z", y, m, d, hh, mm, ss), true)
}

fn epoch_to_utc(secs: u64) -> (i64, u32, u32, u32, u32, u32) {
    let ss = (secs % 60) as u32;
    let mins = secs / 60;
    let mm = (mins % 60) as u32;
    let hours = mins / 60;
    let hh = (hours % 24) as u32;
    let days = (hours / 24) as i64;
    // Algoritma sipil Howard Hinnant
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = (if mp < 10 { mp + 3 } else { mp - 9 }) as u32;
    let year = if m <= 2 { y + 1 } else { y };
    (year, m, d, hh, mm, ss)
}
