#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
volvo_dbc_path="${VOLVO_DBC_PATH:-${repo_root}/sdv-hack-demo/can-test/volvo.dbc}"
dist_dir="${DIST_DIR:-${repo_root}/sdv-hack-demo/dist}"
can_profile="${CAN_DEMO_PROFILE:-horn}"
package_name="pc"
archive_name="vehicle-pc.tar.gz"
build_root="${SOCKETCAN_BUILD_ROOT:-${repo_root}/sdv-hack-demo/.build/communication}"
pc_root="${repo_root}/sdv-hack-demo/.build/pc-demo"
release_dir="${repo_root}/sdv-hack-demo/.build/pc-target/x86_64-unknown-linux-gnu/release"
example_dir="$(cd "${build_root}" && bazel info bazel-bin)/score/mw/com/example/vehicle-dynamics-example"
staging="$(mktemp -d)"
trap 'rm -rf -- "${staging}"' EXIT
case "${can_profile}" in
    horn) ;;
    volvo)
        [[ -f "${volvo_dbc_path}" ]] || {
            printf 'ERROR: Volvo DBC file not found: %s\n' "${volvo_dbc_path}" >&2
            exit 1
        }
        package_name="volvo-pc"
        archive_name="vehicle-volvo-pc.tar.gz"
        ;;
    *)
        printf 'ERROR: Unsupported CAN_DEMO_PROFILE: %s\n' "${can_profile}" >&2
        exit 1
        ;;
esac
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
if [[ "${can_profile}" == volvo ]]; then
    copy_binary "${example_dir}/volvo-socketcan-bridge" "${staging}/can"
    mv "${staging}/can/volvo-socketcan-bridge" "${staging}/can/socketcan-bridge"
    cp -aL "${example_dir}/volvo-socketcan-bridge.runfiles" \
        "${staging}/can/volvo-socketcan-bridge.runfiles"
    mv "${staging}/can/volvo-socketcan-bridge.runfiles" \
        "${staging}/can/socketcan-bridge.runfiles"
else
    copy_binary "${example_dir}/socketcan-bridge" "${staging}/can"
    cp -aL "${example_dir}/socketcan-bridge.runfiles" "${staging}/can/"
fi
cp "${pc_root}/mw_com_provider/generated/socketcan_provider_config.json" \
    "${staging}/kuksa-to-shm/etc/provider.json"
cp "${pc_root}/mw_com_provider/generated/socketcan_provider_lola_config.json" \
    "${staging}/kuksa-to-shm/etc/lola.json"
for config in socketcan_bridge_lola_config.json; do
    cp "${pc_root}/etc/${config}" "${staging}/can/etc/"
done
if [[ "${can_profile}" == volvo ]]; then
    cp "${repo_root}/sdv-hack-demo/can-test/volvo_can_test.py" \
        "${staging}/can/can_echo_test.py"
    cp "${volvo_dbc_path}" "${staging}/can/volvo.dbc"
else
    cp "${repo_root}/sdv-hack-demo/can-test/can_echo_test.py" "${staging}/can/"
    cp "${repo_root}/sdv-hack-demo/can-test/horn_demo.dbc" "${staging}/can/"
fi
cp -a "${repo_root}/sdv-hack-demo/.build/can-python-packages" \
    "${staging}/can/python-packages"
cp "${repo_root}/sdv-hack-demo/deploy/start-kuksa-pc.sh" "${staging}/kuksa-to-shm/start.sh"
cp "${repo_root}/sdv-hack-demo/deploy/start-runtime-pc.sh" "${staging}/kuksa-to-shm/start-runtime.sh"
cp "${repo_root}/sdv-hack-demo/deploy/start-can-pc.sh" "${staging}/can/start.sh"
chmod +x "${staging}/kuksa-to-shm/start.sh" "${staging}/kuksa-to-shm/start-runtime.sh" \
    "${staging}/can/start.sh" "${staging}/can/can_echo_test.py"

mkdir -p "${dist_dir}"
package_path="${dist_dir}/${package_name}"
if [[ -e "${package_path}" ]]; then
    if [[ -L "${package_path}" || ! -f "${package_path}/kuksa-to-shm/.sdv-package" ]] \
        || [[ "$(cat "${package_path}/kuksa-to-shm/.sdv-package")" != sdv-hack-demo-pc-v1 ]]; then
        printf 'ERROR: Refusing to replace an unrecognized package directory: %s\n' "${package_path}" >&2
        exit 1
    fi
    rsync -a --delete "${staging}/" "${package_path}/"
else
    mv "${staging}" "${package_path}"
fi
tar -czf "${dist_dir}/${archive_name}" -C "${package_path}" kuksa-to-shm can
printf 'Created %s/{kuksa-to-shm,can} and %s/%s\n' \
    "${package_path}" "${dist_dir}" "${archive_name}"
