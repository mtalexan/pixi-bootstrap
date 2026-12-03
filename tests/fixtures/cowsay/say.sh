#!/usr/bin/env -S bash -c 'd=$(dirname "$(readlink -e -- "$0")"); exec "$d/../../../pixi-bs" "$d" bash "$0" "$@"'
set -euo pipefail

printf 'cowsay-path=%s\n' "$(command -v cowsay)"
cowsay "$@"
