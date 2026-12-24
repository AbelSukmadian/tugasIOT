use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::http::server::{Configuration as HttpServerConfig, EspHttpServer};
use esp_idf_svc::http::Method;
use esp_idf_svc::nvs::{EspDefaultNvsPartition, EspNvs};
use esp_idf_svc::wifi::{
    AccessPointConfiguration, AuthMethod, BlockingWifi, Configuration, EspWifi,
};
use log::{error, info, warn};
use std::net::UdpSocket;
use std::sync::{Arc, Mutex};
use std::thread;

const NVS_NAMESPACE: &str = "wifi_cfg";
const KEY_SSID: &str = "ssid";
const KEY_PASS: &str = "pass";
const KEY_MQTT_USER: &str = "mqtt_user";
const KEY_MQTT_PASS: &str = "mqtt_pass";

const AP_SSID: &str = "ESP32-Setup";

/// Baca SSID dan Password dari NVS partition.
pub fn get_saved_wifi(nvs_partition: &EspDefaultNvsPartition) -> Option<(String, String)> {
    let nvs = match EspNvs::new(nvs_partition.clone(), NVS_NAMESPACE, true) {
        Ok(nvs) => nvs,
        Err(e) => {
            warn!("Gagal membuka NVS namespace '{}': {:?}", NVS_NAMESPACE, e);
            return None;
        }
    };

    let mut ssid_buf = [0u8; 64];
    let mut pass_buf = [0u8; 64];

    let ssid = match nvs.get_str(KEY_SSID, &mut ssid_buf) {
        Ok(Some(s)) if !s.trim().is_empty() => s.to_string(),
        _ => return None,
    };

    let pass = match nvs.get_str(KEY_PASS, &mut pass_buf) {
        Ok(Some(s)) => s.to_string(),
        _ => String::new(),
    };

    Some((ssid, pass))
}

/// Simpan SSID dan Password baru ke NVS.
pub fn save_wifi(
    nvs_partition: &EspDefaultNvsPartition,
    ssid: &str,
    pass: &str,
) -> anyhow::Result<()> {
    let nvs = EspNvs::new(nvs_partition.clone(), NVS_NAMESPACE, true)?;
    nvs.set_str(KEY_SSID, ssid)?;
    nvs.set_str(KEY_PASS, pass)?;
    info!("WiFi credentials berhasil disimpan ke NVS: SSID='{}'", ssid);
    Ok(())
}

/// Baca kredensial MQTT (username & password) dari partisi NVS.
pub fn get_saved_mqtt(
    nvs_partition: &EspDefaultNvsPartition,
) -> (Option<String>, Option<String>) {
    let nvs = match EspNvs::new(nvs_partition.clone(), NVS_NAMESPACE, true) {
        Ok(nvs) => nvs,
        Err(e) => {
            warn!("Gagal membuka NVS namespace '{}': {:?}", NVS_NAMESPACE, e);
            return (None, None);
        }
    };

    let mut user_buf = [0u8; 64];
    let mut pass_buf = [0u8; 96];

    let user = match nvs.get_str(KEY_MQTT_USER, &mut user_buf) {
        Ok(Some(s)) if !s.trim().is_empty() => Some(s.to_string()),
        _ => None,
    };
    let pass = match nvs.get_str(KEY_MQTT_PASS, &mut pass_buf) {
        Ok(Some(s)) if !s.is_empty() => Some(s.to_string()),
        _ => None,
    };

    (user, pass)
}

/// Simpan kredensial MQTT (username & password) ke partisi NVS.
pub fn save_mqtt(
    nvs_partition: &EspDefaultNvsPartition,
    user: &str,
    pass: &str,
) -> anyhow::Result<()> {
    let nvs = EspNvs::new(nvs_partition.clone(), NVS_NAMESPACE, true)?;
    if !user.trim().is_empty() {
        nvs.set_str(KEY_MQTT_USER, user.trim())?;
    }
    if !pass.is_empty() {
        nvs.set_str(KEY_MQTT_PASS, pass)?;
    }
    info!("MQTT credentials berhasil disinkronkan ke NVS (user='{}')", user.trim());
    Ok(())
}

/// Simple URL percent-decoder untuk form data (application/x-www-form-urlencoded)
fn url_decode(input: &str) -> String {
    let mut result = String::with_capacity(input.len());
    let mut chars = input.chars().peekable();

    while let Some(c) = chars.next() {
        if c == '+' {
            result.push(' ');
        } else if c == '%' {
            let h1 = chars.next();
            let h2 = chars.next();
            if let (Some(c1), Some(c2)) = (h1, h2) {
                let hex_str = format!("{}{}", c1, c2);
                if let Ok(byte) = u8::from_str_radix(&hex_str, 16) {
                    result.push(byte as char);
                    continue;
                }
            }
            result.push('%');
        } else {
            result.push(c);
        }
    }
    result
}

/// Parse `ssid=...&pass=...&mqtt_user=...&mqtt_pass=...` dari body POST
fn parse_form_body(
    body: &str,
) -> (Option<String>, Option<String>, Option<String>, Option<String>) {
    let mut ssid = None;
    let mut pass = None;
    let mut mqtt_user = None;
    let mut mqtt_pass = None;

    for pair in body.split('&') {
        let mut parts = pair.splitn(2, '=');
        let key = parts.next().unwrap_or("");
        let val = parts.next().unwrap_or("");
        match key {
            "ssid" => ssid = Some(url_decode(val)),
            "pass" => pass = Some(url_decode(val)),
            "mqtt_user" => mqtt_user = Some(url_decode(val)),
            "mqtt_pass" => mqtt_pass = Some(url_decode(val)),
            _ => {}
        }
    }
    (ssid, pass, mqtt_user, mqtt_pass)
}

/// HTML UI untuk captive portal
fn portal_html() -> &'static str {
    r#"<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ESP32 WiFi Setup</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
      color: #f8fafc;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 16px;
    }
    .card {
      background: rgba(30, 41, 59, 0.85);
      backdrop-filter: blur(12px);
      border: 1px solid rgba(255, 255, 255, 0.1);
      border-radius: 16px;
      padding: 32px 24px;
      width: 100%;
      max-width: 400px;
      box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.5);
    }
    .badge {
      display: inline-block;
      background: rgba(56, 189, 248, 0.15);
      color: #38bdf8;
      font-size: 12px;
      font-weight: 600;
      padding: 4px 10px;
      border-radius: 9999px;
      margin-bottom: 12px;
    }
    h1 { font-size: 22px; font-weight: 700; margin-bottom: 6px; }
    p.desc { font-size: 14px; color: #94a3b8; margin-bottom: 24px; }
    .form-group { margin-bottom: 18px; }
    label { display: block; font-size: 13px; font-weight: 600; color: #cbd5e1; margin-bottom: 6px; }
    input[type="text"], input[type="password"] {
      width: 100%;
      padding: 12px 14px;
      background: rgba(15, 23, 42, 0.6);
      border: 1px solid #334155;
      border-radius: 8px;
      color: #fff;
      font-size: 14px;
      outline: none;
      transition: border-color 0.2s;
    }
    input[type="text"]:focus, input[type="password"]:focus {
      border-color: #38bdf8;
    }
    button {
      width: 100%;
      padding: 12px;
      background: #0284c7;
      color: white;
      border: none;
      border-radius: 8px;
      font-size: 15px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.2s;
      margin-top: 8px;
    }
    button:hover { background: #0369a1; }
    .note { margin-top: 18px; font-size: 12px; color: #64748b; text-align: center; }
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">&#9881; Device Config</span>
    <h1>ESP32 WiFi Setup</h1>
    <p class="desc">Masukkan data jaringan WiFi di sekitar Anda agar perangkat dapat terhubung.</p>
    <form action="/save" method="POST">
      <div class="form-group">
        <label for="ssid">Nama WiFi (SSID)</label>
        <input type="text" id="ssid" name="ssid" required placeholder="Contoh: MyHomeWiFi" autofocus>
      </div>
      <div class="form-group">
        <label for="pass">Kata Sandi WiFi (Password)</label>
        <input type="password" id="pass" name="pass" placeholder="Biarkan kosong jika tanpa password">
      </div>
      <div class="form-group">
        <label for="mqtt_user">MQTT Username (Opsional)</label>
        <input type="text" id="mqtt_user" name="mqtt_user" placeholder="Contoh: g01-b01">
      </div>
      <div class="form-group">
        <label for="mqtt_pass">MQTT Password (Opsional)</label>
        <input type="password" id="mqtt_pass" name="mqtt_pass" placeholder="Kosongkan jika sudah ada di NVS">
      </div>
      <button type="submit">Simpan &amp; Hubungkan</button>
    </form>
    <div class="note">Setelah disimpan, perangkat akan reboot dan mencoba terhubung ke jaringan tersebut.</div>
  </div>
</body>
</html>"#
}

/// HTML respon setelah submit
fn success_html(ssid: &str) -> String {
    format!(
        r#"<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Menyimpan...</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #0f172a; color: #f8fafc;
      min-height: 100vh; display: flex; align-items: center; justify-content: center;
      padding: 16px; text-align: center;
    }}
    .card {{
      background: #1e293b; border-radius: 16px; padding: 32px 24px; max-width: 380px;
      border: 1px solid rgba(255, 255, 255, 0.1);
    }}
    .icon {{ font-size: 48px; margin-bottom: 12px; }}
    h1 {{ font-size: 20px; color: #38bdf8; margin-bottom: 8px; }}
    p {{ font-size: 14px; color: #94a3b8; line-height: 1.5; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="icon">&#10004;</div>
    <h1>WiFi Tersimpan!</h1>
    <p>SSID <strong>{}</strong> telah disimpan.<br>Perangkat sedang reboot dan mencoba terhubung. Anda dapat menutup halaman ini.</p>
  </div>
</body>
</html>"#,
        ssid
    )
}

/// Menjalankan UDP DNS responder (port 53) untuk Captive Portal.
/// Menjawab semua DNS query dengan IP actual SoftAP.
fn start_dns_server(ip: std::net::Ipv4Addr) {
    let octets = ip.octets();
    thread::Builder::new()
        .stack_size(4096)
        .name("dns_server".into())
        .spawn(move || {
            let socket = match UdpSocket::bind("0.0.0.0:53") {
                Ok(s) => s,
                Err(e) => {
                    warn!("Gagal bind DNS socket port 53: {:?}. Captive redirect mungkin manual.", e);
                    return;
                }
            };
            info!("DNS Captive Portal aktif di port 53 (menjawab dengan IP: {})", ip);

            let mut buf = [0u8; 512];
            loop {
                let (len, src) = match socket.recv_from(&mut buf) {
                    Ok(res) => res,
                    Err(_) => continue,
                };

                if len < 12 {
                    continue;
                }

                // Bangun DNS response sederhana:
                // Byte 2: Flags (QR=1, Opcode=0, AA=1, RD=req_RD, RA=0)
                // Byte 3: RCODE=0
                buf[2] = 0x81;
                buf[3] = 0x80;
                // QDCOUNT: tetap sama (biasanya 1)
                // ANCOUNT = 1
                buf[6] = 0x00;
                buf[7] = 0x01;
                // NSCOUNT = 0, ARCOUNT = 0
                buf[8] = 0x00;
                buf[9] = 0x00;
                buf[10] = 0x00;
                buf[11] = 0x00;

                // Jawaban A Record ke IP SoftAP
                let answer = [
                    0xc0, 0x0c, // Name pointer ke offset 12 (Question)
                    0x00, 0x01, // Type A
                    0x00, 0x01, // Class IN
                    0x00, 0x00, 0x00, 0x3c, // TTL 60s
                    0x00, 0x04, // Data length 4
                    octets[0], octets[1], octets[2], octets[3],
                ];

                let mut resp_packet = Vec::with_capacity(len + answer.len());
                resp_packet.extend_from_slice(&buf[..len]);
                resp_packet.extend_from_slice(&answer);

                let _ = socket.send_to(&resp_packet, src);
            }
        })
        .ok();
}

fn write_resp_all(
    resp: &mut esp_idf_svc::http::server::Response<&mut esp_idf_svc::http::server::EspHttpConnection>,
    mut data: &[u8],
) -> anyhow::Result<()> {
    while !data.is_empty() {
        let n = resp.write(data)?;
        if n == 0 {
            break;
        }
        data = &data[n..];
    }
    Ok(())
}

/// Masuk ke mode SoftAP dan jalankan Captive Portal HTTP Server.
/// Fungsi ini akan memblokir thread hingga user berhasil submit form dan ESP32 di-restart.
pub fn start_captive_portal(
    blocking_wifi: &mut BlockingWifi<&mut EspWifi<'static>>,
    nvs_partition: EspDefaultNvsPartition,
    indikator: &mut crate::indikator::Indikator<'_>,
) -> anyhow::Result<()> {
    info!("=== Memulai SoftAP Captive Portal: '{}' ===", AP_SSID);

    // 1. Konfigurasi SoftAP
    let ap_config = Configuration::AccessPoint(AccessPointConfiguration {
        ssid: AP_SSID.try_into().unwrap(),
        channel: 1,
        auth_method: AuthMethod::None,
        max_connections: 4,
        ..Default::default()
    });

    blocking_wifi.set_configuration(&ap_config)?;
    blocking_wifi.start()?;

    let ip_info = blocking_wifi.wifi().ap_netif().get_ip_info()?;
    let ap_ip = ip_info.ip;
    info!("==================================================");
    info!("SoftAP aktif! SSID: '{}'", AP_SSID);
    info!("Silakan buka browser di: http://{}", ap_ip);
    info!("==================================================");

    // 2. Jalankan DNS redirect server di background dengan IP yang sesuai
    start_dns_server(ap_ip);

    // 3. Konfigurasi HTTP Server
    let server_config = HttpServerConfig {
        stack_size: 8192,
        ..Default::default()
    };
    let mut server = EspHttpServer::new(&server_config)?;

    // Shared state untuk restart setelah respons terkirim
    let should_restart = Arc::new(Mutex::new(false));

    // Handler: Halaman utama form
    server.fn_handler::<anyhow::Error, _>("/", Method::Get, |req| {
        let html = portal_html();
        let headers = [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Cache-Control", "no-cache, no-store, must-revalidate"),
        ];
        let mut resp = req.into_response(200, Some("OK"), &headers)?;
        write_resp_all(&mut resp, html.as_bytes())?;
        Ok(())
    })?;

    // Handler: Captive portal redirect untuk Android, iOS, Windows
    let redirect_url = format!("http://{}/", ap_ip);
    let redirect_location: &'static str = Box::leak(redirect_url.into_boxed_str());

    let redirect_handler = move |req: esp_idf_svc::http::server::Request<&mut esp_idf_svc::http::server::EspHttpConnection>| -> anyhow::Result<()> {
        let headers = [
            ("Location", redirect_location),
            ("Cache-Control", "no-cache, no-store, must-revalidate"),
        ];
        let mut resp = req.into_response(302, Some("Found"), &headers)?;
        write_resp_all(&mut resp, b"Redirecting...")?;
        Ok(())
    };

    server.fn_handler::<anyhow::Error, _>("/generate_204", Method::Get, redirect_handler)?;
    server.fn_handler::<anyhow::Error, _>("/gen_204", Method::Get, redirect_handler)?;
    server.fn_handler::<anyhow::Error, _>("/hotspot-detect.html", Method::Get, redirect_handler)?;
    server.fn_handler::<anyhow::Error, _>("/canonical.html", Method::Get, redirect_handler)?;
    server.fn_handler::<anyhow::Error, _>("/ncsi.txt", Method::Get, redirect_handler)?;
    server.fn_handler::<anyhow::Error, _>("/connecttest.txt", Method::Get, redirect_handler)?;

    // Handler: POST /save
    let nvs_clone = nvs_partition.clone();
    let restart_clone = should_restart.clone();

    server.fn_handler::<anyhow::Error, _>("/save", Method::Post, move |mut req| {
        let mut body_buf = vec![0u8; 512];
        let mut total_read = 0;

        loop {
            match req.read(&mut body_buf[total_read..]) {
                Ok(0) => break,
                Ok(n) => {
                    total_read += n;
                    if total_read >= body_buf.len() {
                        break;
                    }
                }
                Err(_) => break,
            }
        }

        let body_str = String::from_utf8_lossy(&body_buf[..total_read]);
        let (ssid_opt, pass_opt, mqtt_user_opt, mqtt_pass_opt) = parse_form_body(&body_str);

        match ssid_opt {
            Some(ref ssid) if !ssid.trim().is_empty() => {
                let pass = pass_opt.unwrap_or_default();
                info!("Menerima konfigurasi WiFi baru dari portal: SSID='{}'", ssid);

                if let (Some(mu), Some(mp)) = (mqtt_user_opt, mqtt_pass_opt) {
                    if !mu.trim().is_empty() || !mp.is_empty() {
                        let _ = save_mqtt(&nvs_clone, &mu, &mp);
                    }
                }

                let resp_html = success_html(ssid);
                let headers = [
                    ("Content-Type", "text/html; charset=utf-8"),
                    ("Connection", "close"),
                ];
                let mut resp = req.into_response(200, Some("OK"), &headers)?;
                write_resp_all(&mut resp, resp_html.as_bytes())?;

                if let Err(e) = save_wifi(&nvs_clone, ssid, &pass) {
                    error!("Gagal simpan WiFi ke NVS: {:?}", e);
                } else {
                    let mut lock = restart_clone.lock().unwrap();
                    *lock = true;
                }
            }
            _ => {
                let err_msg = "SSID tidak boleh kosong!";
                let headers = [("Content-Type", "text/plain; charset=utf-8")];
                let mut resp = req.into_response(400, Some("Bad Request"), &headers)?;
                write_resp_all(&mut resp, err_msg.as_bytes())?;
            }
        }
        Ok(())
    })?;

    // Loop pemantau: tunggu jika form sudah disubmit dan disimpan, lalu restart
    loop {
        indikator.tick();
        FreeRtos::delay_ms(500);
        let trigger = { *should_restart.lock().unwrap() };
        if trigger {
            info!("Memulai restart perangkat dalam 2 detik...");
            FreeRtos::delay_ms(2000);
            unsafe {
                esp_idf_svc::sys::esp_restart();
            }
        }
    }
}
