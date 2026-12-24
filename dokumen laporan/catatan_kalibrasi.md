# Catatan Kalibrasi & Status Mode Live (`T-LIV-01`)

- **Status saat ini**: `[PERLU VERIFIKASI]` — perangkat keras larik sensor gas fisik (mis. Figaro TGS / MQ-series + ADC ADS1115) belum tersedia di tangan mahasiswa saat dokumentasi ini disusun.
- **Kesiapan firmware**: Jalur `ModeOperasi::Live` telah disediakan pada `src/akuisisi.rs` terpisah dari `ModeOperasi::Replay` sehingga perubahan hanya memerlukan pemasangan driver I2C/ADC tanpa mengubah modul `inferensi.rs` maupun `telemetri.rs`.
- **Rencana saat perangkat keras tersedia**:
  1. Dokumentasikan skema rangkaian pengkondisian sinyal & alamat I2C ADC.
  2. Catat waktu pemanasan (*warm-up*) sensor sebelum pengambilan data sah.
  3. Rekam garis dasar (*baseline*) tanpa paparan gas ke `hasil/live_rekaman.csv` dan laporkan hanyutannya.
  4. Pembacaan Mode `live` tanpa acuan konsentrasi terkalibrasi dilaporkan sebagai pembacaan sensor, bukan klaim akurasi pengenalan gas nyata.
