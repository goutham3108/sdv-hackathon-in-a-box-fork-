#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/../.." && pwd)"
communication_root="${COMMUNICATION_ROOT:-${repo_root}/communication}"
build_root="${SOCKETCAN_BUILD_ROOT:-${repo_root}/sdv-hack-demo/.build/communication}"
pc_root="${repo_root}/sdv-hack-demo/.build/pc-demo"
can_profile="${CAN_DEMO_PROFILE:-horn}"
default_kuksa_root="${repo_root}/sdv-hack-demo/.build/kuksa-pc"
if [[ "${can_profile}" == volvo ]]; then
    default_kuksa_root="${repo_root}/sdv-hack-demo/.build/kuksa-pc-volvo-v3"
fi
kuksa_root="${KUKSA_PC_ROOT:-${default_kuksa_root}}"
volvo_dbc_path="${VOLVO_DBC_PATH:-${repo_root}/sdv-hack-demo/can-test/volvo.dbc}"
provider_lola_config="${communication_root}/score/mw/com/example/vehicle-dynamics-example/etc/mw_com_config.json"
source "${repo_root}/sdv-hack-demo/patches/databroker-baseline.env"

case "${can_profile}" in
    horn)
        provider_config="${repo_root}/sdv-hack-demo/can-test/horn_provider_config.json"
        profile_args=(--horn-profile)
        ;;
    volvo)
        [[ -f "${volvo_dbc_path}" ]] || {
            printf 'ERROR: Volvo DBC file not found: %s\n' "${volvo_dbc_path}" >&2
            exit 1
        }
        provider_config="${repo_root}/sdv-hack-demo/can-test/volvo_provider_config.json"
        provider_lola_config="${communication_root}/score/mw/com/example/vehicle-dynamics-example/etc/body_control_module_lola_config.json"
        profile_args=(--volvo-profile)
        ;;
    *)
        printf 'ERROR: Unsupported CAN_DEMO_PROFILE: %s\n' "${can_profile}" >&2
        exit 1
        ;;
esac

[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || {
    printf 'ERROR: This build targets an x86-64 Linux PC.\n' >&2
    exit 1
}

if [[ ! -e "${kuksa_root}" ]]; then
    git clone --local --no-hardlinks "${repo_root}/kuksa-databroker" "${kuksa_root}"
    git -C "${kuksa_root}" checkout --detach "${KUKSA_DATABROKER_COMMIT}"
fi
[[ -e "${kuksa_root}/.git" ]] || {
    printf 'ERROR: Expected an isolated Git checkout at %s; existing directory was not changed.\n' "${kuksa_root}" >&2
    exit 1
}
if [[ ! -f "${kuksa_root}/proto/kuksa/val/v2/val.proto" ]]; then
    git clone --local --no-hardlinks "${repo_root}/kuksa-databroker/proto" "${kuksa_root}/proto"
    git -C "${kuksa_root}/proto" checkout --detach "${KUKSA_PROTO_COMMIT}"
fi
patch_workspace="$(mktemp -d "${repo_root}/sdv-hack-demo/.build/can-patches.XXXXXX")"
cleanup_patch_workspace() {
    rm -f -- "${patch_workspace}/kuksa-databroker" \
        "${patch_workspace}/sdv-hack-demo/scripts/apply-patches.sh" \
        "${patch_workspace}/sdv-hack-demo/patches/databroker-baseline.env" \
        "${patch_workspace}/sdv-hack-demo/patches/mw-com-provider-demo.patch" \
        "${patch_workspace}/sdv-hack-demo/patches/databroker-mw-com-demo.patch"
    rmdir -- "${patch_workspace}/sdv-hack-demo/scripts" \
        "${patch_workspace}/sdv-hack-demo/patches" \
        "${patch_workspace}/sdv-hack-demo" "${patch_workspace}"
}
trap cleanup_patch_workspace EXIT
mkdir -p "${patch_workspace}/sdv-hack-demo/scripts" "${patch_workspace}/sdv-hack-demo/patches"
ln -s "${kuksa_root}" "${patch_workspace}/kuksa-databroker"
cp "${script_dir}/apply-patches.sh" "${patch_workspace}/sdv-hack-demo/scripts/"
cp "${repo_root}/sdv-hack-demo/patches/databroker-baseline.env" \
    "${repo_root}/sdv-hack-demo/patches/mw-com-provider-demo.patch" \
    "${repo_root}/sdv-hack-demo/patches/databroker-mw-com-demo.patch" \
    "${patch_workspace}/sdv-hack-demo/patches/"
bash "${patch_workspace}/sdv-hack-demo/scripts/apply-patches.sh"
cleanup_patch_workspace
trap - EXIT

bash "${script_dir}/build-socketcan-bridge.sh"
export SCORE_COM_BAZEL_BIN="$(cd "${build_root}" && bazel info bazel-bin)"
example_dir="${SCORE_COM_BAZEL_BIN}/score/mw/com/example/vehicle-dynamics-example"
export SCORE_COM_LINK_PARAMS="${example_dir}/body-control-module-example-0.params"
export SCORE_COM_VEHICLE_GEN_LIB_DIR="${example_dir}/com-api-gen"
export CARGO_TARGET_DIR="${repo_root}/sdv-hack-demo/.build/pc-target"

(
    cd "${kuksa_root}"
    cargo +stable build --locked --release --target x86_64-unknown-linux-gnu \
        -p databroker-mw-com -p databroker-cli
)

python3 "${repo_root}/sdv-hack-demo/tools/configure_socketcan_demo.py" \
    --body-manifest "${communication_root}/score/mw/com/example/vehicle-dynamics-example/etc/mw_com_config.json" \
    --provider-config "${provider_config}" \
    --provider-lola-config "${provider_lola_config}" \
    "${profile_args[@]}" \
    --output-root "${pc_root}"

bridge_binary="${example_dir}/socketcan-bridge"
if [[ "${can_profile}" == volvo ]]; then
    bridge_binary="${example_dir}/volvo-socketcan-bridge"
fi
for binary in "${example_dir}/body-control-module-example" "${bridge_binary}" \
    "${CARGO_TARGET_DIR}/x86_64-unknown-linux-gnu/release/databroker-mw-com" \
    "${CARGO_TARGET_DIR}/x86_64-unknown-linux-gnu/release/databroker-cli"; do
    file "${binary}"
    file -b "${binary}" | grep -q 'x86-64' || {
        printf 'ERROR: Not an x86-64 executable: %s\n' "${binary}" >&2
        exit 1
    }
    ldd "${binary}" > "${pc_root}/dependencies.txt"
    if grep -q 'not found' "${pc_root}/dependencies.txt"; then
        cat "${pc_root}/dependencies.txt" >&2
        exit 1
    fi
done
printf 'PC binaries and CAN configurations built. Run: bash %s/package-pc.sh\n' "${script_dir}"
