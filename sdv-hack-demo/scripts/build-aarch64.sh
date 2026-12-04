#!/usr/bin/env bash
# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# SPDX-License-Identifier: Apache-2.0

set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash "${script_dir}/apply-patches.sh"

bash "${script_dir}/build-rpi-aarch64.sh"
bash "${script_dir}/build-runtime-aarch64.sh"
