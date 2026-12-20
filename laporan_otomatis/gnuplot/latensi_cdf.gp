# Input: dat/latensi_cdf.dat (Col 1: inference_latency_us, Col 2: cumulative_probability)
load "gnuplot/umum.gp"
set output "gbr/latensi_cdf.pdf"

set xlabel "On-Device TinyML Inference Latency (us)"
set ylabel "Cumulative Probability (CDF)"
set yrange [0:1.05]
set xrange [0:*]
set key bottom right

plot "dat/latensi_cdf.dat" using 1:2 ls 1 with lines title "Empirical CDF (ESP32-S3 Int8)"
