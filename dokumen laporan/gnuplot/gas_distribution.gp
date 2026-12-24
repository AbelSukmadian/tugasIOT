# Input: dat/gas_distribution.dat
# Col: 1 idx | 2 gas_name | 3 count | 4 share_pct | 5 mean_win_conf_pct | 6 mean_class_prob_pct
# Grayscale-safe: distinct luminance + fill patterns (solid, diagonal hatch, cross-hatch)
load "gnuplot/umum.gp"
set output "gbr/gas_distribution.pdf"

set style data histograms
set style histogram cluster gap 1.5
set style fill solid 0.88 border lc rgb "#1A202C"
set boxwidth 0.92

set xlabel "Gas Channel (Dataset D2 - 6 Classes)"
set ylabel "Percentage (%)"
set yrange [0:110]
set xtics rotate by -15 font "Nimbus Roman,9"
set key top right font "Nimbus Roman,8.5"

plot "dat/gas_distribution.dat" using 4:xtic(2) fs solid 0.90 border lc rgb "#1A202C" lc rgb "#1E3A5F" title "Detection Share (%)", \
     "" using 5 fs pattern 4 border lc rgb "#1A202C" lc rgb "#185636" title "Mean Winning Confidence (%)", \
     "" using 6 fs pattern 2 border lc rgb "#1A202C" lc rgb "#8C4A00" title "Mean Class Probability (%)"
