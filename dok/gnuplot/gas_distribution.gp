# Input: dat/gas_distribution.dat
# Col: 1 idx | 2 gas_name | 3 count | 4 share_pct | 5 mean_win_conf_pct | 6 mean_class_prob_pct
load "gnuplot/umum.gp"
set output "gbr/gas_distribution.pdf"

set style data histograms
set style histogram cluster gap 1.4
set style fill solid 0.85 border lc rgb "#4A5568"
set boxwidth 0.9

set xlabel "Gas Channel (Dataset D2 — 6 Classes)"
set ylabel "Percentage (%)"
set yrange [0:108]
set xtics rotate by -15
set key top right

plot "dat/gas_distribution.dat" using 4:xtic(2) lc rgb "#3182CE" title "Detection Share (%)", \
     "" using 5 lc rgb "#38A169" title "Mean Winning Confidence (%)", \
     "" using 6 lc rgb "#ED8936" title "Mean Class Probability (%)"
