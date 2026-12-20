# Input: dat/ota_timeline.dat
# Col: 1 scenario_index | 2 t_start_s | 3 t_end_s | 4 state_color_code
load "gnuplot/umum.gp"
set output "gbr/ota_timeline.pdf"

set xlabel "Elapsed Time Since Campaign Start (s)"
set ylabel "OTA Verification Scenario Index (0..4)"
set yrange [-0.5:4.5]
set ytics 1
unset grid
set style fill solid 0.85 border lc rgb "#6E6E6E"

plot "dat/ota_timeline.dat" using (($2+$3)/2):1:(($3-$2)/2):(0.32):4 with boxxyerror lc variable notitle
