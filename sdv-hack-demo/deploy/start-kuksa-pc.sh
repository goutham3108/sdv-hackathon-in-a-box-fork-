#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${root}"
exec ./databroker-mw-com \
    --address "${VDB_ADDRESS:-127.0.0.1:55555}" \
    --provider-config "${root}/etc/provider.json" \
    --score-config "${root}/etc/lola.json"
