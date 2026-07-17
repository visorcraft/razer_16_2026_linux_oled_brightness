#!/bin/sh
# Add and select the stable 2560x1600@120Hz mode on the internal panel.
set -eu

OUTPUT=${1:-eDP-1}

command -v kscreen-doctor >/dev/null 2>&1 || {
    echo "error: kscreen-doctor not found" >&2
    exit 1
}

outputs() {
    kscreen-doctor --outputs 2>&1 | sed 's/\x1b\[[0-9;]*m//g'
}

find_mode() {
    awk -v output="$OUTPUT" '
        $1 == "Output:" { in_output = ($3 == output); next }
        in_output && $1 == "Modes:" {
            for (i = 2; i <= NF; i++) {
                gsub(/[*!]/, "", $i)
                if ($i ~ /^[0-9]+:2560x1600@119\.[0-9]+$/) {
                    sub(/:.*/, "", $i)
                    print $i
                    exit
                }
            }
        }
    '
}

state=$(outputs)
if ! printf '%s\n' "$state" | awk -v output="$OUTPUT" '
    $1 == "Output:" && $3 == output { found = 1 }
    END { exit !found }
'; then
    echo "error: connected output '$OUTPUT' not found" >&2
    exit 1
fi

mode=$(find_mode <<EOF
$state
EOF
)

if [ -z "$mode" ]; then
    kscreen-doctor "output.${OUTPUT}.addCustomMode.2560.1600.120000.reduced"
    state=$(outputs)
    mode=$(find_mode <<EOF
$state
EOF
)
fi

if [ -z "$mode" ]; then
    echo "error: could not find 2560x1600@120Hz mode for '$OUTPUT'" >&2
    exit 1
fi

kscreen-doctor "output.${OUTPUT}.mode.${mode}"
printf 'Selected 2560x1600@120Hz reduced-blanking mode %s on %s.\n' "$mode" "$OUTPUT"
