//! Modul Klien OTA 10-Keadaan (Kontrak Manifes & Protokol OTA v1.0 — Lampiran B).
//!
//! Fitur:
//! - 10 keadaan wajib: IDLE, OFFERED, DOWNLOADING, VERIFYING, READY_TO_BOOT,
//!   REBOOTING, SELF_TEST, CONFIRMED, FAILED, ROLLED_BACK.
//! - Pemeriksaan manifes: versi monoton (anti-downgrade), ukuran slot, jumlah potongan.
//! - Penulisan potongan idempoten berdasarkan offset `seq * chunk_size_byte` (T-OTA-07).
//! - Verifikasi SHA-256 potongan & SHA-256 penuh biner sebelum menandai slot boot (O2).
//! - Uji mandiri pasca-boot (SELF_TEST) + rollback otomatis ESP-IDF (O3).

use serde::{Deserialize, Serialize};
use std::collections::HashSet;

pub const MAX_SLOT_SIZE_BYTES: usize = 4 * 1024 * 1024; // 4 MB (ota_0 / ota_1)

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OtaState {
    Idle,
    Offered,
    Downloading,
    Verifying,
    ReadyToBoot,
    Rebooting,
    SelfTest,
    Confirmed,
    Failed,
    RolledBack,
}

impl OtaState {
    pub fn as_str(&self) -> &'static str {
        match self {
            OtaState::Idle => "IDLE",
            OtaState::Offered => "OFFERED",
            OtaState::Downloading => "DOWNLOADING",
            OtaState::Verifying => "VERIFYING",
            OtaState::ReadyToBoot => "READY_TO_BOOT",
            OtaState::Rebooting => "REBOOTING",
            OtaState::SelfTest => "SELF_TEST",
            OtaState::Confirmed => "CONFIRMED",
            OtaState::Failed => "FAILED",
            OtaState::RolledBack => "ROLLED_BACK",
        }
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct OtaOffer {
    pub schema_version: String,
    pub campaign_id: String,
    pub device_id: String,
    pub fw_version: String,
    pub fw_version_code: u32,
    pub fw_sha256: String,
    pub fw_size_byte: usize,
    pub chunk_size_byte: usize,
    pub chunk_count: usize,
    pub chunk_encoding: String,
    pub min_fw_version_code: u32,
    pub allow_downgrade: bool,
    pub timeout_unduh_s: u64,
    pub timeout_self_test_s: u64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct OtaChunk {
    pub schema_version: String,
    pub campaign_id: String,
    pub device_id: String,
    pub seq: usize,
    pub total: usize,
    pub data: String,
    pub chunk_sha256: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct OtaStatusPayload<'a> {
    pub schema_version: &'static str,
    pub device_id: &'a str,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'a str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub campaign_id: String,
    pub state: &'static str,
    pub state_sebelumnya: Option<&'static str>,
    pub alasan: Option<&'static str>,
    pub chunk_diterima: usize,
    pub chunk_total: usize,
    pub fw_version_berjalan: &'a str,
    pub fw_version_sasaran: Option<String>,
    pub slot_aktif: &'static str,
    pub slot_sasaran: Option<&'static str>,
}

#[derive(Debug, Clone, Serialize)]
pub struct OtaAckPayload<'a> {
    pub schema_version: &'static str,
    pub campaign_id: &'a str,
    pub device_id: &'a str,
    pub seq: usize,
    pub diterima: bool,
    pub chunk_hash_cocok: bool,
}

/// Mesin keadaan OTA yang terpisah dari lapisan flash agar dapat diuji di host & ESP32-S3.
pub struct OtaClientFsm {
    pub state: OtaState,
    pub prev_state: Option<OtaState>,
    pub current_version_code: u32,
    pub active_offer: Option<OtaOffer>,
    pub received_seqs: HashSet<usize>,
    pub download_started_ms: u64,
    #[cfg(target_os = "espidf")]
    ota_handle: esp_idf_svc::sys::esp_ota_handle_t,
    #[cfg(target_os = "espidf")]
    update_partition: *const esp_idf_svc::sys::esp_partition_t,
}

impl OtaClientFsm {
    pub fn new(current_version_code: u32) -> Self {
        Self {
            state: OtaState::Idle,
            prev_state: None,
            current_version_code,
            active_offer: None,
            received_seqs: HashSet::new(),
            download_started_ms: 0,
            #[cfg(target_os = "espidf")]
            ota_handle: 0,
            #[cfg(target_os = "espidf")]
            update_partition: std::ptr::null(),
        }
    }

    pub fn transition(&mut self, next: OtaState) {
        self.prev_state = Some(self.state);
        self.state = next;
    }

    /// Validasi manifes OTA sesuai Tabel B.1. Mengembalikan Ok(()) jika sah, Err(alasan) jika ditolak.
    pub fn terima_offer(&mut self, offer: OtaOffer, now_ms: u64) -> Result<(), &'static str> {
        self.active_offer = Some(offer.clone());
        self.transition(OtaState::Offered);

        if offer.schema_version != "1.0"
            || offer.chunk_encoding != "base64"
            || offer.chunk_size_byte == 0
            || offer.fw_size_byte == 0
            || offer.fw_sha256.len() != 64
        {
            self.transition(OtaState::Failed);
            return Err("manifes_tidak_sah");
        }

        if self.current_version_code < offer.min_fw_version_code {
            self.transition(OtaState::Failed);
            return Err("manifes_tidak_sah");
        }

        if offer.fw_version_code <= self.current_version_code && !offer.allow_downgrade {
            self.transition(OtaState::Failed);
            return Err("versi_turun");
        }

        if offer.fw_size_byte > MAX_SLOT_SIZE_BYTES {
            self.transition(OtaState::Failed);
            return Err("ukuran_melebihi_slot");
        }

        let expected_chunks = (offer.fw_size_byte + offer.chunk_size_byte - 1) / offer.chunk_size_byte;
        if offer.chunk_count != expected_chunks {
            self.transition(OtaState::Failed);
            return Err("manifes_tidak_sah");
        }

        #[cfg(target_os = "espidf")]
        unsafe {
            let part = esp_idf_svc::sys::esp_ota_get_next_update_partition(std::ptr::null());
            if part.is_null() {
                log::error!("OTA gagal: esp_ota_get_next_update_partition() = NULL (pastikan partitions.csv ter-flash!)");
                self.transition(OtaState::Failed);
                return Err("tulis_flash_gagal");
            }
            if offer.fw_size_byte > (*part).size as usize {
                log::error!("OTA gagal: fw_size={} > part.size={}", offer.fw_size_byte, (*part).size);
                self.transition(OtaState::Failed);
                return Err("ukuran_melebihi_slot");
            }
            let mut handle: esp_idf_svc::sys::esp_ota_handle_t = 0;
            let err = esp_idf_svc::sys::esp_ota_begin(part, offer.fw_size_byte, &mut handle);
            if err != esp_idf_svc::sys::ESP_OK {
                log::error!("OTA gagal: esp_ota_begin err={}", err);
                self.transition(OtaState::Failed);
                return Err("tulis_flash_gagal");
            }
            self.update_partition = part;
            self.ota_handle = handle;
        }

        self.received_seqs.clear();
        self.download_started_ms = now_ms;
        self.transition(OtaState::Downloading);
        Ok(())
    }

    /// Proses satu potongan base64 secara idempoten berdasarkan offset `seq * chunk_size_byte`.
    /// Mengembalikan (chunk_hash_cocok, selesai_semua_potongan).
    pub fn terima_chunk(&mut self, chunk: &OtaChunk) -> Result<(bool, bool), &'static str> {
        if self.state != OtaState::Downloading {
            return Err("manifes_tidak_sah");
        }
        let offer = self.active_offer.as_ref().ok_or("manifes_tidak_sah")?;
        if chunk.campaign_id != offer.campaign_id || chunk.seq >= offer.chunk_count {
            return Err("manifes_tidak_sah");
        }

        let decoded = base64_decode(&chunk.data).map_err(|_| "manifes_tidak_sah")?;
        let actual_sha = sha256_hex(&decoded);
        if actual_sha != chunk.chunk_sha256.to_ascii_lowercase() {
            return Ok((false, false));
        }

        let offset = (chunk.seq * offer.chunk_size_byte) as u32;
        #[cfg(target_os = "espidf")]
        unsafe {
            let err = esp_idf_svc::sys::esp_ota_write_with_offset(
                self.ota_handle,
                decoded.as_ptr() as *const std::ffi::c_void,
                decoded.len(),
                offset,
            );
            if err != esp_idf_svc::sys::ESP_OK {
                self.transition(OtaState::Failed);
                return Err("tulis_flash_gagal");
            }
        }
        let _ = offset;

        self.received_seqs.insert(chunk.seq);
        let done = self.received_seqs.len() == offer.chunk_count;
        Ok((true, done))
    }

    pub fn cek_timeout_unduh(&mut self, now_ms: u64) -> bool {
        if self.state != OtaState::Downloading {
            return false;
        }
        if let Some(offer) = &self.active_offer {
            if now_ms.saturating_sub(self.download_started_ms) > offer.timeout_unduh_s * 1000 {
                self.batal_slot_pasif();
                self.transition(OtaState::Failed);
                return true;
            }
        }
        false
    }

    /// Verifikasi SHA-256 penuh biner di slot pasif sebelum menandai dapat di-boot (O2).
    #[cfg(target_os = "espidf")]
    pub fn verifikasi_dan_tandai_boot(&mut self) -> Result<(), &'static str> {
        self.transition(OtaState::Verifying);
        let offer = self.active_offer.clone().ok_or("manifes_tidak_sah")?;

        unsafe {
            let err = esp_idf_svc::sys::esp_ota_end(self.ota_handle);
            self.ota_handle = 0;
            if err != esp_idf_svc::sys::ESP_OK {
                self.transition(OtaState::Failed);
                return Err("tulis_flash_gagal");
            }

            // Baca ulang seluruh biner dari partisi pasif untuk verifikasi SHA-256 penuh
            let mut hasher = Sha256::new();
            let mut buf = vec![0u8; 4096];
            let mut remaining = offer.fw_size_byte;
            let mut offset = 0usize;
            while remaining > 0 {
                let to_read = remaining.min(buf.len());
                let r = esp_idf_svc::sys::esp_partition_read(
                    self.update_partition,
                    offset,
                    buf.as_mut_ptr() as *mut std::ffi::c_void,
                    to_read,
                );
                if r != esp_idf_svc::sys::ESP_OK {
                    self.transition(OtaState::Failed);
                    return Err("tulis_flash_gagal");
                }
                hasher.update(&buf[..to_read]);
                offset += to_read;
                remaining -= to_read;
            }

            let actual_sha = hasher.finalize_hex();
            if actual_sha != offer.fw_sha256.to_ascii_lowercase() {
                self.transition(OtaState::Failed);
                return Err("hash_tidak_cocok");
            }

            self.transition(OtaState::ReadyToBoot);
            let set_err = esp_idf_svc::sys::esp_ota_set_boot_partition(self.update_partition);
            if set_err != esp_idf_svc::sys::ESP_OK {
                self.transition(OtaState::Failed);
                return Err("tulis_flash_gagal");
            }
        }
        Ok(())
    }

    pub fn batal_slot_pasif(&mut self) {
        #[cfg(target_os = "espidf")]
        unsafe {
            if self.ota_handle != 0 {
                let _ = esp_idf_svc::sys::esp_ota_abort(self.ota_handle);
                self.ota_handle = 0;
            }
        }
        self.received_seqs.clear();
    }

    pub fn reset_ke_idle(&mut self) {
        self.batal_slot_pasif();
        self.active_offer = None;
        self.transition(OtaState::Idle);
    }
}

/// Cek apakah firmware yang sedang berjalan masih berstatus PENDING_VERIFY (boot pertama slot baru).
#[cfg(target_os = "espidf")]
pub fn apakah_pending_verify() -> bool {
    unsafe {
        let running = esp_idf_svc::sys::esp_ota_get_running_partition();
        if running.is_null() {
            return false;
        }
        let mut ota_state: esp_idf_svc::sys::esp_ota_img_states_t = 0;
        let err = esp_idf_svc::sys::esp_ota_get_state_partition(running, &mut ota_state);
        err == esp_idf_svc::sys::ESP_OK
            && ota_state == esp_idf_svc::sys::esp_ota_img_states_t_ESP_OTA_IMG_PENDING_VERIFY
    }
}

/// Konfirmasi firmware baru valid dan batalkan rollback otomatis.
#[cfg(target_os = "espidf")]
pub fn konfirmasi_valid() -> bool {
    unsafe { esp_idf_svc::sys::esp_ota_mark_app_valid_cancel_rollback() == esp_idf_svc::sys::ESP_OK }
}

/// Tandai firmware baru gagal dan langsung rollback ke slot lama + reboot.
#[cfg(target_os = "espidf")]
pub fn rollback_dan_reboot() -> ! {
    unsafe {
        let _ = esp_idf_svc::sys::esp_ota_mark_app_invalid_rollback_and_reboot();
        esp_idf_svc::sys::esp_restart();
    }
}

// ============================================================================
// Pure-Rust Base64 Decoder (RFC 4648) & SHA-256 (FIPS 180-4) — tanpa crate tambahan
// ============================================================================

pub fn base64_decode(input: &str) -> Result<Vec<u8>, ()> {
    let mut out = Vec::with_capacity(input.len() * 3 / 4);
    let mut buf: u32 = 0;
    let mut bits: u32 = 0;
    for b in input.bytes() {
        if b.is_ascii_whitespace() || b == b'=' {
            continue;
        }
        let val = match b {
            b'A'..=b'Z' => (b - b'A') as u32,
            b'a'..=b'z' => (b - b'a' + 26) as u32,
            b'0'..=b'9' => (b - b'0' + 52) as u32,
            b'+' => 62,
            b'/' => 63,
            _ => return Err(()),
        };
        buf = (buf << 6) | val;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push(((buf >> bits) & 0xFF) as u8);
        }
    }
    Ok(out)
}

pub struct Sha256 {
    h: [u32; 8],
    buf: [u8; 64],
    buf_len: usize,
    total_len: u64,
}

const SHA256_K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

impl Sha256 {
    pub fn new() -> Self {
        Self {
            h: [
                0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
            ],
            buf: [0u8; 64],
            buf_len: 0,
            total_len: 0,
        }
    }

    pub fn update(&mut self, data: &[u8]) {
        self.total_len += data.len() as u64;
        let mut i = 0;
        while i < data.len() {
            let take = (64 - self.buf_len).min(data.len() - i);
            self.buf[self.buf_len..self.buf_len + take].copy_from_slice(&data[i..i + take]);
            self.buf_len += take;
            i += take;
            if self.buf_len == 64 {
                let block = self.buf;
                self.compress(&block);
                self.buf_len = 0;
            }
        }
    }

    fn compress(&mut self, block: &[u8; 64]) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([block[4 * i], block[4 * i + 1], block[4 * i + 2], block[4 * i + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h] = self.h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = h.wrapping_add(s1).wrapping_add(ch).wrapping_add(SHA256_K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            h = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        let vars = [a, b, c, d, e, f, g, h];
        for i in 0..8 {
            self.h[i] = self.h[i].wrapping_add(vars[i]);
        }
    }

    pub fn finalize_hex(mut self) -> String {
        let bit_len = self.total_len * 8;
        self.update(&[0x80]);
        while self.buf_len != 56 {
            self.update(&[0x00]);
        }
        self.update(&bit_len.to_be_bytes());
        let mut s = String::with_capacity(64);
        for word in self.h {
            use std::fmt::Write;
            let _ = write!(&mut s, "{:08x}", word);
        }
        s
    }
}

pub fn sha256_hex(data: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(data);
    h.finalize_hex()
}
