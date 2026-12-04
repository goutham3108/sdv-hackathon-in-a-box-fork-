#!/usr/bin/env bash
# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# SPDX-License-Identifier: Apache-2.0

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
dist_dir="${DIST_DIR:-${repo_root}/sdv-hack-demo/dist}"
runtime_image_archive="${repo_root}/patch/sdv-runtime/sdv-runtime-mw-com.tar"
kuksa_release_dir="${repo_root}/kuksa-databroker/target/aarch64-unknown-linux-gnu/release"
communication_root="${COMMUNICATION_ROOT:-${repo_root}/communication}"
communication_bazel_bin="$(cd "${communication_root}" && bazel info bazel-bin)"
socketcan_build_root="${SOCKETCAN_BUILD_ROOT:-${repo_root}/sdv-hack-demo/.build/communication}"
socketcan_bazel_bin="$(cd "${socketcan_build_root}" && bazel info bazel-bin)"
body_control_dir="${communication_bazel_bin}/score/mw/com/example/vehicle-dynamics-example"
body_control_binary="${body_control_dir}/body-control-module-example"
body_control_runfiles="${body_control_binary}.runfiles"
socketcan_bridge_dir="${socketcan_bazel_bin}/score/mw/com/example/vehicle-dynamics-example"
socketcan_bridge_binary="${socketcan_bridge_dir}/socketcan-bridge"
socketcan_bridge_runfiles="${socketcan_bridge_binary}.runfiles"
staging_dir="$(mktemp -d)"
trap 'rm -rf "${staging_dir}"' EXIT

if [[ ! -s "${runtime_image_archive}" ]]; then
    printf 'ERROR: Prepared runtime image archive not found or empty: %s\nBuild the ARM64 runtime image first.\n' \
        "${runtime_image_archive}" >&2
    exit 1
fi

for required in databroker-mw-com databroker-cli; do
    if [[ ! -x "${kuksa_release_dir}/${required}" ]]; then
        printf 'ERROR: Required ARM64 executable not found: %s\nRun sdv-hack-demo/scripts/build-aarch64.sh first.\n' \
            "${kuksa_release_dir}/${required}" >&2
        exit 1
    fi
done
if [[ ! -x "${body_control_binary}" || ! -d "${body_control_runfiles}" \
    || ! -x "${socketcan_bridge_binary}" || ! -d "${socketcan_bridge_runfiles}" ]]; then
    printf 'ERROR: BodyControl example, SocketCAN bridge, or runfiles are missing.\nRun sdv-hack-demo/scripts/build-aarch64.sh first.\n' \
        "${body_control_binary}" >&2
    exit 1
fi

body_control_description="$(file -b "${body_control_binary}")"
if [[ "${body_control_description}" != *"ARM aarch64"* ]]; then
    printf 'ERROR: BodyControl executable is not ARM64: %s\n' "${body_control_description}" >&2
    exit 1
fi
socketcan_bridge_description="$(file -b "${socketcan_bridge_binary}")"
if [[ "${socketcan_bridge_description}" != *"ARM aarch64"* ]]; then
    printf 'ERROR: SocketCAN bridge is not ARM64: %s\n' "${socketcan_bridge_description}" >&2
    exit 1
fi

vehicle_dir="${staging_dir}/vehicle"
mkdir -p "${vehicle_dir}/run"

cp -a "${kuksa_release_dir}/databroker-mw-com" "${vehicle_dir}/"
cp -a "${kuksa_release_dir}/databroker-cli" "${vehicle_dir}/"
cp -a "${body_control_binary}" "${vehicle_dir}/"
cp -aL "${body_control_runfiles}" "${vehicle_dir}/"
cp -a "${socketcan_bridge_binary}" "${vehicle_dir}/"
cp -aL "${socketcan_bridge_runfiles}" "${vehicle_dir}/"
cp -a "${repo_root}/sdv-hack-demo/deploy/start-body-control.sh" "${vehicle_dir}/run/"
cp -a "${repo_root}/sdv-hack-demo/can-test/can_echo_test.py" \
    "${vehicle_dir}/run/can-echo-test.py"

python3 "${repo_root}/sdv-hack-demo/tools/configure_socketcan_demo.py" \
    --body-manifest \
    "${communication_root}/score/mw/com/example/vehicle-dynamics-example/etc/body_control_module_lola_config.json" \
    --provider-config \
    "${repo_root}/kuksa-databroker/mw_com_provider/generated/mw_com_provider_config.json" \
    --provider-lola-config \
    "${repo_root}/kuksa-databroker/mw_com_provider/generated/bcm_config_lola_config.json" \
    --output-root "${vehicle_dir}"

cp -a "${runtime_image_archive}" "${vehicle_dir}/sdv-runtime-mw-com.tar"
chmod +x "${vehicle_dir}/run/start-body-control.sh"
chmod +x "${vehicle_dir}/run/can-echo-test.py"

mkdir -p "${dist_dir}"
tar -chzf "${dist_dir}/vehicle-aarch64.tar.gz" -C "${vehicle_dir}" .
printf 'Created: %s\n' "${dist_dir}/vehicle-aarch64.tar.gz"