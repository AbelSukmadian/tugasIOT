use std::fs;
use std::path::Path;

fn main() {
    embuild::espidf::sysenv::output();

    println!("cargo:rerun-if-changed=.env");
    println!("cargo:rerun-if-env-changed=SKIP_EMBED_CREDENTIALS");

    let skip_creds = std::env::var("SKIP_EMBED_CREDENTIALS")
        .map(|v| v == "1" || v.eq_ignore_ascii_case("true"))
        .unwrap_or(false);

    // Suntikkan konfigurasi dari berkas lokal `.env` (tercantum di .gitignore).
    // Saat membangun berkas `.bin` untuk distribusi OTA / repositori publik
    // (`SKIP_EMBED_CREDENTIALS=1`), `MQTT_USER` dan `MQTT_PASS` TIDAK disematkan
    // ke dalam `.rodata` image dan akan dibaca dari partisi NVS pada saat runtime.
    let env_path = Path::new(".env");
    if let Ok(content) = fs::read_to_string(env_path) {
        for raw_line in content.lines() {
            let line = raw_line.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            if let Some((k, v)) = line.split_once('=') {
                let key = k.trim();
                let val = v.trim().trim_matches('"').trim_matches('\'');
                if skip_creds && matches!(key, "MQTT_USER" | "MQTT_PASS") {
                    continue;
                }
                if matches!(
                    key,
                    "MQTT_URL" | "MQTT_USER" | "MQTT_PASS" | "TENANT_ID" | "DEVICE_ID"
                ) {
                    println!("cargo:rustc-env={}={}", key, val);
                }
            }
        }
    }
}
