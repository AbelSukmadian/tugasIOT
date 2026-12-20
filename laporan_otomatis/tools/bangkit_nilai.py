"""Stage 5 Automated Report: Generate nilai.tex in English with strict LaTeX sanitization (T-SEC-01 & T-SEC-02).

Usage:
  python3 tools/bangkit_nilai.py --stat hasil/stat.json --keluar nilai.tex
  python3 tools/bangkit_nilai.py --test-sec
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

GAS_NAME_MAP = {
    "etanol": "Ethanol (C2H5OH)",
    "etilena": "Ethylene (C2H4)",
    "amonia": "Ammonia (NH3)",
    "asetaldehida": "Acetaldehyde (CH3CHO)",
    "aseton": "Acetone (C3H6O)",
    "toluena": "Toluene (C7H8)",
}

DLQ_REASON_MAP = {
    "json_tidak_sah": "invalid_json",
    "versi_tidak_dikenal": "unknown_schema_version",
    "id_tidak_cocok": "device_id_mismatch",
    "terlalu_besar": "payload_too_large",
    "tipe_salah": "invalid_field_type",
    "subtopik_tidak_dikenal": "unknown_subtopic",
}

SEVERITY_MAP = {
    "kritis": "Critical",
    "peringatan": "Warning",
    "info": "Info",
}


def sanitize_latex(text: str) -> str:
    """Neutralize all LaTeX special characters and dangerous shell patterns."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", str(text))
    cleaned = cleaned.replace("`", "'")
    return "".join(LATEX_ESCAPES.get(ch, ch) for ch in cleaned)


def fmt_num(val: int | float, decimals: int | None = None) -> str:
    if decimals is None:
        return f"{int(val):,}"
    return f"{float(val):,.{decimals}f}"


def fmt_dlq_reason(raw: str) -> str:
    if raw.startswith("medan_hilang:"):
        return "missing_field:" + raw[len("medan_hilang:"):]
    return DLQ_REASON_MAP.get(raw, raw)


def fmt_device_status(status: str, alasan: str) -> str:
    if status == "online":
        return "Online (boot)"
    if alasan == "shutdown":
        return "Graceful Offline (shutdown)"
    return f"Connection Lost ({alasan or 'will'})"


def run_security_self_test() -> None:
    """Verify T-SEC-01 & T-SEC-02: LaTeX control sequences and shell metacharacters are neutralized."""
    malicious_latex = r"dev&1 \write18{id} % $ # _ { } ~ ^"
    malicious_shell = "$(rm -rf /); `whoami` | cat /etc/passwd"
    s1 = sanitize_latex(malicious_latex)
    s2 = sanitize_latex(malicious_shell)
    assert r"\write18" not in s1, "LaTeX command was not neutralized!"
    assert r"\&" in s1 and r"\%" in s1 and r"\$" in s1, "LaTeX special characters not escaped!"
    assert "`" not in s2 and r"\$" in s2, "Shell pattern not neutralized!"
    print("PASS T-SEC-01 & T-SEC-02: LaTeX & shell sanitization verified.")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--stat")
    p.add_argument("--keluar")
    p.add_argument("--test-sec", action="store_true")
    args = p.parse_args()

    if args.test_sec:
        run_security_self_test()
        return

    stat_path = Path(args.stat)
    stat_bytes = stat_path.read_bytes()
    stat_sha = hashlib.sha256(stat_bytes).hexdigest()
    s = json.loads(stat_bytes.decode("utf-8"))

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    kp = s["kesehatan_penerimaan"]
    lat_ms = s["kelatenan_ms"]
    lat_us = s.get("kelatenan_inferensi_us", {"min": 0, "median": 0, "p95": 0, "maksimum": 0})
    lat_e2e = s.get("kelatenan_e2e_ms", {"n": 0, "median": 0, "p95": 0, "maksimum": 0})
    ota = s["kampanye_ota"]

    # Build sanitized LaTeX rows for Devices table
    devices = s.get("devices", [])
    if devices:
        dev_rows = []
        for d in devices:
            dev_rows.append(
                f"\\texttt{{{sanitize_latex(d['device_id'])}}} & "
                f"\\texttt{{{sanitize_latex(d['tenant'])}}} & "
                f"{sanitize_latex(fmt_device_status(d['status'], d['alasan']))} & "
                f"\\texttt{{{sanitize_latex(d['fw_version'])}}} & "
                f"{sanitize_latex(d['slot_aktif'])} & "
                f"{sanitize_latex(d['mode'])} & "
                f"\\texttt{{{sanitize_latex(d['last_seen_utc'])}}} \\\\"
            )
        tabel_perangkat = "\n".join(dev_rows)
    else:
        tabel_perangkat = "\\multicolumn{7}{c}{No edge devices registered in this period.} \\\\"

    # Build sanitized LaTeX rows for 6-Gas Channels Breakdown table
    gas_list = s.get("gas_breakdown", [])
    if gas_list:
        gas_rows = []
        for g in gas_list:
            gas_rows.append(
                f"\\#{int(g['idx'])} {sanitize_latex(g['name'])} & "
                f"\\texttt{{{sanitize_latex(g['formula'])}}} & "
                f"{fmt_num(g['count'])} & "
                f"{fmt_num(g['share_pct'], 1)}\\% & "
                f"{fmt_num(g['mean_win_conf_pct'], 1)}\\% & "
                f"{fmt_num(g['mean_class_prob_pct'], 1)}\\% & "
                f"{fmt_num(g['mean_latency_ms'], 3)} & "
                f"\\texttt{{{sanitize_latex(g['last_seen_utc'])}}} \\\\"
            )
        tabel_gas = "\n".join(gas_rows)
    else:
        tabel_gas = "\\multicolumn{8}{c}{No gas inference data recorded in this period.} \\\\"

    # Build sanitized LaTeX rows for DLQ reasons
    dlq_map: dict[str, int] = kp.get("rincian_alasan_tolak", {})
    if dlq_map:
        dlq_rows = [
            f"\\texttt{{{sanitize_latex(fmt_dlq_reason(k))}}} & {fmt_num(v)} \\\\"
            for k, v in sorted(dlq_map.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        tabel_dlq = "\n".join(dlq_rows)
    else:
        tabel_dlq = "\\multicolumn{2}{c}{No rejected messages in Dead Letter Queue.} \\\\"

    # Build sanitized LaTeX rows for OTA Campaigns table
    ota_hist = ota.get("riwayat", [])
    if ota_hist:
        ota_rows = []
        for c in ota_hist[:10]:
            chunks_str = f"{int(c['chunk_diterima'])}/{int(c['chunk_total'])}"
            ota_rows.append(
                f"\\texttt{{{sanitize_latex(c['campaign_id'])}}} & "
                f"\\texttt{{{sanitize_latex(c['device_id'])}}} & "
                f"\\texttt{{{sanitize_latex(c['fw_version'])}}} & "
                f"\\texttt{{{sanitize_latex(c['state'])}}} & "
                f"{sanitize_latex(chunks_str)} & "
                f"{fmt_num(c['duration_s'])}s & "
                f"\\texttt{{{sanitize_latex(c['updated_utc'])}}} \\\\"
            )
        tabel_ota = "\n".join(ota_rows)
    else:
        tabel_ota = "\\multicolumn{7}{c}{No OTA firmware campaigns recorded in this period.} \\\\"

    # Build sanitized LaTeX rows for Alarms table
    alarms = s.get("alarms", [])
    if alarms:
        alarm_rows = []
        for a in alarms[:8]:
            sev = SEVERITY_MAP.get(str(a["severity"]).lower(), str(a["severity"]))
            kind = "high_latency" if a["kind"] == "latensi_tinggi" else str(a["kind"])
            val_thr = f"{fmt_num(a['value'], 1)} / {fmt_num(a['threshold'], 1)}"
            alarm_rows.append(
                f"\\texttt{{{sanitize_latex(a['ts_utc'])}}} & "
                f"\\texttt{{{sanitize_latex(a['device_id'])}}} & "
                f"{sanitize_latex(sev)} & "
                f"\\texttt{{{sanitize_latex(kind)}}} & "
                f"{sanitize_latex(val_thr)} \\\\"
            )
        tabel_alarm = "\n".join(alarm_rows)
    else:
        tabel_alarm = "\\multicolumn{5}{c}{No active or historical alarms recorded.} \\\\"

    # Build sanitized LaTeX rows for Recent Telemetry History Log table
    recent = s.get("recent_history", [])
    if recent:
        hist_rows = []
        for r in recent[:15]:
            lbl = GAS_NAME_MAP.get(str(r["label_key"]).lower(), str(r["label_key"]))
            lat_txt = f"{fmt_num(r['latency_ms'], 2)} ms ({fmt_num(r['latency_us'])} us)"
            hist_rows.append(
                f"\\texttt{{{sanitize_latex(r['ts_utc'])}}} & "
                f"\\texttt{{{sanitize_latex(r['device_id'])}}} & "
                f"{sanitize_latex(lbl)} & "
                f"{fmt_num(r['confidence_pct'], 1)}\\% & "
                f"{sanitize_latex(lat_txt)} & "
                f"\\texttt{{{sanitize_latex(r['fw_version'])}}} & "
                f"\\texttt{{{sanitize_latex(r['source'])}}} \\\\"
            )
        tabel_histori = "\n".join(hist_rows)
    else:
        tabel_histori = "\\multicolumn{7}{c}{No valid telemetry records available.} \\\\"

    lines = [
        "% AUTOMATICALLY GENERATED BY tools/bangkit_nilai.py -- DO NOT EDIT MANUALLY.",
        f"% source  : {args.stat}",
        f"% sha256  : {stat_sha}",
        f"\\newcommand{{\\periodeAwal}}{{{sanitize_latex(s['periode_awal'])}}}",
        f"\\newcommand{{\\periodeAkhir}}{{{sanitize_latex(s['periode_akhir'])}}}",
        f"\\newcommand{{\\waktuBangkit}}{{{sanitize_latex(now_utc)}}}",
        f"\\newcommand{{\\versiPembangkit}}{{{sanitize_latex(s['versi_pembangkit'])}}}",
        f"\\newcommand{{\\jumlahPerangkat}}{{{fmt_num(s['jumlah_perangkat'])}}}",
        f"\\newcommand{{\\barisDipakai}}{{{fmt_num(s['baris_dipakai'])}}}",
        f"\\newcommand{{\\barisDikecualikan}}{{{fmt_num(s['baris_dikecualikan'])}}}",
        f"\\newcommand{{\\hashStat}}{{{sanitize_latex(stat_sha)}}}",
        f"\\newcommand{{\\pesanDiterima}}{{{fmt_num(kp['pesan_diterima'])}}}",
        f"\\newcommand{{\\pesanDitolak}}{{{fmt_num(kp['pesan_ditolak'])}}}",
        f"\\newcommand{{\\pesanDuplikat}}{{{fmt_num(kp['pesan_duplikat'])}}}",
        f"\\newcommand{{\\lajuPenolakan}}{{{fmt_num(kp['laju_penolakan_persen'], 2)}}}",
        f"\\newcommand{{\\latensiMinUs}}{{{fmt_num(lat_us.get('min', 0), 0)}}}",
        f"\\newcommand{{\\latensiMedianUs}}{{{fmt_num(lat_us.get('median', 0), 0)}}}",
        f"\\newcommand{{\\latensiPsembilanlimaUs}}{{{fmt_num(lat_us.get('p95', 0), 0)}}}",
        f"\\newcommand{{\\latensiMaksUs}}{{{fmt_num(lat_us.get('maksimum', 0), 0)}}}",
        f"\\newcommand{{\\latensiMedian}}{{{fmt_num(lat_ms['median'], 3)}}}",
        f"\\newcommand{{\\latensiPsembilanlima}}{{{fmt_num(lat_ms['p95'], 3)}}}",
        f"\\newcommand{{\\latensiMaks}}{{{fmt_num(lat_ms['maksimum'], 3)}}}",
        f"\\newcommand{{\\latensiEtwoEMedian}}{{{fmt_num(lat_e2e.get('median', 0), 1)}}}",
        f"\\newcommand{{\\latensiEtwoEPsembilanlima}}{{{fmt_num(lat_e2e.get('p95', 0), 1)}}}",
        f"\\newcommand{{\\latensiEtwoEMaks}}{{{fmt_num(lat_e2e.get('maksimum', 0), 1)}}}",
        f"\\newcommand{{\\kampanyeOtaTotal}}{{{fmt_num(ota['total'])}}}",
        f"\\newcommand{{\\kampanyeOtaBerhasil}}{{{fmt_num(ota['berhasil'])}}}",
        f"\\newcommand{{\\kampanyeOtaRollback}}{{{fmt_num(ota['rollback'])}}}",
        f"\\newcommand{{\\kampanyeOtaGagal}}{{{fmt_num(ota['gagal'])}}}",
        f"\\newcommand{{\\tabelPerangkat}}{{\n{tabel_perangkat}\n}}",
        f"\\newcommand{{\\tabelGas}}{{\n{tabel_gas}\n}}",
        f"\\newcommand{{\\tabelDlq}}{{\n{tabel_dlq}\n}}",
        f"\\newcommand{{\\tabelOta}}{{\n{tabel_ota}\n}}",
        f"\\newcommand{{\\tabelAlarm}}{{\n{tabel_alarm}\n}}",
        f"\\newcommand{{\\tabelHistori}}{{\n{tabel_histori}\n}}",
    ]
    Path(args.keluar).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"OK nilai.tex -> {args.keluar} (sha256_stat={stat_sha[:16]}...)")


if __name__ == "__main__":
    main()
