# Masukan: dat/sebaran_label.dat (Kolom: 1 idx 2 label 3 jumlah 4 proporsi_persen)
load "gnuplot/umum.gp"
set output "gbr/sebaran_label.pdf"

set xlabel "Kelas gas hasil inferensi (Dataset D2)"
set ylabel "Jumlah baris data nyata (n = 10.911)"
set yrange [0:3050]
set boxwidth 0.58 relative
set style fill solid 0.82 border lc rgb "#1F3B5C"
unset key

plot "dat/sebaran_label.dat" using 1:3:xtic(2) with boxes lc rgb "#265C91", \
     "" using 1:($3+115):(sprintf("%d (%.1f%%)", $3, $4)) with labels font "Helvetica,8" notitle
