# Input: dat/ota_timeline.dat
# Columns: 1 scenario_idx 2 t_start_s 3 t_end_s 4 state_code
# state_code: 1 DOWNLOADING 2 VERIFYING 3 SELF_TEST 4 CONFIRMED 5 FAILED 6 ROLLED_BACK
load "gnuplot/umum.gp"
set output "gbr/ota_timeline.pdf"

set xlabel "Elapsed Time Since Campaign Start (s)"
set ylabel "OTA Test Scenario"
set yrange [-0.6:4.8]
set xrange [0:6.4]
set ytics ("T-OTA-01 (Normal)" 0, "T-OTA-02 (Bad Hash)" 1, "T-OTA-03 (Drop)" 2, "T-OTA-04 (Self-Test)" 3, "T-OTA-05 (Watchdog)" 4) font "Nimbus Roman,8.5"
unset grid
set style fill solid 0.85 border lc rgb "#444444"
set key top right horizontal font "Nimbus Roman,7.5" samplen 1.5 spacing 1.0

plot "dat/ota_timeline.dat" using (($4==1)?($2+$3)/2:1/0):1:(($3-$2)/2):(0.30) with boxxyerror lc rgb "#265C91" title "DOWNLOADING", \
     "" using (($4==2)?($2+$3)/2:1/0):1:(($3-$2)/2):(0.30) with boxxyerror lc rgb "#185636" title "VERIFYING", \
     "" using (($4==3)?($2+$3)/2:1/0):1:(($3-$2)/2):(0.30) with boxxyerror lc rgb "#462D6E" title "SELF\\_TEST", \
     "" using (($4==4)?($2+$3)/2:1/0):1:(($3-$2)/2):(0.30) with boxxyerror lc rgb "#2E8B57" title "CONFIRMED", \
     "" using (($4==5)?($2+$3)/2:1/0):1:(($3-$2)/2):(0.30) with boxxyerror lc rgb "#B22222" title "FAILED", \
     "" using (($4==6)?($2+$3)/2:1/0):1:(($3-$2)/2):(0.30) with boxxyerror lc rgb "#D97706" title "ROLLED\\_BACK"
