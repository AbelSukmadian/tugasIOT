//! Modul inferensi murni Rust (tanpa ketergantungan jaringan / ESP-IDF).
//! Sesuai Gambar 7.1: terpisah dari akuisisi dan jaringan agar dapat diuji
//! kesetaraannya terhadap Python secara luring (offline).

use crate::model::{
    BIAS, BOBOT_Q, BOBOT_SKALA, FITUR_RERATA, FITUR_SKALA, JUMLAH_FITUR, JUMLAH_KELAS, LABEL_NAMA,
};
use crate::vektor_acuan::{ACUAN_LABEL_IDX, ACUAN_SKOR, JUMLAH_VEKTOR_UJI, SUMBER_VEKTOR, VEKTOR_UJI};

#[derive(Debug, Clone)]
pub struct HasilInferensi {
    pub label_idx: usize,
    pub label: &'static str,
    pub skor: [f32; JUMLAH_KELAS],
    pub kepercayaan: f32,
}

#[derive(Debug, Clone, Copy)]
pub struct RingkasanUjiAcuan {
    pub jumlah_vektor: usize,
    pub selisih_maks: f32,
    pub selisih_rata: f32,
    pub beda_label: u32,
    pub lulus: bool,
}

/// Menjalankan inferensi klasifikasi 12 kelas D1 dengan bobot terkuantisasi int8.
pub fn inferensi(masukan: &[f32; JUMLAH_FITUR]) -> HasilInferensi {
    // 1. Penskalaan fitur (StandardScaler identik dengan Python FoldScaler)
    let mut x_norm = [0.0f32; JUMLAH_FITUR];
    for j in 0..JUMLAH_FITUR {
        x_norm[j] = (masukan[j] - FITUR_RERATA[j]) / FITUR_SKALA[j];
    }

    // 2. Perkalian matriks dengan bobot int8 terkuantisasi + dekuantisasi skala
    let mut logits = [0.0f32; JUMLAH_KELAS];
    let mut max_logit = f32::NEG_INFINITY;
    for k in 0..JUMLAH_KELAS {
        let mut acc = 0.0f32;
        for j in 0..JUMLAH_FITUR {
            acc += x_norm[j] * (BOBOT_Q[k][j] as f32);
        }
        let val = acc * BOBOT_SKALA + BIAS[k];
        logits[k] = val;
        if val > max_logit {
            max_logit = val;
        }
    }

    // 3. Softmax stabil secara numerik
    let mut skor = [0.0f32; JUMLAH_KELAS];
    let mut sum_exp = 0.0f32;
    for k in 0..JUMLAH_KELAS {
        let e = (logits[k] - max_logit).exp();
        skor[k] = e;
        sum_exp += e;
    }

    let mut best_idx = 0usize;
    let mut best_prob = -1.0f32;
    for k in 0..JUMLAH_KELAS {
        skor[k] /= sum_exp;
        if skor[k] > best_prob {
            best_prob = skor[k];
            best_idx = k;
        }
    }

    HasilInferensi {
        label_idx: best_idx,
        label: LABEL_NAMA[best_idx],
        skor,
        kepercayaan: best_prob,
    }
}

/// Pemeriksaan cepat 1 vektor acuan untuk uji mandiri pasca-boot OTA (Lampiran B.4).
pub fn uji_satu_vektor_acuan(idx: usize, ambang: f32) -> bool {
    let i = idx % JUMLAH_VEKTOR_UJI;
    let out = inferensi(&VEKTOR_UJI[i]);
    if out.label_idx != ACUAN_LABEL_IDX[i] {
        return false;
    }
    let mut max_diff = 0.0f32;
    for k in 0..JUMLAH_KELAS {
        let d = (out.skor[k] - ACUAN_SKOR[i][k]).abs();
        if d > max_diff {
            max_diff = d;
        }
    }
    max_diff <= ambang
}

/// Menjalankan uji kesetaraan 100 vektor acuan (T-INF-01 & T-INF-02) dan mencetak CSV ke stdout/serial.
pub fn jalankan_uji_acuan(ambang: f32, cetak_csv: bool) -> RingkasanUjiAcuan {
    let mut selisih_maks = 0.0f32;
    let mut total_selisih = 0.0f64;
    let mut beda_label = 0u32;

    if cetak_csv {
        println!("CSV_ACUAN_START");
        println!("idx,sumber,label_acuan,label_papan,selisih_maks_vektor,cocok_label");
    }

    for i in 0..JUMLAH_VEKTOR_UJI {
        let out = inferensi(&VEKTOR_UJI[i]);
        let mut v_max_diff = 0.0f32;
        for k in 0..JUMLAH_KELAS {
            let d = (out.skor[k] - ACUAN_SKOR[i][k]).abs();
            if d > v_max_diff {
                v_max_diff = d;
            }
            total_selisih += d as f64;
        }
        if v_max_diff > selisih_maks {
            selisih_maks = v_max_diff;
        }
        let cocok = out.label_idx == ACUAN_LABEL_IDX[i];
        if !cocok {
            beda_label += 1;
        }
        if cetak_csv {
            println!(
                "{},{},{},{},{:.6},{}",
                i, SUMBER_VEKTOR[i], ACUAN_LABEL_IDX[i], out.label_idx, v_max_diff, cocok
            );
        }
    }

    let selisih_rata = (total_selisih / ((JUMLAH_VEKTOR_UJI * JUMLAH_KELAS) as f64)) as f32;
    let lulus = selisih_maks <= ambang && beda_label == 0;

    if cetak_csv {
        println!("CSV_ACUAN_END");
        println!(
            "RINGKASAN_ACUAN: n={}, selisih_maks={:.6}, selisih_rata={:.6}, beda_label={}, ambang={:.4}, lulus={}",
            JUMLAH_VEKTOR_UJI, selisih_maks, selisih_rata, beda_label, ambang, lulus
        );
    }

    RingkasanUjiAcuan {
        jumlah_vektor: JUMLAH_VEKTOR_UJI,
        selisih_maks,
        selisih_rata,
        beda_label,
        lulus,
    }
}
