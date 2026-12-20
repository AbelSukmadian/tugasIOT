# Masukan: dat/penerimaan.dat (Kolom: 1 idx 2 bucket_utc 3 diterima 4 ditolak 5 duplikat)
load "gnuplot/umum.gp"
set output "gbr/penerimaan.pdf"

set xlabel "Bucket waktu (UTC, MM-DD_HH)"
set ylabel "Jumlah pesan (skala log)"
set logscale y
set yrange [0.8:10000]
set xtics rotate by -35 font "Helvetica,8"
set key top left reverse Left samplen 2 spacing 1.15
set style data linespoints

plot "dat/penerimaan.dat" using 1:($3>0?$3:1/0):xtic(2) ls 1 title "Diterima (accepted)", \
     "" using 1:($4>0?$4:1/0) ls 9 title "Ditolak ke DLQ (rejected)", \
     "" using 1:($5>0?$5:1/0) ls 2 title "Duplikat dibuang (dedup)"
