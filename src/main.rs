mod akuisisi;
mod diagnostik;
mod indikator;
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
use esp_idf_svc::hal::peripherals::Peripherals;
use esp_idf_svc::mqtt::client::{EspMqttClient, EventPayload, QoS};
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use indikator::{Indikator, StatusIndikator};
use log::{error, info, warn};
use ota::{OtaAckPayload, OtaChunk, OtaClientFsm, OtaOffer, OtaState, OtaStatusPayload};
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

const FW_VERSION: &str = "1.0.8";
const FW_VERSION_CODE: u32 = 10008;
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
    OtaOffer(OtaOffer),
    OtaChunk(OtaChunk),
    WifiConfig(WifiConfigCommand),
}

fn jalankan_benchmark_latensi_papan() {
    let mut durasi_us = Vec::with_capacity(BENCHMARK_ITERASI);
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

fn terbitkan_ota_status(
    client: &mut EspMqttClient<'static>,
    topic: &str,
    diag: &mut Diagnostik,
    fsm: &OtaClientFsm,
    mode: ModeOperasi,
    slot_aktif: &'static str,
    alasan: Option<&'static str>,
) {
    let up = diagnostik::uptime_ms();
    let (ts, ts_sync) = diagnostik::waktu_utc_iso();
    let (campaign_id, chunk_total, fw_sasaran, slot_sasaran) = match &fsm.active_offer {
        Some(o) => (
            o.campaign_id.clone(),
            o.chunk_count,
            Some(o.fw_version.clone()),
            Some(if slot_aktif == "A" { "B" } else { "A" }),
        ),
        None => ("none".to_string(), 0, None, None),
    };
    let msg = OtaStatusPayload {
        schema_version: SCHEMA_VERSION,
        device_id: DEVICE_ID,
        msg_id: diag.next_msg_id(DEVICE_ID, up),
        ts,
        ts_sync,
        uptime_ms: up,
        fw_version: FW_VERSION,
        mode: mode.as_str(),
        synthetic: false,
        campaign_id,
        state: fsm.state.as_str(),
        state_sebelumnya: fsm.prev_state.map(|s| s.as_str()),
        alasan,
        chunk_diterima: fsm.received_seqs.len(),
        chunk_total,
        fw_version_berjalan: FW_VERSION,
        fw_version_sasaran: fw_sasaran,
        slot_aktif,
        slot_sasaran,
    };
    if let Ok(payload) = serde_json::to_vec(&msg) {
        if client.publish(topic, QoS::AtLeastOnce, false, &payload).is_err() {
            diag.publish_gagal_count += 1;
        }
    }
}

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();
    let slot_aktif = diagnostik::slot_aktif_str();
    let pending_verify = ota::apakah_pending_verify();
    info!(
        "=== Firmware IoT5 v{} (code={}, model={}, slot={}, pending_verify={}) mulai ===",
        FW_VERSION, FW_VERSION_CODE, model::MODEL_ID, slot_aktif, pending_verify
    );

    // 1. Uji kesetaraan 100 vektor acuan & benchmark 1000x SEBELUM menyalakan jaringan (Bagian 7.4 & 7.5)
    let ringkasan = inferensi::jalankan_uji_acuan(AMBANG_SELISIH_ACUAN, true);
    let self_test_inferensi_ok = ringkasan.lulus && inferensi::uji_satu_vektor_acuan(0, AMBANG_SELISIH_ACUAN);
    jalankan_benchmark_latensi_papan();

    let peripherals = Peripherals::take()?;
    let sys_loop = EspSystemEventLoop::take()?;
    let nvs = EspDefaultNvsPartition::take()?;

    let mut indikator = Indikator::new(peripherals.pins.gpio48, peripherals.pins.gpio2)?;
    let _wifi = jaringan::hubungkan_wifi(peripherals.modem, sys_loop, nvs.clone(), &mut indikator)?;
    let _sntp = jaringan::mulai_sntp();

    let mode_operasi = ModeOperasi::Replay;
    let mut akuisisi = Akuisisi::new(mode_operasi);
    let mut diag = Diagnostik::new();
    let mut ota_fsm = OtaClientFsm::new(FW_VERSION_CODE);
    let mut self_test_selesai = !pending_verify;
    if pending_verify {
        ota_fsm.transition(OtaState::SelfTest);
    }

    // Topik Kontrak MQTT v1.0
    let prefix = format!("iot5/{}/{}", TENANT_ID, DEVICE_ID);
    let topic_inference = format!("{}/telemetry/inference", prefix);
    let topic_health = format!("{}/telemetry/health", prefix);
    let topic_state = format!("{}/state/online", prefix);
    let topic_ota_offer = format!("{}/ota/offer", prefix);
    let topic_ota_chunk = format!("{}/ota/chunk", prefix);
    let topic_ota_status = format!("{}/ota/status", prefix);
    let topic_ota_ack = format!("{}/ota/ack", prefix);
    let topic_wifi = format!("{}/config/wifi", prefix);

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

    // Resolusi kredensial MQTT tanpa hardcode di image OTA publik (Bagian 16.4 & 17.1):
    // Jika dibangun lokal dengan `.env`, sinkronkan ke NVS; jika image OTA bersih
    // (`SKIP_EMBED_CREDENTIALS=1`), muat kredensial dari partisi NVS.
    if !MQTT_USER.is_empty() && !MQTT_PASS.is_empty() {
        let _ = wifi_config::save_mqtt(&nvs, MQTT_USER, MQTT_PASS);
    }
    let (nvs_mqtt_user, nvs_mqtt_pass) = wifi_config::get_saved_mqtt(&nvs);
    let resolved_mqtt_user: &'static str = if !MQTT_USER.is_empty() {
        MQTT_USER
    } else if let Some(u) = nvs_mqtt_user {
        Box::leak(u.into_boxed_str())
    } else {
        DEVICE_ID
    };
    let resolved_mqtt_pass: &'static str = if !MQTT_PASS.is_empty() {
        MQTT_PASS
    } else if let Some(p) = nvs_mqtt_pass {
        Box::leak(p.into_boxed_str())
    } else {
        warn!("Kredensial MQTT belum tersedia di NVS maupun env build.");
        ""
    };

    let (mut client, mut conn) = jaringan::buat_klien_mqtt(
        MQTT_URL,
        DEVICE_ID,
        resolved_mqtt_user,
        resolved_mqtt_pass,
        lwt_topic_static,
        lwt_bytes,
    )?;

    let (tx, rx) = mpsc::channel::<Msg>();
    let t_offer = topic_ota_offer.clone();
    let t_chunk = topic_ota_chunk.clone();
    let t_wifi = topic_wifi.clone();

    thread::Builder::new().stack_size(16384).spawn(move || {
        while let Ok(event) = conn.next() {
            match event.payload() {
                EventPayload::Connected(_) => {
                    let _ = tx.send(Msg::Connected);
                }
                EventPayload::Disconnected => {
                    let _ = tx.send(Msg::Disconnected);
                }
                EventPayload::Received { topic, data, .. } => {
                    if topic == Some(t_offer.as_str()) {
                        if let Ok(offer) = serde_json::from_slice::<OtaOffer>(data) {
                            let _ = tx.send(Msg::OtaOffer(offer));
                        }
                    } else if topic == Some(t_chunk.as_str()) {
                        if let Ok(chunk) = serde_json::from_slice::<OtaChunk>(data) {
                            let _ = tx.send(Msg::OtaChunk(chunk));
                        }
                    } else if topic == Some(t_wifi.as_str()) {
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

    loop {
        while let Ok(msg) = rx.try_recv() {
            match msg {
                Msg::Connected => {
                    info!("MQTT terhubung. Subscribe ota/offer, ota/chunk, config/wifi.");
                    let _ = client.subscribe(&topic_ota_offer, QoS::AtLeastOnce);
                    let _ = client.subscribe(&topic_ota_chunk, QoS::AtLeastOnce);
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

                    // Uji mandiri pasca-boot OTA (Lampiran B.4): 3 syarat wajib
                    if !self_test_selesai {
                        terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, None);
                        let sampel_uji = akuisisi.baca_berikutnya();
                        let hw_ok = sampel_uji.fitur.iter().all(|x| x.is_finite());
                        if hw_ok && self_test_inferensi_ok {
                            ota::konfirmasi_valid();
                            ota_fsm.transition(OtaState::Confirmed);
                            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, None);
                            ota_fsm.reset_ke_idle();
                            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, Some("kampanye_selesai"));
                            self_test_selesai = true;
                            indikator.tampilkan_ota_selesai_confirmed();
                        } else {
                            error!("SELF_TEST OTA GAGAL! Memicu rollback ke slot lama...");
                            indikator.tampilkan_ota_gagal();
                            ota_fsm.transition(OtaState::RolledBack);
                            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, Some("self_test_gagal"));
                            FreeRtos::delay_ms(1000);
                            ota::rollback_dan_reboot();
                        }
                    } else {
                        terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, None);
                        if ota_fsm.state == OtaState::Idle {
                            indikator.set_status(StatusIndikator::KonekWifi);
                        }
                    }
                }
                Msg::Disconnected => {
                    diag.reconnect_count += 1;
                    warn!("MQTT terputus (reconnect_count={})", diag.reconnect_count);
                    if ota_fsm.state == OtaState::Idle {
                        indikator.set_status(StatusIndikator::MqttPutus);
                    }
                }
                Msg::OtaOffer(offer) => {
                    let up = diagnostik::uptime_ms();
                    match ota_fsm.terima_offer(offer, up) {
                        Ok(()) => {
                            indikator.set_status(StatusIndikator::MenerimaOta);
                            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, None);
                        }
                        Err(alasan) => {
                            warn!("Manifes OTA ditolak: {}", alasan);
                            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, Some(alasan));
                            ota_fsm.reset_ke_idle();
                            indikator.tampilkan_ota_gagal();
                        }
                    }
                }
                Msg::OtaChunk(chunk) => {
                    match ota_fsm.terima_chunk(&chunk) {
                        Ok((hash_ok, done)) => {
                            indikator.denyut_ota_chunk();
                            let ack = OtaAckPayload {
                                schema_version: SCHEMA_VERSION,
                                campaign_id: &chunk.campaign_id,
                                device_id: DEVICE_ID,
                                seq: chunk.seq,
                                diterima: hash_ok,
                                chunk_hash_cocok: hash_ok,
                            };
                            if let Ok(p) = serde_json::to_vec(&ack) {
                                let _ = client.publish(&topic_ota_ack, QoS::AtLeastOnce, false, &p);
                            }
                            if done {
                                match ota_fsm.verifikasi_dan_tandai_boot() {
                                    Ok(()) => {
                                        terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, None);
                                        ota_fsm.transition(OtaState::Rebooting);
                                        terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, None);
                                        indikator.tampilkan_ota_siap_reboot();
                                        FreeRtos::delay_ms(500);
                                        unsafe { esp_idf_svc::sys::esp_restart(); }
                                    }
                                    Err(alasan) => {
                                        error!("Verifikasi OTA gagal: {}", alasan);
                                        terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, Some(alasan));
                                        ota_fsm.reset_ke_idle();
                                        indikator.tampilkan_ota_gagal();
                                    }
                                }
                            }
                        }
                        Err(alasan) => {
                            warn!("Gagal memproses potongan OTA: {}", alasan);
                            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, Some(alasan));
                            ota_fsm.reset_ke_idle();
                            indikator.tampilkan_ota_gagal();
                        }
                    }
                }
                Msg::WifiConfig(cmd) => {
                    let pass = cmd.pass.unwrap_or_default();
                    if wifi_config::save_wifi(&nvs, &cmd.ssid, &pass).is_ok() {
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

        // Cek tenggat unduhan OTA (T-OTA-03)
        if ota_fsm.cek_timeout_unduh(up_ms) {
            warn!("Tenggat unduhan OTA habis -> FAILED (unduh_tidak_lengkap)");
            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, Some("unduh_tidak_lengkap"));
            ota_fsm.reset_ke_idle();
            terbitkan_ota_status(&mut client, &topic_ota_status, &mut diag, &ota_fsm, mode_operasi, slot_aktif, Some("kampanye_dibatalkan"));
            indikator.tampilkan_ota_gagal();
        }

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
                        indikator.denyut_telemetri();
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

        indikator.tick();
        FreeRtos::delay_ms(200);
    }
}
