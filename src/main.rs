mod akuisisi;
mod diagnostik;
mod inferensi;
mod jaringan;
mod model;
mod ota;
mod telemetri;
mod vektor_acuan;
mod wifi_config;

use akuisisi::{Akuisisi, ModeOperasi};
use diagnostik::Diagnostik;
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::hal::gpio::{Level, PinDriver};
use esp_idf_svc::hal::peripherals::Peripherals;
use esp_idf_svc::mqtt::client::{EventPayload, QoS};
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::ota::EspOta;
use log::{error, info, warn};
use serde::Deserialize;
use std::sync::mpsc;
use std::thread;
use telemetri::{MuatanHealth, PembatasLaju, MAX_PAYLOAD_BYTES, SCHEMA_VERSION};

const MQTT_URL: &str = match option_env!("MQTT_URL") {
    Some(v) => v,
    None => "mqtt://iotrust.duckdns.org:1883",
};
const MQTT_USER: &str = match option_env!("MQTT_USER") {
    Some(v) => v,
    None => "",
};
const MQTT_PASS: &str = match option_env!("MQTT_PASS") {
    Some(v) => v,
    None => "",
};
const TENANT_ID: &str = match option_env!("TENANT_ID") {
    Some(v) => v,
    None => "g01",
};
const DEVICE_ID: &str = match option_env!("DEVICE_ID") {
    Some(v) => v,
    None => "g01-b01",
};

const FW_VERSION: &str = "1.0.0";
const AMBANG_SELISIH_ACUAN: f32 = 0.05;
const INFERENCE_INTERVAL_MS: u64 = 2_000; // <= 1 pesan/detik (Kontrak MQTT v1.0)
const HEALTH_INTERVAL_MS: u64 = 60_000;   // <= 1 pesan/menit (Kontrak MQTT v1.0)
const BENCHMARK_ITERASI: usize = 1_000;

#[derive(Deserialize)]
struct WifiConfigCommand {
    ssid: String,
    #[serde(default)]
    pass: Option<String>,
}

enum Msg {
    Connected,
    Disconnected,
    WifiConfig(WifiConfigCommand),
}

fn jalankan_benchmark_latensi_papan() {
    let mut durasi_us = Vec::with_capacity(BENCHMARK_ITERASI);
    // Warm-up cache 10x agar status cache panas tercatat jelas (Bagian 7.5)
    for i in 0..10 {
        let _ = inferensi::inferensi(&vektor_acuan::VEKTOR_UJI[i % vektor_acuan::JUMLAH_VEKTOR_UJI]);
    }
    println!("CSV_LATENSI_START");
    println!("iterasi,durasi_us");
    for i in 0..BENCHMARK_ITERASI {
        let v = &vektor_acuan::VEKTOR_UJI[i % vektor_acuan::JUMLAH_VEKTOR_UJI];
        let t0 = diagnostik::uptime_us();
        let _ = inferensi::inferensi(v);
        let dt = diagnostik::uptime_us().saturating_sub(t0);
        durasi_us.push(dt);
        if i < 50 || i % 20 == 0 {
            println!("{},{}", i, dt);
        }
    }
    println!("CSV_LATENSI_END");
    durasi_us.sort_unstable();
    let median = durasi_us[BENCHMARK_ITERASI / 2];
    let p95 = durasi_us[(BENCHMARK_ITERASI * 95) / 100];
    let maks = durasi_us[BENCHMARK_ITERASI - 1];
    println!(
        "RINGKASAN_LATENSI: n={}, cache=panas, median_us={}, p95_us={}, maks_us={}",
        BENCHMARK_ITERASI, median, p95, maks
    );
}

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();
    info!(
        "=== Firmware IoT5 v{} (model={}, slot={}) mulai ===",
        FW_VERSION,
        model::MODEL_ID,
        diagnostik::slot_aktif_str()
    );

    // 1. Uji kesetaraan 100 vektor acuan & benchmark 1000x SEBELUM menyalakan jaringan (Bagian 7.4 & 7.5)
    let ringkasan = inferensi::jalankan_uji_acuan(AMBANG_SELISIH_ACUAN, true);
    if !ringkasan.lulus {
        error!(
            "SELF-TEST INFERENSI GAGAL: selisih_maks={:.6}, beda_label={}",
            ringkasan.selisih_maks, ringkasan.beda_label
        );
    }
    jalankan_benchmark_latensi_papan();

    // Tandai slot valid hanya setelah uji inferensi mandiri lulus
    let mut ota_handle = EspOta::new()?;
    if ringkasan.lulus {
        if let Err(e) = ota_handle.mark_running_slot_valid() {
            warn!("Gagal menandai firmware aktif sebagai valid: {:?}", e);
        }
    }

    let peripherals = Peripherals::take()?;
    let sys_loop = EspSystemEventLoop::take()?;
    let nvs = EspDefaultNvsPartition::take()?;

    let mut led = PinDriver::output(peripherals.pins.gpio48)?;
    let _wifi = jaringan::hubungkan_wifi(peripherals.modem, sys_loop, nvs.clone())?;
    let _sntp = jaringan::mulai_sntp();

    let mode_operasi = ModeOperasi::Replay;
    let mut akuisisi = Akuisisi::new(mode_operasi);
    let mut diag = Diagnostik::new();
    let slot_aktif = diagnostik::slot_aktif_str();

    // Topik Kontrak MQTT v1.0
    let prefix = format!("iot5/{}/{}", TENANT_ID, DEVICE_ID);
    let topic_inference = format!("{}/telemetry/inference", prefix);
    let topic_health = format!("{}/telemetry/health", prefix);
    let topic_state = format!("{}/state/online", prefix);
    let topic_wifi = format!("{}/config/wifi", prefix);

    // Siapkan pesan wasiat (LWT) untuk state/online (alasan: "will")
    let lwt_struct = telemetri::susun_state_online(
        DEVICE_ID,
        format!("{}-lwt-will", DEVICE_ID),
        "1970-01-01T00:00:00Z".to_string(),
        false,
        0,
        FW_VERSION,
        mode_operasi,
        "offline",
        "will",
        slot_aktif,
    );
    let lwt_bytes: &'static [u8] = Box::leak(serde_json::to_vec(&lwt_struct)?.into_boxed_slice());
    let lwt_topic_static: &'static str = Box::leak(topic_state.clone().into_boxed_str());

    let (mut client, mut conn) = jaringan::buat_klien_mqtt(
        MQTT_URL,
        DEVICE_ID,
        MQTT_USER,
        MQTT_PASS,
        lwt_topic_static,
        lwt_bytes,
    )?;

    let (tx, rx) = mpsc::channel::<Msg>();
    let topic_wifi_thread = topic_wifi.clone();

    thread::Builder::new().stack_size(12288).spawn(move || {
        while let Ok(event) = conn.next() {
            match event.payload() {
                EventPayload::Connected(_) => {
                    let _ = tx.send(Msg::Connected);
                }
                EventPayload::Disconnected => {
                    let _ = tx.send(Msg::Disconnected);
                }
                EventPayload::Received { topic, data, .. } => {
                    if topic == Some(topic_wifi_thread.as_str()) {
                        if let Ok(cmd) = serde_json::from_slice::<WifiConfigCommand>(data) {
                            let _ = tx.send(Msg::WifiConfig(cmd));
                        }
                    }
                }
                _ => {}
            }
        }
    })?;

    let mut limiter_inf = PembatasLaju::new(INFERENCE_INTERVAL_MS);
    let mut limiter_health = PembatasLaju::new(HEALTH_INTERVAL_MS);
    let mut led_state = false;

    loop {
        while let Ok(msg) = rx.try_recv() {
            match msg {
                Msg::Connected => {
                    info!("MQTT terhubung. Subscribe & publish state/online (retained).");
                    let _ = client.subscribe(&topic_wifi, QoS::AtLeastOnce);
                    let up = diagnostik::uptime_ms();
                    let (ts, ts_sync) = diagnostik::waktu_utc_iso();
                    let online_msg = telemetri::susun_state_online(
                        DEVICE_ID,
                        diag.next_msg_id(DEVICE_ID, up),
                        ts,
                        ts_sync,
                        up,
                        FW_VERSION,
                        mode_operasi,
                        "online",
                        "boot",
                        slot_aktif,
                    );
                    if let Ok(payload) = serde_json::to_vec(&online_msg) {
                        if client.publish(&topic_state, QoS::AtLeastOnce, true, &payload).is_err() {
                            diag.publish_gagal_count += 1;
                        }
                    }
                }
                Msg::Disconnected => {
                    diag.reconnect_count += 1;
                    warn!("MQTT terputus (reconnect_count={})", diag.reconnect_count);
                }
                Msg::WifiConfig(cmd) => {
                    let pass = cmd.pass.unwrap_or_default();
                    if wifi_config::save_wifi(&nvs, &cmd.ssid, &pass).is_ok() {
                        // Terbitkan state/online shutdown terkendali sebelum reboot
                        let up = diagnostik::uptime_ms();
                        let (ts, ts_sync) = diagnostik::waktu_utc_iso();
                        let off_msg = telemetri::susun_state_online(
                            DEVICE_ID,
                            diag.next_msg_id(DEVICE_ID, up),
                            ts,
                            ts_sync,
                            up,
                            FW_VERSION,
                            mode_operasi,
                            "offline",
                            "shutdown",
                            slot_aktif,
                        );
                        if let Ok(p) = serde_json::to_vec(&off_msg) {
                            let _ = client.publish(&topic_state, QoS::AtLeastOnce, true, &p);
                        }
                        FreeRtos::delay_ms(1000);
                        unsafe { esp_idf_svc::sys::esp_restart(); }
                    }
                }
            }
        }

        let up_ms = diagnostik::uptime_ms();

        // Publikasi telemetry/inference sesuai batas laju Kontrak MQTT v1.0
        if limiter_inf.boleh_kirim(up_ms) {
            let sampel = akuisisi.baca_berikutnya();
            let t0 = diagnostik::uptime_us();
            let hasil = inferensi::inferensi(&sampel.fitur);
            let lat_us = diagnostik::uptime_us().saturating_sub(t0);
            let (ts, ts_sync) = diagnostik::waktu_utc_iso();

            let muatan = telemetri::susun_inference(
                DEVICE_ID,
                diag.next_msg_id(DEVICE_ID, up_ms),
                ts,
                ts_sync,
                up_ms,
                FW_VERSION,
                sampel.mode,
                &hasil,
                lat_us,
                sampel.sumber_cuplikan,
            );

            if let Ok(payload) = serde_json::to_vec(&muatan) {
                if payload.len() <= MAX_PAYLOAD_BYTES {
                    if let Err(e) = client.publish(&topic_inference, QoS::AtLeastOnce, false, &payload) {
                        diag.publish_gagal_count += 1;
                        warn!("Gagal publish inference: {:?}", e);
                    } else {
                        info!(
                            "Inference terkirim: label={} ({:.1}%), lat={}us, sumber={}",
                            hasil.label,
                            hasil.kepercayaan * 100.0,
                            lat_us,
                            sampel.sumber_cuplikan
                        );
                    }
                }
            }
        }

        // Publikasi telemetry/health setiap 60 detik
        if limiter_health.boleh_kirim(up_ms) {
            let (ts, ts_sync) = diagnostik::waktu_utc_iso();
            let health = MuatanHealth {
                schema_version: SCHEMA_VERSION,
                device_id: DEVICE_ID,
                msg_id: diag.next_msg_id(DEVICE_ID, up_ms),
                ts,
                ts_sync,
                uptime_ms: up_ms,
                fw_version: FW_VERSION,
                mode: mode_operasi.as_str(),
                synthetic: false,
                heap_bebas_byte: diagnostik::heap_bebas_byte(),
                rssi_dbm: -50,
                reconnect_count: diag.reconnect_count,
                publish_gagal_count: diag.publish_gagal_count,
                reset_reason: diagnostik::reset_reason_str(),
                slot_aktif,
            };
            if let Ok(payload) = serde_json::to_vec(&health) {
                if client.publish(&topic_health, QoS::AtLeastOnce, false, &payload).is_err() {
                    diag.publish_gagal_count += 1;
                }
            }
        }

        led_state = !led_state;
        led.set_level(if led_state { Level::High } else { Level::Low })?;
        FreeRtos::delay_ms(200);
    }
}
