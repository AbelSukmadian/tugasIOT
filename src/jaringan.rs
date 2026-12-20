//! Modul jaringan: Wi-Fi (NVS + fallback Captive Portal), sinkronisasi SNTP UTC, dan koneksi MQTT + LWT.

use crate::indikator::{Indikator, StatusIndikator};
use crate::wifi_config;
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::hal::modem::Modem;
use esp_idf_svc::mqtt::client::{EspMqttClient, EspMqttConnection, LwtConfiguration, MqttClientConfiguration, QoS};
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::sntp::EspSntp;
use esp_idf_svc::wifi::{AuthMethod, BlockingWifi, ClientConfiguration, Configuration, EspWifi};
use log::{info, warn};

pub fn hubungkan_wifi(
    modem: Modem<'static>,
    sys_loop: EspSystemEventLoop,
    nvs: EspDefaultNvsPartition,
    indikator: &mut Indikator<'_>,
) -> anyhow::Result<Box<EspWifi<'static>>> {
    indikator.set_status(StatusIndikator::BelumKonekWifi);
    let mut wifi = Box::new(EspWifi::new(modem, sys_loop.clone(), Some(nvs.clone()))?);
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

        if blocking_wifi.set_configuration(&client_config).is_ok() && blocking_wifi.start().is_ok() {
            for attempt in 1..=3 {
                indikator.tick();
                info!("Mencoba menghubungkan ke WiFi '{}' (percobaan {}/3)...", ssid, attempt);
                if blocking_wifi.connect().is_ok() && blocking_wifi.wait_netif_up().is_ok() {
                    is_connected = true;
                    info!("Wi-Fi terhubung!");
                    indikator.set_status(StatusIndikator::KonekWifi);
                    break;
                }
                warn!("Gagal terhubung, mencoba ulang dalam 2 detik...");
                for _ in 0..4 {
                    indikator.tick();
                    FreeRtos::delay_ms(500);
                }
            }
        }
    } else {
        info!("Belum ada konfigurasi WiFi tersimpan di NVS.");
    }

    if !is_connected {
        warn!("Masuk ke mode SoftAP Captive Portal...");
        indikator.set_status(StatusIndikator::CaptivePortal);
        let _ = blocking_wifi.stop();
        wifi_config::start_captive_portal(&mut blocking_wifi, nvs, indikator)?;
    }

    Ok(wifi)
}

pub fn mulai_sntp() -> Option<EspSntp<'static>> {
    match EspSntp::new_default() {
        Ok(sntp) => {
            info!("SNTP UTC diinisialisasi.");
            Some(sntp)
        }
        Err(e) => {
            warn!("Gagal inisialisasi SNTP (ts_sync akan tetap false): {:?}", e);
            None
        }
    }
}

pub fn buat_klien_mqtt(
    url: &str,
    client_id: &'static str,
    username: &'static str,
    password: &'static str,
    lwt_topic: &'static str,
    lwt_payload: &'static [u8],
) -> anyhow::Result<(EspMqttClient<'static>, EspMqttConnection)> {
    let conf = MqttClientConfiguration {
        client_id: Some(client_id),
        username: if username.is_empty() { None } else { Some(username) },
        password: if password.is_empty() { None } else { Some(password) },
        buffer_size: 4096,
        lwt: Some(LwtConfiguration {
            topic: lwt_topic,
            payload: lwt_payload,
            qos: QoS::AtLeastOnce,
            retain: true,
        }),
        ..Default::default()
    };
    let (client, conn) = EspMqttClient::new(url, &conf)?;
    Ok((client, conn))
}
