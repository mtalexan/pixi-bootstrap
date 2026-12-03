#!/usr/bin/env -S bash -c 'd=$(dirname "$(readlink -e -- "$0")"); exec "$d/../pixi-bs" "$d/.." bash "$0" "$@"'
set -euo pipefail

test_dir=$(dirname "$(readlink -e -- "$0")")
export PIXI_TEST_BINARY=${PIXI_EXE:?Pixi did not set PIXI_EXE}
export PIXI_NETWORK_TESTS=1

exec python -B -m unittest discover -s "$test_dir" "$@"
