# Masukan: dat/skor_per_lipatan_D2.dat
# Kolom: 1 jarak_bulan_dari_B1 2 macro_f1_utama 3 balanced_acc_utama 4 macro_f1_baseline 5 macro_f1_drift_B1
load "gnuplot/umum.gp"
set output "gbr/skor_per_lipatan.pdf"

set xlabel "Jarak waktu dari Batch 1 (bulan)"
set ylabel "Score (0-1)"
set yrange [0:1.05]
set key bottom left reverse Left samplen 2 spacing 1.1
set style data linespoints

plot "dat/skor_per_lipatan_D2.dat" using 1:2 ls 1 title "Model Utama Macro-F1 (expanding)", \
     "" using 1:3 ls 2 title "Model Utama Balanced Acc.", \
     "" using 1:4 ls 3 title "Baseline (C=1.0)", \
     "" using 1:5 ls 9 with linespoints title "Pure drift (train B1 only)"
