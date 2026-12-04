#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
image="${SDV_RUNTIME_IMAGE:-sdv-runtime:external-broker-amd64}"
[[ "$(docker image inspect --format '{{.Architecture}}' "${image}")" == amd64 ]] || {
    printf 'ERROR: A local amd64 Runtime image is required: %s\n' "${image}" >&2
    exit 1
}
exec docker run --pull=never --rm --name sdv-runtime-pc --network host \
    -e DISABLE_DATABROKER=1 \
    -e KUKSA_DATABROKER_HOST=127.0.0.1 \
    -e KUKSA_DATABROKER_PORT=55555 \
    -e SDV_DATABROKER_API=kuksa-val-v2 \
    -e RUNTIME_NAME=PC-SocketCAN-Demo \
    "${image}"
