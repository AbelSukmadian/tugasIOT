# Input: dat/skor_per_lipatan_D2.dat
# Columns: 1 months_from_B1 2 macro_f1_main 3 balanced_acc_main 4 macro_f1_baseline 5 macro_f1_drift_B1
load "gnuplot/umum.gp"
set output "gbr/skor_per_lipatan.pdf"

set xlabel "Time Distance from Batch 1 (months)"
set ylabel "Score (0-1)"
set yrange [0:1.05]
set key bottom left reverse Left samplen 2 spacing 1.1
set style data linespoints

plot "dat/skor_per_lipatan_D2.dat" using 1:2 ls 1 title "Main Model Macro-F1 (Expanding CV)", \
     "" using 1:3 ls 2 title "Main Model Balanced Acc.", \
     "" using 1:4 ls 3 title "Baseline (C = 1.0)", \
     "" using 1:5 ls 9 with linespoints title "Pure Drift (Train B1 Only)"
