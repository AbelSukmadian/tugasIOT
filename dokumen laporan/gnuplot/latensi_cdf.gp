# Masukan: dat/latensi_cdf.dat (Kolom: 1 latensi_e2e_ms 2 proporsi_kumulatif)
# Nilai median=667.4 ms dan p95=1057.1 ms dari hasil/stat.json (tidak dihitung di gnuplot).
load "gnuplot/umum.gp"
set output "gbr/latensi_cdf.pdf"

set xlabel "End-to-end latency (ms)"
set ylabel "Cumulative proportion"
set yrange [0:1.05]
set xrange [0:1600]
set key bottom right reverse Left samplen 2 spacing 1.15

set arrow 1 from 667.4,0 to 667.4,1.0 nohead ls 2
set arrow 2 from 1057.1,0 to 1057.1,1.0 nohead ls 9
set label 1 "Median = 667,4 ms" at 688,0.22 font "Helvetica,8.5" tc rgb "#964800"
set label 2 "p95 = 1.057,1 ms" at 1078,0.62 font "Helvetica,8.5" tc rgb "#842020"

plot "dat/latensi_cdf.dat" using 1:2 ls 1 with lines title "Empirical CDF (n = 12.312)"
