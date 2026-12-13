#!/usr/bin/env bash
# The 2025 drift run registered in docs/prereg-s18h-drift-2025.md (part 3): rule v2, the 2026
# model, the season, each month and each patch; one JSON report per batch, and each batch's
# exit code (0 ok, 3 alert, 4 too few games, 1 error: not judged) in exit-codes.txt.
# Run from the repository root in Git Bash. YEAR, NEW and OUT can be overridden (to try it on
# 2026: YEAR=2026 NEW=data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv OUT=/some/dir).
set -u
YEAR=${YEAR:-2025}
NEW=${NEW:-data/raw/${YEAR}_LoL_esports_match_data_from_OraclesElixir.csv}
OUT=${OUT:-docs/results/drift-$YEAR}
REF=data/raw/2026_LoL_esports_match_data_from_OraclesElixir.csv
END=$((YEAR + 1))-01-01
files=("$NEW")
if [ "$NEW" != "$REF" ]; then files+=("$REF"); fi  # trying it on 2026: read that file once
mkdir -p "$OUT"
: > "$OUT/exit-codes.txt"

run() {
    local name=$1
    shift
    uv run --no-sync rift-analytics drift --rule v2 --model models/oe2026/win15.joblib \
        --csv "${files[@]}" "$@" > "$OUT/$name.json"
    echo "$name $?" >> "$OUT/exit-codes.txt"
}

run season --since "$YEAR-01-01" --until "$END"
for m in 01 02 03 04 05 06 07 08 09 10 11 12; do
    if [ "$m" = 12 ]; then until=$END; else until=$(printf '%s-%02d-01' "$YEAR" $((10#$m + 1))); fi
    run "month-$YEAR-$m" --since "$YEAR-$m-01" --until "$until"
done
patches=$(uv run --no-sync python -c "import sys; from rift_analytics.model import games_from_csv
g = games_from_csv([sys.argv[1]]).dropna(subset=['patch'])
print('\n'.join(sorted(g['patch'].unique())))" "$NEW" | tr -d '\r')  # Windows Python: CRLF
for p in $patches; do
    run "patch-$p" --patch "$p" --since "$YEAR-01-01" --until "$END"
done
cat "$OUT/exit-codes.txt"
