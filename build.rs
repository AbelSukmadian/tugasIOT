use std::fs;
use std::path::Path;

fn main() {
    embuild::espidf::sysenv::output();

    println!("cargo:rerun-if-changed=.env");

    // Suntikkan kredensial & identitas perangkat saat compile dari berkas lokal `.env`
    // (yang tercantum di .gitignore) agar tidak ada rahasia di kode sumber.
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
