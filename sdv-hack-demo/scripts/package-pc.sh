#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
dist_dir="${DIST_DIR:-${repo_root}/sdv-hack-demo/dist}"
build_root="${SOCKETCAN_BUILD_ROOT:-${repo_root}/sdv-hack-demo/.build/communication}"
pc_root="${repo_root}/sdv-hack-demo/.build/pc-demo"
release_dir="${repo_root}/sdv-hack-demo/.build/pc-target/x86_64-unknown-linux-gnu/release"
example_dir="$(cd "${build_root}" && bazel info bazel-bin)/score/mw/com/example/vehicle-dynamics-example"
staging="$(mktemp -d)"
trap 'rm -rf -- "${staging}"' EXIT
mkdir -p "${staging}/kuksa-to-shm/etc" "${staging}/can/etc"
printf 'sdv-hack-demo-pc-v1\n' > "${staging}/kuksa-to-shm/.sdv-package"

copy_binary() {
    local binary="$1" destination="$2"
    [[ -x "${binary}" ]] || {
        printf 'ERROR: Missing executable: %s. Run build-pc.sh first.\n' "${binary}" >&2
        exit 1
    }
    file -b "${binary}" | grep -q 'x86-64' || {
        printf 'ERROR: Not an x86-64 executable: %s\n' "${binary}" >&2
        exit 1
    }
    cp -L "${binary}" "${destination}/"
}

for binary in databroker-mw-com databroker-cli; do
    copy_binary "${release_dir}/${binary}" "${staging}/kuksa-to-shm"
done
for binary in socketcan-bridge; do
    copy_binary "${example_dir}/${binary}" "${staging}/can"
    cp -aL "${example_dir}/${binary}.runfiles" "${staging}/can/"
done
cp "${pc_root}/mw_com_provider/generated/socketcan_provider_config.json" \
    "${staging}/kuksa-to-shm/etc/provider.json"
cp "${pc_root}/mw_com_provider/generated/socketcan_provider_lola_config.json" \
    "${staging}/kuksa-to-shm/etc/lola.json"
for config in socketcan_bridge_lola_config.json; do
    cp "${pc_root}/etc/${config}" "${staging}/can/etc/"
done
cp "${repo_root}/sdv-hack-demo/can-test/can_echo_test.py" "${staging}/can/"
cp "${repo_root}/sdv-hack-demo/deploy/start-kuksa-pc.sh" "${staging}/kuksa-to-shm/start.sh"
cp "${repo_root}/sdv-hack-demo/deploy/start-runtime-pc.sh" "${staging}/kuksa-to-shm/start-runtime.sh"
cp "${repo_root}/sdv-hack-demo/deploy/start-can-pc.sh" "${staging}/can/start.sh"
chmod +x "${staging}/kuksa-to-shm/start.sh" "${staging}/kuksa-to-shm/start-runtime.sh" \
    "${staging}/can/start.sh" "${staging}/can/can_echo_test.py"

mkdir -p "${dist_dir}"
if [[ -e "${dist_dir}/pc" ]]; then
    if [[ -L "${dist_dir}/pc" || ! -f "${dist_dir}/pc/kuksa-to-shm/.sdv-package" ]] \
        || [[ "$(cat "${dist_dir}/pc/kuksa-to-shm/.sdv-package")" != sdv-hack-demo-pc-v1 ]]; then
        printf 'ERROR: Refusing to replace an unrecognized package directory: %s/pc\n' "${dist_dir}" >&2
        exit 1
    fi
    rsync -a --delete "${staging}/" "${dist_dir}/pc/"
else
    mv "${staging}" "${dist_dir}/pc"
fi
tar -czf "${dist_dir}/vehicle-pc.tar.gz" -C "${dist_dir}/pc" kuksa-to-shm can
printf 'Created %s/pc/{kuksa-to-shm,can} and %s/vehicle-pc.tar.gz\n' "${dist_dir}" "${dist_dir}"
