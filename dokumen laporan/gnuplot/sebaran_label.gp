# Input: dat/sebaran_label.dat (Columns: 1 idx 2 label 3 count 4 share_pct)
load "gnuplot/umum.gp"
set output "gbr/sebaran_label.pdf"

set xlabel "Inferred Gas Class (Dataset D2)"
set ylabel "Valid Real Telemetry Rows"
set yrange [0:3200]
set boxwidth 0.58 relative
set style fill pattern 4 border lc rgb "#1A202C"
unset key

plot "dat/sebaran_label.dat" using 1:3:xtic(2) with boxes lc rgb "#1E3A5F", \
     "" using 1:($3+120):(sprintf("%d (%.1f%%)", $3, $4)) with labels font "Nimbus Roman,8.5" notitle
