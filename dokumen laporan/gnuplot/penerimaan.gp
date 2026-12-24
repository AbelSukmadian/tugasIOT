# Input: dat/penerimaan.dat (Columns: 1 idx 2 bucket_utc 3 accepted 4 rejected 5 duplicated)
load "gnuplot/umum.gp"
set output "gbr/penerimaan.pdf"

set xlabel "Hourly Bucket (UTC, MM-DD_HH)"
set ylabel "Message Count (log scale)"
set logscale y
set yrange [0.8:10000]
set xtics rotate by -35 font "Nimbus Roman,8.5"
set key top left reverse Left samplen 2 spacing 1.15
set style data linespoints

plot "dat/penerimaan.dat" using 1:($3>0?$3:1/0):xtic(2) ls 1 title "Accepted", \
     "" using 1:($4>0?$4:1/0) ls 9 title "Rejected (DLQ)", \
     "" using 1:($5>0?$5:1/0) ls 2 title "Deduplicated (QoS 1)"
