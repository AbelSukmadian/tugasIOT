#!/usr/bin/env bash
# Usage  : ./jalankan.sh <start_date> <end_date>
# Example: ./jalankan.sh 2026-12-01 2026-12-31
set -euo pipefail

AWAL="${1:?start date is required (YYYY-MM-DD)}"
AKHIR="${2:?end date is required (YYYY-MM-DD)}"
KERJA="$(mktemp -d)"
trap 'rm -rf "$KERJA"' EXIT

mkdir -p dat gbr hasil

python3 tools/agregasi.py --awal "$AWAL" --akhir "$AKHIR" --keluar dat/
python3 tools/statistik.py --masukan dat/ --keluar hasil/stat.json
sha256sum hasil/stat.json > hasil/stat.json.sha256

for gp in gnuplot/latensi_cdf.gp gnuplot/ketersediaan.gp gnuplot/gas_distribution.gp gnuplot/ota_timeline.gp gnuplot/skor_per_lipatan.gp; do
    if [ -f "$gp" ]; then
        gnuplot "$gp"
    fi
done

python3 tools/bangkit_nilai.py --stat hasil/stat.json --keluar nilai.tex

# Compile LaTeX WITHOUT shell-escape, bounded by timeout, in an isolated temp workspace
for _ in 1 2; do
    timeout 120 pdflatex -interaction=nonstopmode -no-shell-escape \
        -output-directory "$KERJA" templat/laporan.tex >/dev/null
done

TGL="$(date -u +%Y%m%d)"
cp "$KERJA/laporan.pdf" "hasil/laporan_${TGL}.pdf"
cp "$KERJA/laporan.log" "hasil/laporan_otomatis.log"
sha256sum "hasil/laporan_${TGL}.pdf" > "hasil/laporan_${TGL}.pdf.sha256"
echo "DONE: hasil/laporan_${TGL}.pdf (stat_sha256=$(cut -d' ' -f1 hasil/stat.json.sha256))"
