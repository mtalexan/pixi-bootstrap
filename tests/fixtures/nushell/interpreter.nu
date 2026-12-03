#!/usr/bin/env -S bash -c 'd=$(dirname "$(readlink -e -- "$0")"); exec "$d/../../../pixi-bs" "$d" nu "$0" "$@"'
print $"nu-path=($nu.current-exe)"
print "nushell interpreter works"
