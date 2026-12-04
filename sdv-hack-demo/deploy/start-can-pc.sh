#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ip link show dev vcan0 >/dev/null || {
    printf 'ERROR: Create vcan0 and bring it up before starting the CAN demo.\n' >&2
    exit 1
}
cd "${root}"
exec ./socketcan-bridge --lola-config "${root}/etc/socketcan_bridge_lola_config.json"
