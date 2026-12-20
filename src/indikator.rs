//! Modul indikator visual menggunakan:
//! - LED RGB internal ESP32-S3 (WS2812B pada GPIO48 via RMT v5)
//! - LED biru internal (GPIO2 via GPIO Output)
//!
//! Pemetaan status:
//! 1. Belum konek Wi-Fi       : RGB Merah berkedip, LED Biru mati
//! 2. Mode Captive Portal     : RGB Oranye berkedip, LED Biru mati
//! 3. Sudah konek Wi-Fi/MQTT  : RGB Hijau stabil, LED Biru nyala stabil
//! 4. MQTT putus (Wi-Fi ada)  : RGB Kuning stabil, LED Biru berkedip pelan
//! 5. Menerima program OTA    : RGB Biru/Cyan berkedip cepat, LED Biru berkedip cepat tiap chunk
//! 6. Selesai merubah dari OTA: RGB Ungu berkedip 3x sebelum reboot & Toska-Hijau 4x saat CONFIRMED, LED Biru nyala solid
//! 7. Gagal OTA               : RGB Merah berkedip cepat 4x, LED Biru mati

use core::time::Duration;
use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::hal::gpio::{Gpio2, Gpio48, Level, Output, PinDriver};
use esp_idf_svc::hal::rmt::config::{TransmitConfig, TxChannelConfig};
use esp_idf_svc::hal::rmt::encoder::CopyEncoder;
use esp_idf_svc::hal::rmt::{PinState, Symbol, TxChannelDriver};
use esp_idf_svc::hal::units::Hertz;

const RMT_RES_HZ: u32 = 10_000_000; // 10 MHz -> 1 tick = 100 ns

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StatusIndikator {
    BelumKonekWifi,
    CaptivePortal,
    KonekWifi,
    MqttPutus,
    MenerimaOta,
}

pub struct Indikator<'d> {
    rgb: TxChannelDriver<'d>,
    encoder: CopyEncoder,
    led_biru: PinDriver<'d, Output>,
    sym_0: Symbol,
    sym_1: Symbol,
    sym_reset: Symbol,
    status: StatusIndikator,
    fase: bool,
}

impl<'d> Indikator<'d> {
    pub fn new(pin_rgb: Gpio48<'d>, pin_biru: Gpio2<'d>) -> anyhow::Result<Self> {
        let res = Hertz(RMT_RES_HZ);
        let cfg = TxChannelConfig {
            resolution: res,
            ..Default::default()
        };
        let rgb = TxChannelDriver::new(pin_rgb, &cfg)?;
        let encoder = CopyEncoder::new()?;
        let mut led_biru = PinDriver::output(pin_biru)?;
        let _ = led_biru.set_level(Level::Low);

        // Timing standar WS2812B:
        // Bit 0: T0H = 350 ns, T0L = 800 ns
        // Bit 1: T1H = 700 ns, T1L = 600 ns
        // Reset: > 50 us (pakai 120 us)
        let sym_0 = Symbol::new_with(
            res,
            PinState::High,
            Duration::from_nanos(350),
            PinState::Low,
            Duration::from_nanos(800),
        )?;
        let sym_1 = Symbol::new_with(
            res,
            PinState::High,
            Duration::from_nanos(700),
            PinState::Low,
            Duration::from_nanos(600),
        )?;
        let sym_reset = Symbol::new_with(
            res,
            PinState::Low,
            Duration::from_micros(60),
            PinState::Low,
            Duration::from_micros(60),
        )?;

        let mut this = Self {
            rgb,
            encoder,
            led_biru,
            sym_0,
            sym_1,
            sym_reset,
            status: StatusIndikator::BelumKonekWifi,
            fase: false,
        };
        this.set_status(StatusIndikator::BelumKonekWifi);
        Ok(this)
    }

    /// Kirim warna (R, G, B) ke WS2812B (urutan bit GRB, MSB first).
    pub fn set_rgb(&mut self, r: u8, g: u8, b: u8) {
        let grb: u32 = ((g as u32) << 16) | ((r as u32) << 8) | (b as u32);
        let mut symbols = [self.sym_0; 25];
        for i in 0..24 {
            let bit_set = (grb & (1 << (23 - i))) != 0;
            symbols[i] = if bit_set { self.sym_1 } else { self.sym_0 };
        }
        symbols[24] = self.sym_reset;
        let _ = self
            .rgb
            .send_and_wait(&mut self.encoder, &symbols, &TransmitConfig::default());
    }

    /// Atur LED biru internal (GPIO2).
    pub fn set_biru(&mut self, nyala: bool) {
        let _ = self
            .led_biru
            .set_level(if nyala { Level::High } else { Level::Low });
    }

    /// Ubah status indikator dan langsung perbarui tampilan LED.
    pub fn set_status(&mut self, status: StatusIndikator) {
        self.status = status;
        self.fase = true;
        self.terapkan_fase();
    }

    /// Dipanggil periodik (mis. tiap 200–500 ms) untuk animasi kedip sesuai status aktif.
    pub fn tick(&mut self) {
        self.fase = !self.fase;
        self.terapkan_fase();
    }

    /// Dipanggil setiap kali potongan `ota/chunk` diterima agar kedipan cepat langsung terlihat.
    pub fn denyut_ota_chunk(&mut self) {
        self.status = StatusIndikator::MenerimaOta;
        self.fase = !self.fase;
        if self.fase {
            self.set_rgb(0, 24, 48); // Cyan/Biru terang
            self.set_biru(true);
        } else {
            self.set_rgb(0, 4, 14); // Biru redup
            self.set_biru(false);
        }
    }

    /// Efek singkat saat telemetri dikirim (hanya jika tidak sedang OTA).
    pub fn denyut_telemetri(&mut self) {
        if self.status == StatusIndikator::KonekWifi {
            self.set_rgb(0, 44, 8);
            self.set_biru(false);
            FreeRtos::delay_ms(45);
            self.set_rgb(0, 26, 0);
            self.set_biru(true);
        }
    }

    /// Animasi saat OTA selesai diverifikasi & siap reboot (`READY_TO_BOOT` / `REBOOTING`).
    pub fn tampilkan_ota_siap_reboot(&mut self) {
        for _ in 0..3 {
            self.set_rgb(42, 0, 50); // Ungu cerah
            self.set_biru(true);
            FreeRtos::delay_ms(180);
            self.set_rgb(0, 0, 0);
            self.set_biru(false);
            FreeRtos::delay_ms(140);
        }
        // Tahan ungu + biru solid menjelang esp_restart()
        self.set_rgb(36, 0, 44);
        self.set_biru(true);
    }

    /// Animasi saat firmware baru hasil OTA lulus self-test (`CONFIRMED` pasca-reboot).
    pub fn tampilkan_ota_selesai_confirmed(&mut self) {
        for _ in 0..4 {
            self.set_rgb(0, 48, 30); // Hijau-toska cerah
            self.set_biru(true);
            FreeRtos::delay_ms(160);
            self.set_rgb(0, 12, 8);
            self.set_biru(false);
            FreeRtos::delay_ms(120);
        }
        self.set_rgb(0, 48, 30);
        self.set_biru(true);
        FreeRtos::delay_ms(1000);
        self.set_status(StatusIndikator::KonekWifi);
    }

    /// Animasi saat OTA gagal / ditolak / timeout.
    pub fn tampilkan_ota_gagal(&mut self) {
        for _ in 0..4 {
            self.set_rgb(50, 0, 0); // Merah terang
            self.set_biru(false);
            FreeRtos::delay_ms(120);
            self.set_rgb(0, 0, 0);
            self.set_biru(false);
            FreeRtos::delay_ms(120);
        }
        self.set_status(StatusIndikator::KonekWifi);
    }

    fn terapkan_fase(&mut self) {
        match self.status {
            StatusIndikator::BelumKonekWifi => {
                if self.fase {
                    self.set_rgb(38, 0, 0); // Merah
                } else {
                    self.set_rgb(0, 0, 0);
                }
                self.set_biru(false);
            }
            StatusIndikator::CaptivePortal => {
                if self.fase {
                    self.set_rgb(40, 18, 0); // Oranye
                } else {
                    self.set_rgb(0, 0, 0);
                }
                self.set_biru(false);
            }
            StatusIndikator::KonekWifi => {
                self.set_rgb(0, 26, 0); // Hijau stabil
                self.set_biru(true); // LED biru nyala stabil
            }
            StatusIndikator::MqttPutus => {
                self.set_rgb(32, 22, 0); // Kuning stabil
                self.set_biru(self.fase); // LED biru berkedip pelan
            }
            StatusIndikator::MenerimaOta => {
                if self.fase {
                    self.set_rgb(0, 24, 48); // Cyan/Biru
                    self.set_biru(true);
                } else {
                    self.set_rgb(0, 4, 14);
                    self.set_biru(false);
                }
            }
        }
    }
}
