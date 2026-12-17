//! Modul akuisisi data (Mode Replay UCI D1 & Mode Live sensor fisik).
//! Sesuai Bagian 8: kedua mode memakai rantai inferensi yang sama,
//! dibedakan oleh sumber data dan medan `mode` pada muatan MQTT.

use crate::model::JUMLAH_FITUR;
use crate::vektor_acuan::{SUMBER_VEKTOR, VEKTOR_UJI};

/// Jumlah cuplikan asli D1 pada awal array VEKTOR_UJI (indeks 0..58).
pub const JUMLAH_SAMPEL_D1_ASLI: usize = 58;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ModeOperasi {
    Replay,
    Live,
}

impl ModeOperasi {
    pub fn as_str(&self) -> &'static str {
        match self {
            ModeOperasi::Replay => "replay",
            ModeOperasi::Live => "live",
        }
    }
}

pub struct SampelMasukan {
    pub fitur: [f32; JUMLAH_FITUR],
    pub sumber_cuplikan: &'static str,
    pub mode: ModeOperasi,
}

pub struct Akuisisi {
    mode: ModeOperasi,
    replay_cursor: usize,
}

impl Akuisisi {
    pub fn new(mode: ModeOperasi) -> Self {
        Self {
            mode,
            replay_cursor: 0,
        }
    }

    pub fn mode(&self) -> ModeOperasi {
        self.mode
    }

    /// Ambil satu cuplikan masukan berikutnya sesuai mode operasi aktif.
    pub fn baca_berikutnya(&mut self) -> SampelMasukan {
        match self.mode {
            ModeOperasi::Replay => {
                let idx = self.replay_cursor % JUMLAH_SAMPEL_D1_ASLI;
                self.replay_cursor = self.replay_cursor.wrapping_add(1);
                SampelMasukan {
                    fitur: VEKTOR_UJI[idx],
                    sumber_cuplikan: SUMBER_VEKTOR[idx],
                    mode: ModeOperasi::Replay,
                }
            }
            ModeOperasi::Live => {
                // Placeholder akuisisi larik sensor gas + ADC (mis. ADS1115 I2C)
                // ketika perangkat keras sensor gas fisik belum terpasang.
                SampelMasukan {
                    fitur: [0.0f32; JUMLAH_FITUR],
                    sumber_cuplikan: "live:belum_ada_sensor_gas",
                    mode: ModeOperasi::Live,
                }
            }
        }
    }
}
