# Masukan: dat/latensi_cdf.dat (Kolom: 1 latensi_ms 2 proporsi_kumulatif)
# Nilai median=671.897 ms dan p95=1058.324 ms dari hasil/stat.json.
load "gnuplot/umum.gp"
set output "gbr/latensi_cdf.pdf"

set xlabel "End-to-end latency (ms)"
set ylabel "Cumulative proportion"
set yrange [0:1.05]
set xrange [0:1550]
set key bottom right reverse Left samplen 2 spacing 1.15

set arrow 1 from 671.897,0 to 671.897,1.0 nohead ls 2
set arrow 2 from 1058.324,0 to 1058.324,1.0 nohead ls 9
set label 1 "Median = 671,9 ms" at 690,0.22 font "Helvetica,8.5" tc rgb "#964800"
set label 2 "p95 = 1.058,3 ms" at 1075,0.62 font "Helvetica,8.5" tc rgb "#842020"

plot "dat/latensi_cdf.dat" using 1:2 ls 1 with lines title "Empirical CDF (n = 10.911)"
