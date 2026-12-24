# Input: dat/ketersediaan.dat (Columns: 1 idx 2 session_label 3 duration_min)
load "gnuplot/umum.gp"
set output "gbr/ketersediaan.pdf"

set style data histograms
set style histogram cluster gap 1.5
set style fill pattern 4 border lc rgb "#1A202C"
set boxwidth 0.72

set xlabel "Continuous Online Session Index (g01-b01, gap threshold = 120 s)"
set ylabel "Session Duration (minutes)"
set yrange [0:*]
set xtics noenhanced rotate by -20 font "Nimbus Roman,8"
set key top right font "Nimbus Roman,8.5"

set arrow 1 from graph 0, first 30 to graph 1, first 30 nohead ls 9
set label 1 "Target I2 >= 30 min" at graph 0.42, first 44 font "Nimbus Roman,8.5" tc rgb "#842020"

plot "dat/ketersediaan.dat" using 3:xtic(2) lc rgb "#1E3A5F" title "Online Session Duration (min)"
