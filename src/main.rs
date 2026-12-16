mod ota;
mod model;
mod wifi_config;

use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::delay::{Ets, FreeRtos};
use esp_idf_svc::hal::gpio::{Level, PinDriver, Pull};
use esp_idf_svc::hal::peripherals::Peripherals;
use esp_idf_svc::mqtt::client::{EspMqttClient, EventPayload, MqttClientConfiguration, QoS};
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::ota::EspOta;
use esp_idf_svc::wifi::{AuthMethod, BlockingWifi, ClientConfiguration, Configuration, EspWifi};
use log::{error, info, warn};
use serde::Deserialize;
use serde::Serialize;
use std::collections::VecDeque;
use std::sync::mpsc;
use std::thread;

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
const FW_VERSION: &str = "0.14.0";
const TELEMETRY_INTERVAL_MS: u32 = 2_000;
const SENSOR_WINDOW_SIZE: usize = 10;

#[derive(Serialize)]
struct Telemetry { 
    device_id: &'static str,
    label: &'static str,
    confidence: f32,
    inference_time_ms: i32,
    ram_usage_kb: u32,
    temperature: f32,
    humidity: f32,
    firmware_version: &'static str,
}

#[derive(Deserialize)]
struct OtaCommand {
    version: String,
    url: String,
}

#[derive(Deserialize)]
struct WifiConfigCommand {
    ssid: String,
    #[serde(default)]
    pass: Option<String>,
}

enum Msg {
    Connected,
    Ota(OtaCommand),
    WifiConfig(WifiConfigCommand),
}

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();
    info!("=== Firmware v{} (WiFi Cloud & Portal Enabled) mulai ===", FW_VERSION);

    let mut ota = EspOta::new()?;
    if let Err(e) = ota.mark_running_slot_valid() {
        warn!("Gagal menandai firmware aktif sebagai valid: {:?}", e);
    }

    let peripherals = Peripherals::take()?;
    let sys_loop = EspSystemEventLoop::take()?;
    let nvs = EspDefaultNvsPartition::take()?;

    // ---- LED Internal (GPIO48) ----
    let mut led = PinDriver::output(peripherals.pins.gpio48)?;
    info!("LED internal siap di GPIO48");
    let mut dht_pin = PinDriver::input_output_od(peripherals.pins.gpio4, Pull::Up)?;
    let mut dht_delay = Ets;

    // ---- Wi-Fi Setup (NVS Storage + SoftAP Captive Portal fallback) ----
    let mut wifi = Box::new(EspWifi::new(
        peripherals.modem,
        sys_loop.clone(),
        Some(nvs.clone()),
    )?);
    let mut blocking_wifi = BlockingWifi::wrap(wifi.as_mut(), sys_loop.clone())?;

    let saved_wifi = wifi_config::get_saved_wifi(&nvs);
    let mut is_connected = false;

    if let Some((ssid, pass)) = saved_wifi {
        info!("Kredensial WiFi ditemukan di NVS: SSID='{}'", ssid);
        let auth_method = if pass.is_empty() {
            AuthMethod::None
        } else {
            AuthMethod::WPA2Personal
        };

        let client_config = Configuration::Client(ClientConfiguration {
            ssid: ssid.as_str().try_into().unwrap_or_default(),
            bssid: None,
            auth_method,
            password: pass.as_str().try_into().unwrap_or_default(),
            channel: None,
            ..Default::default()
        });

        if let Ok(_) = blocking_wifi.set_configuration(&client_config) {
            if let Ok(_) = blocking_wifi.start() {
                for attempt in 1..=3 {
                    info!("Mencoba menghubungkan ke WiFi '{}' (percobaan {}/3)...", ssid, attempt);
                    if blocking_wifi.connect().is_ok() && blocking_wifi.wait_netif_up().is_ok() {
                        is_connected = true;
                        info!("Wi-Fi terhubung!");
                        break;
                    }
                    warn!("Gagal terhubung, mencoba ulang dalam 2 detik...");
                    FreeRtos::delay_ms(2000);
                }
            }
        }
    } else {
        info!("Belum ada konfigurasi WiFi tersimpan di NVS.");
    }

    // Jika belum tersimpan atau gagal terhubung setelah 3x percobaan,
    // aktifkan SoftAP Captive Portal untuk setup via browser web.
    if !is_connected {
        warn!("Masuk ke mode SoftAP Captive Portal...");
        let _ = blocking_wifi.stop();
        wifi_config::start_captive_portal(&mut blocking_wifi, nvs.clone())?;
        // Catatan: start_captive_portal akan memblokir dan me-reboot device saat form disubmit.
    }

    // ---- MQTT Setup ----
    let ota_topic = format!("esp32/{}/ota/command", DEVICE_ID);
    let wifi_topic = format!("esp32/{}/config/wifi", DEVICE_ID);
    let status_topic = format!("esp32/{}/status", DEVICE_ID);
    let telemetry_topic = format!("esp32/{}/telemetry", DEVICE_ID);

    let ota_topic_thread = ota_topic.clone();
    let wifi_topic_thread = wifi_topic.clone();
    let (tx, rx) = mpsc::channel::<Msg>();

    let conf = MqttClientConfiguration {
        client_id: Some(DEVICE_ID),
        username: Some(MQTT_USER),
        password: Some(MQTT_PASS),
        ..Default::default()
    };
    let (mut client, mut conn) = EspMqttClient::new(MQTT_URL, &conf)?;

    // Thread MQTT event reader
    thread::Builder::new().stack_size(12288).spawn(move || {
        while let Ok(event) = conn.next() {
            match event.payload() {
                EventPayload::Connected(_) => {
                    let _ = tx.send(Msg::Connected);
                }
                EventPayload::Received { topic, data, .. } => {
                    let raw_msg = std::str::from_utf8(data).unwrap_or("invalid utf8");
                    log::info!("Pesan MQTT Masuk! Topic: {:?} | Data: {}", topic, raw_msg);

                    if topic == Some(ota_topic_thread.as_str()) {
                        match serde_json::from_slice::<OtaCommand>(data) {
                            Ok(cmd) => {
                                let _ = tx.send(Msg::Ota(cmd));
                            }
                            Err(e) => {
                                log::error!("Gagal parsing JSON OTA: {:?}", e);
                            }
                        }
                    } else if topic == Some(wifi_topic_thread.as_str()) {
                        match serde_json::from_slice::<WifiConfigCommand>(data) {
                            Ok(cmd) => {
                                let _ = tx.send(Msg::WifiConfig(cmd));
                            }
                            Err(e) => {
                                log::error!("Gagal parsing JSON WiFi config: {:?}", e);
                            }
                        }
                    }
                }
                EventPayload::Disconnected => warn!("MQTT terputus"),
                _ => {}
            }
        }
    })?;

    // ---- Loop utama: LED Blink, OTA listener & WiFi Remote Config ----
    let mut led_state = false;
    let mut tick: u32 = 0;
    let mut last_sensor_read = 0;
    let mut feature_window = VecDeque::with_capacity(SENSOR_WINDOW_SIZE * 2);

    loop {
        // 1. Proses pesan MQTT
        while let Ok(msg) = rx.try_recv() {
            match msg {
                Msg::Connected => {
                    info!("MQTT terhubung, subscribe {} & {}", ota_topic, wifi_topic);
                    if let Err(e) = client.subscribe(&ota_topic, QoS::AtLeastOnce) {
                        warn!("Subscribe OTA gagal: {:?}", e);
                    }
                    if let Err(e) = client.subscribe(&wifi_topic, QoS::AtLeastOnce) {
                        warn!("Subscribe WiFi Config gagal: {:?}", e);
                    }

                    let payload = format!(
                        r#"{{"device_id":"{}","fw":"{}","status":"online"}}"#,
                        DEVICE_ID, FW_VERSION
                    );
                    let _ = client.publish(
                        &status_topic,
                        QoS::AtLeastOnce,
                        false,
                        payload.as_bytes(),
                    );
                }
                Msg::Ota(cmd) => {
                    if cmd.version == FW_VERSION {
                        info!("OTA diabaikan: versi {} sudah berjalan", cmd.version);
                    } else {
                        info!("OTA diterima: v{} dari {}", cmd.version, cmd.url);
                        let url = cmd.url.clone();
                        if let Err(e) = thread::Builder::new()
                            .stack_size(65536) // 64KB
                            .spawn(move || {
                                if let Err(e) = ota::perform_ota_update(&url) {
                                    error!("OTA gagal: {}", e);
                                }
                            })
                        {
                            error!("Gagal spawn OTA thread: {}", e);
                        }
                    }
                }
                Msg::WifiConfig(cmd) => {
                    info!("Menerima instruksi update WiFi dari Cloud: SSID='{}'", cmd.ssid);
                    let pass = cmd.pass.unwrap_or_default();
                    match wifi_config::save_wifi(&nvs, &cmd.ssid, &pass) {
                        Ok(_) => {
                            info!("WiFi baru berhasil disimpan ke NVS. Mengirim konfirmasi & reboot...");
                            let payload = format!(
                                r#"{{"device_id":"{}","status":"wifi_updated","new_ssid":"{}"}}"#,
                                DEVICE_ID, cmd.ssid
                            );
                            let _ = client.publish(
                                &status_topic,
                                QoS::AtLeastOnce,
                                false,
                                payload.as_bytes(),
                            );
                            FreeRtos::delay_ms(1500);
                            unsafe {
                                esp_idf_svc::sys::esp_restart();
                            }
                        }
                        Err(e) => {
                            error!("Gagal menyimpan WiFi baru ke NVS: {:?}", e);
                            let payload = format!(
                                r#"{{"device_id":"{}","status":"wifi_update_failed","error":"{}"}}"#,
                                DEVICE_ID, e
                            );
                            let _ = client.publish(
                                &status_topic,
                                QoS::AtLeastOnce,
                                false,
                                payload.as_bytes(),
                            );
                        }
                    }
                }
            }
        }

        if tick.wrapping_mul(200) >= last_sensor_read + TELEMETRY_INTERVAL_MS {
            last_sensor_read = tick.wrapping_mul(200);
            match dht_sensor::dht22::blocking::read(&mut dht_delay, &mut dht_pin) {
                Ok(reading) => {
                    feature_window.push_back(reading.temperature);
                    feature_window.push_back(reading.relative_humidity);
                    while feature_window.len() > SENSOR_WINDOW_SIZE * 2 {
                        feature_window.pop_front();
                    }

                    if feature_window.len() == SENSOR_WINDOW_SIZE * 2 {
                        let features: Vec<f32> = feature_window.iter().copied().collect();
                        let result = model::classify(&features);
                        let telemetry = Telemetry {
                            device_id: DEVICE_ID,
                            label: result.label_name(),
                            confidence: result.confidence,
                            inference_time_ms: result.inference_time_ms,
                            ram_usage_kb: unsafe {
                                esp_idf_svc::sys::esp_get_free_heap_size() / 1024
                            },
                            temperature: reading.temperature,
                            humidity: reading.relative_humidity,
                            firmware_version: FW_VERSION,
                        };

                        match serde_json::to_vec(&telemetry) {
                            Ok(payload) => {
                                if let Err(e) = client.publish(
                                    &telemetry_topic,
                                    QoS::AtLeastOnce,
                                    false,
                                    &payload,
                                ) {
                                    warn!("Gagal mengirim telemetri: {:?}", e);
                                } else {
                                    info!(
                                        "Telemetri terkirim: label={}, suhu={:.1}C, kelembapan={:.1}%",
                                        telemetry.label, telemetry.temperature, telemetry.humidity
                                    );
                                }
                            }
                            Err(e) => warn!("Gagal serialisasi telemetri: {:?}", e),
                        }
                    }
                }
                Err(e) => warn!("Gagal membaca DHT22 di GPIO4: {:?}", e),
            }
        }

        // 2. Toggle LED setiap iterasi loop (200ms)
        led_state = !led_state;
        led.set_level(if led_state { Level::High } else { Level::Low })?;
        tick += 1;

        FreeRtos::delay_ms(200);
    }
}
