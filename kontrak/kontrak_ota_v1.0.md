# Kontrak Manifes dan Protokol OTA — v1.0 (Dibekukan M2)

- **Versi kontrak (`schema_version`)**: `1.0`
- **Status**: **DIBEKUKAN** pada Milestone M2 (`2026-12-16`)
- **Topik terkait**:
  - `iot5/{tenant}/{device_id}/ota/offer` (5C → 5A, QoS 1)
  - `iot5/{tenant}/{device_id}/ota/chunk` (5C → 5A, QoS 1, maks 20/detik)
  - `iot5/{tenant}/{device_id}/ota/status` (5A → 5C, QoS 1)
  - `iot5/{tenant}/{device_id}/ota/ack` (5A → 5C, QoS 1, 1 ack per potongan)

---

## 1. Parameter Protokol yang Ditetapkan
- **Ukuran potongan (`chunk_size_byte`)**: `1024 byte` (biner mentah sebelum base64; setelah base64 ≈ 1368 byte, aman di bawah batas muatan 4096 byte).
- **Penyandian (`chunk_encoding`)**: `"base64"`.
- **Tenggat unduhan (`timeout_unduh_s`)**: `120` detik (dimulai saat masuk `DOWNLOADING`).
- **Tenggat uji mandiri (`timeout_self_test_s`)**: `30` detik (dimulai saat masuk `SELF_TEST`).
- **Tata letak slot (`partitions.csv`)**:
  - `ota_0` = **Slot A** (`4 MB` = `4,194,304` byte)
  - `ota_1` = **Slot B** (`4 MB` = `4,194,304` byte)
  - Slot aktif tidak pernah ditimpa; firmware baru selalu ditulis ke slot pasif.

---

## 2. Manifes OTA (`ota/offer`)
Contoh struktur:
```json
{
  "schema_version": "1.0",
  "campaign_id": "ota-20261216-01",
  "device_id": "g01-b01",
  "ts": "2026-12-16T16:30:00Z",
  "fw_version": "1.0.1",
  "fw_version_code": 10001,
  "fw_sha256": "<64-char-hex>",
  "fw_size_byte": 1310720,
  "chunk_size_byte": 1024,
  "chunk_count": 1280,
  "chunk_encoding": "base64",
  "min_fw_version_code": 10000,
  "allow_downgrade": false,
  "timeout_unduh_s": 120,
  "timeout_self_test_s": 30
}
```

### Pemeriksaan Wajib di Perangkat
1. `fw_version_code > current_fw_version_code` (kecuali `allow_downgrade == true`); jika gagal → `FAILED` (`versi_turun`).
2. `current_fw_version_code >= min_fw_version_code`; jika gagal → `FAILED` (`manifes_tidak_sah`).
3. `fw_size_byte <= 4194304` (ukuran slot pasif); jika gagal → `FAILED` (`ukuran_melebihi_slot`) tanpa menghapus slot pasif.
4. `chunk_count == ceil(fw_size_byte / chunk_size_byte)`; jika tidak → `FAILED` (`manifes_tidak_sah`).
5. Setelah semua potongan diterima (`chunk_diterima == chunk_count`), hitung **SHA-256** seluruh biner pada slot pasif; jika tidak cocok `fw_sha256` → `FAILED` (`hash_tidak_cocok`).

---

## 3. Muatan Potongan (`ota/chunk`) & Idempotensi
```json
{
  "schema_version": "1.0",
  "campaign_id": "ota-20261216-01",
  "device_id": "g01-b01",
  "seq": 0,
  "total": 1280,
  "data": "<base64>",
  "chunk_sha256": "<64-char-hex>"
}
```
- Perangkat wajib memverifikasi `chunk_sha256` sebelum menulis.
- Penulisan ke flash slot pasif dilakukan pada **offset `seq * chunk_size_byte`** (`esp_ota_write_with_offset`) sehingga potongan ganda atau tidak berurutan bersifat **idempoten** (diuji di `T-OTA-07`).

---

## 4. Sepuluh Keadaan Mesin OTA (`ota/status`) & Nilai `alasan`

| `state` | Kapan Diterbitkan | Nilai `alasan` yang Diizinkan |
|---------|-------------------|-------------------------------|
| `IDLE` | Saat boot normal & setelah kampanye selesai | `null`, `kampanye_selesai`, `kampanye_dibatalkan` |
| `OFFERED` | Manifes diterima & sedang diperiksa | `null` |
| `DOWNLOADING` | Pemeriksaan manifes lulus, slot pasif disiapkan | `null` |
| `VERIFYING` | Seluruh potongan diterima | `null` |
| `READY_TO_BOOT` | SHA-256 cocok, slot pasif ditandai boot | `null` |
| `REBOOTING` | Tepat sebelum `esp_restart()` | `null` |
| `SELF_TEST` | Boot pertama dari slot baru (sebelum konfirmasi valid) | `null` |
| `CONFIRMED` | Uji mandiri lulus & `mark_running_slot_valid()` berhasil | `null`, `rollback_selesai` |
| `FAILED` | Kegagalan sebelum boot (slot aktif utuh) | `manifes_tidak_sah`, `versi_turun`, `ukuran_melebihi_slot`, `unduh_tidak_lengkap`, `hash_tidak_cocok`, `tulis_flash_gagal` |
| `ROLLED_BACK` | Kegagalan setelah boot / watchdog | `self_test_gagal`, `self_test_timeout`, `boot_gagal_watchdog` |

---

## 5. Uji Mandiri Pasca-Boot (`SELF_TEST`)
Sebelum memanggil `mark_running_slot_valid()` dan mengirim `CONFIRMED`, firmware baru wajib lulus ketiganya dalam batas `timeout_self_test_s`:
1. **Perangkat keras terbaca** (pembacaan sensor/ADC atau jalur akuisisi mengembalikan nilai dalam rentang wajar).
2. **Inferensi benar** (1 vektor acuan tertanam di firmware menghasilkan label & skor yang cocok dengan acuan tertanam).
3. **Jaringan terbentuk** (Wi-Fi + MQTT tersambung dan pesan `SELF_TEST` berhasil diterbitkan).

Jika salah satu gagal atau timeout habis → terbitkan `ROLLED_BACK` (`self_test_gagal` / `self_test_timeout`) dan panggil rollback ESP-IDF (`esp_ota_mark_app_invalid_rollback_and_reboot`).

---

## 6. Riwayat Versi Kontrak

| Versi | Tanggal | Disetujui oleh | Perubahan |
|-------|---------|----------------|-----------|
| `1.0` | `2026-12-16` | 5A / 5C | Versi awal dibekukan pada Milestone M2 |
