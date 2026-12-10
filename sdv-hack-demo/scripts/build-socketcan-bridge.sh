#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0

set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/../.." && pwd)"
communication_root="${COMMUNICATION_ROOT:-${repo_root}/communication}"
build_root="${SOCKETCAN_BUILD_ROOT:-${repo_root}/sdv-hack-demo/.build/communication}"
example_relative="score/mw/com/example/vehicle-dynamics-example"
example_build="${build_root}/${example_relative}/BUILD"
bridge_source="${repo_root}/sdv-hack-demo/socketcan-bridge"
can_source="${repo_root}/sdv-hack-demo/can-test"
volvo_dbc_path="${VOLVO_DBC_PATH:-${can_source}/volvo.dbc}"
python_dependencies="${repo_root}/sdv-hack-demo/.build/can-python-packages"
can_profile="${CAN_DEMO_PROFILE:-horn}"

fail() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

command -v bazel >/dev/null || fail "Bazel is required."
command -v rsync >/dev/null || fail "rsync is required to prepare the isolated S-CORE build workspace."
command -v realpath >/dev/null || fail "realpath is required to validate the isolated build workspace."
command -v python3 >/dev/null || fail "Python 3 is required to parse CAN DBC files."
[[ -d "${communication_root}" ]] || fail "Communication checkout not found: ${communication_root}"
case "${can_profile}" in
    horn) ;;
    volvo)
        [[ -f "${volvo_dbc_path}" ]] \
            || fail "Volvo DBC file not found: ${volvo_dbc_path}"
        ;;
    *) fail "Unsupported CAN_DEMO_PROFILE: ${can_profile}" ;;
esac

mkdir -p "${build_root}"
mkdir -p "${python_dependencies}"
python3 -m pip install --disable-pip-version-check --no-input --quiet \
    --upgrade --target "${python_dependencies}" \
    --requirement "${can_source}/requirements.txt"
can_dbc_generated="${repo_root}/sdv-hack-demo/.build/can_dbc_generated.rs"
PYTHONPATH="${python_dependencies}${PYTHONPATH:+:${PYTHONPATH}}" \
    python3 "${can_source}/generate_can_dbc.py" \
        --dbc "${can_source}/horn_demo.dbc" \
        --rust-output "${can_dbc_generated}"
if [[ "${can_profile}" == volvo ]]; then
    volvo_dbc_generated="${repo_root}/sdv-hack-demo/.build/volvo_dbc_generated.rs"
    PYTHONPATH="${python_dependencies}${PYTHONPATH:+:${PYTHONPATH}}" \
        python3 "${can_source}/generate_volvo_dbc.py" \
            --dbc "${volvo_dbc_path}" \
            --rust-output "${volvo_dbc_generated}"
fi
communication_realpath="$(realpath "${communication_root}")"
build_realpath="$(realpath "${build_root}")"
case "${build_realpath}/" in
    "${communication_realpath}/"*) fail "SocketCAN build workspace must be outside the communication checkout." ;;
esac
case "${communication_realpath}/" in
    "${build_realpath}/"*) fail "SocketCAN build workspace must not contain the communication checkout." ;;
esac
rsync -a --delete --exclude='bazel-*' "${communication_root}/" "${build_root}/"
baselibs_link="${build_root}/../baselibs"
if [[ -e "${baselibs_link}" && ! -L "${baselibs_link}" ]]; then
    fail "Expected a symlink or absent path for the build workspace baselibs link: ${baselibs_link}"
fi
ln -sfnT "${repo_root}/baselibs" "${baselibs_link}"

cp "${bridge_source}/can_protocol.rs" "${build_root}/${example_relative}/"
cp "${can_dbc_generated}" "${build_root}/${example_relative}/"
cp "${bridge_source}/socketcan.rs" "${build_root}/${example_relative}/"
cp "${bridge_source}/horn_shm.rs" "${build_root}/${example_relative}/"
cp "${bridge_source}/socketcan_bridge_main.rs" "${build_root}/${example_relative}/"
if [[ "${can_profile}" == volvo ]]; then
    cp "${bridge_source}/volvo_can_protocol.rs" "${build_root}/${example_relative}/"
    cp "${bridge_source}/volvo_socketcan_bridge_main.rs" "${build_root}/${example_relative}/"
    cp "${volvo_dbc_generated}" "${build_root}/${example_relative}/"
fi
printf '\n' >> "${example_build}"
cat "${bridge_source}/BUILD.fragment" >> "${example_build}"
if [[ "${can_profile}" == volvo ]]; then
    cat "${bridge_source}/BUILD_VOLVO.fragment" >> "${example_build}"
fi

cd "${build_root}"
targets=(
    "//${example_relative}:socketcan-bridge" \
    "//${example_relative}:body-control-module-example"
)
if [[ "${can_profile}" == volvo ]]; then
    targets+=("//${example_relative}:volvo-socketcan-bridge")
fi
bazel build "$@" "${targets[@]}"
