"""Tahap 5 Laporan Otomatis: Membangkitkan nilai.tex dengan sanitasi anti-template-injection (T-SEC-01 & T-SEC-02).

Pemakaian:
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


def sanitize_latex(text: str) -> str:
    """Netralkan karakter khusus LaTeX & buang pola perintah shell berbahaya."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", str(text))
    cleaned = cleaned.replace("`", "'")
    return "".join(LATEX_ESCAPES.get(ch, ch) for ch in cleaned)


def fmt_num(val: int | float, decimals: int | None = None) -> str:
    if decimals is None:
        return str(int(val))
    return f"{float(val):.{decimals}f}".replace(".", ",")


def run_security_self_test() -> None:
    """Uji T-SEC-01 & T-SEC-02: karakter khusus LaTeX & pola perintah shell dinetralkan."""
    malicious_latex = r"dev&1 \write18{id} % $ # _ { } ~ ^"
    malicious_shell = "$(rm -rf /); `whoami` | cat /etc/passwd"
    s1 = sanitize_latex(malicious_latex)
    s2 = sanitize_latex(malicious_shell)
    assert r"\write18" not in s1, "Perintah LaTeX tidak ternetralkan!"
    assert r"\&" in s1 and r"\%" in s1 and r"\$" in s1, "Karakter khusus LaTeX tidak di-escape!"
    assert "`" not in s2 and r"\$" in s2, "Pola shell tidak ternetralkan!"
    print("PASS T-SEC-01 & T-SEC-02: Sanitasi karakter khusus LaTeX & pola shell berhasil.")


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
    lat = s["kelatenan_ms"]
    ota = s["kampanye_ota"]

    lines = [
        "% DIBANGKITKAN OTOMATIS OLEH tools/bangkit_nilai.py -- JANGAN DIEDIT MANUAL.",
        f"% sumber  : {args.stat}",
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
        f"\\newcommand{{\\latensiMedian}}{{{fmt_num(lat['median'], 2)}}}",
        f"\\newcommand{{\\latensiPsembilanlima}}{{{fmt_num(lat['p95'], 2)}}}",
        f"\\newcommand{{\\latensiMaks}}{{{fmt_num(lat['maksimum'], 2)}}}",
        f"\\newcommand{{\\kampanyeOtaTotal}}{{{fmt_num(ota['total'])}}}",
        f"\\newcommand{{\\kampanyeOtaBerhasil}}{{{fmt_num(ota['berhasil'])}}}",
        f"\\newcommand{{\\kampanyeOtaRollback}}{{{fmt_num(ota['rollback'])}}}",
        f"\\newcommand{{\\kampanyeOtaGagal}}{{{fmt_num(ota['gagal'])}}}",
    ]
    Path(args.keluar).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"OK nilai.tex -> {args.keluar} (sha256_stat={stat_sha[:16]}...)")


if __name__ == "__main__":
    main()
