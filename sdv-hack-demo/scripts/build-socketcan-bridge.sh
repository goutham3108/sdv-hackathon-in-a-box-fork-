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

fail() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

command -v bazel >/dev/null || fail "Bazel is required."
command -v rsync >/dev/null || fail "rsync is required to prepare the isolated S-CORE build workspace."
command -v realpath >/dev/null || fail "realpath is required to validate the isolated build workspace."
[[ -d "${communication_root}" ]] || fail "Communication checkout not found: ${communication_root}"

mkdir -p "${build_root}"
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
cp "${bridge_source}/socketcan.rs" "${build_root}/${example_relative}/"
cp "${bridge_source}/horn_shm.rs" "${build_root}/${example_relative}/"
cp "${bridge_source}/socketcan_bridge_main.rs" "${build_root}/${example_relative}/"
printf '\n' >> "${example_build}"
cat "${bridge_source}/BUILD.fragment" >> "${example_build}"

cd "${build_root}"
bazel build "$@" \
    "//${example_relative}:socketcan-bridge" \
    "//${example_relative}:body-control-module-example"
