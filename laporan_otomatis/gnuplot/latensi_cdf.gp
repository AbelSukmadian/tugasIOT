# Input: dat/latensi_cdf.dat (Col 1: e2e_latency_ms, Col 2: cumulative_probability)
load "gnuplot/umum.gp"
set output "gbr/latensi_cdf.pdf"

set xlabel "End-to-End Ingestion Latency (ms)"
set ylabel "Cumulative Probability (CDF)"
set yrange [0:1.05]
set xrange [0:1800]
set key bottom right font "Nimbus Roman,9"

plot "dat/latensi_cdf.dat" using 1:2 ls 1 with lines title "Empirical E2E Latency CDF (SNTP-Synced)"
