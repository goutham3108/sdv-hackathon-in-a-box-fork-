# SDV Hackathon in a Box

This repository contains a single-device SDV demo with a local virtual CAN
round trip beyond mw::com/LoLa shared memory. It connects the SDV Runtime to a local
KUKSA Databroker and a Body Control service interface. The network gateway and
remote-device flow are not part of this demo.

## Current architecture

```mermaid
flowchart LR
    Runtime["SDV Runtime / vehicle app"] <-->|"KUKSA VAL gRPC"| Broker
    subgraph Composition["databroker-mw-com process"]
        Broker["KUKSA Databroker"]
        Provider["mw_com_provider"]
        Broker --- Provider
    end
    Provider <-->|"mw::com / LoLa"| SHM["local shared memory"]
    SHM <-->|"BodyControl Tx/Rx: horn"| Bridge["SocketCAN bridge"]
    Bridge <-->|"vcan0: CAN 0x321 / 0x322"| Test["Publish / Receive test app"]
```

`databroker-mw-com` hosts both the Databroker and its mw::com provider. The
provider exchanges commands and datapoints through LoLa shared memory. On the
PC, a separate SocketCAN bridge forwards `Vehicle.Body.Horn.IsActive` targets to
`vcan0` and publishes manually entered horn feedback back through shared memory. The
Runtime is a separate container and connects to the broker over KUKSA VAL
gRPC. The demo uses a virtual CAN interface only; it does not connect to a
physical vehicle or remote device.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the signal and process details.

## Build and package on the PC

Use an x86-64 Linux PC with Bazel, Rust stable (1.96+), Python 3.10+,
rsync, file, and the native libraries required by KUKSA (including libacl).
The existing external KUKSA Git checkout and initialized proto submodule
provide local clone sources. Missing incubation sources are downloaded at
the pinned revision. The PC build creates a clean checkout using the pinned
revisions and applies the two integration patches there. The default horn
profile uses `sdv-hack-demo/.build/kuksa-pc/`; the Volvo profile uses the
separate `sdv-hack-demo/.build/kuksa-pc-volvo-v3/` checkout so profile-specific
patch changes do not disturb the existing build. This restores the original
gateway-facing Tx/Rx bindings, including bidirectional horn support. The
existing external source checkout and original S-CORE sources remain untouched.

```sh
bash sdv-hack-demo/scripts/build-pc.sh
bash sdv-hack-demo/scripts/package-pc.sh
```

The package is created at `sdv-hack-demo/dist/pc/` with exactly two folders:

```text
kuksa-to-shm/
  databroker-mw-com
  databroker-cli
  etc/                 # Original bidirectional horn binding and matching LoLa manifest
  start.sh
  start-runtime.sh      # Uses the existing local amd64 Docker image
can/
  socketcan-bridge
  *.runfiles/
  etc/                 # CAN-side actuator input and datapoint output routing
  can_echo_test.py
  start.sh
```

The same folders are archived in `sdv-hack-demo/dist/vehicle-pc.tar.gz`.
Repackaging refreshes this generated directory; unrecognized existing output
directories are rejected. No Runtime image is rebuilt or exported.

### Run the PC package

Create `vcan0` once, then bring it up (requires kernel vcan support):

```sh
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan  # Skip if it already exists
sudo ip link set dev vcan0 up
```

From `sdv-hack-demo/dist/pc/`, use separate terminals:

```sh
# Terminal 1: broker/provider, listening on 127.0.0.1:55555
bash kuksa-to-shm/start.sh

# Terminal 2: long-running CAN bridge; no automatic speed source
bash can/start.sh

# Terminal 3: interactive test application
python3 can/can_echo_test.py

# Terminal 4: after choosing Publish and entering true in the application
./kuksa-to-shm/databroker-cli get Vehicle.Body.Horn.IsActive

# Choose b, then 2 (Receive) in the application; then in Terminal 4:
./kuksa-to-shm/databroker-cli actuate Vehicle.Body.Horn.IsActive true
./kuksa-to-shm/databroker-cli actuate Vehicle.Body.Horn.IsActive false

# Optional additional terminal: SDV Runtime
bash kuksa-to-shm/start-runtime.sh
```

The menu offers `1. Publish`, `2. Receive`, and `0. Exit`, all for
`Vehicle.Body.Horn.IsActive`. Publish accepts `true`/`false` or `1`/`0` and
sends feedback immediately. Enter `b` to return to
the menu. Receive displays boolean horn targets without replying; Ctrl+C
returns to the menu.

The CLI `get` above reports `Vehicle.Body.Horn.IsActive: true`. After `actuate`, the app
reports `Received Vehicle.Body.Horn.IsActive target=true` (then `false`),
while the broker's horn current value remains true until the test app publishes
new feedback. Target and current value are separate.
Use **`actuate`**, not `publish`, for the broker-to-CAN
direction: the provider transmits actuator targets, not current-value writes.
The bridge runs until stopped with Ctrl+C; no simulator overwrites manual
values. Do not leave an old echo app running on `vcan0`.

The Runtime launcher uses `sdv-runtime:external-broker-amd64`, or the local
image selected by `SDV_RUNTIME_IMAGE`. Stop any previous Runtime using the
same host ports before starting it.

The bridge consumes original `BodyControlModuleTx.horn_state` commands on
`/body_control_module/local_tx` (instance 4096) and publishes
`BodyControlModuleRx.horn_state` feedback on `/body_control_module/network_rx`
(instance 4097). It replaces the gateway/SOME-IP peers at the existing SHM
boundary; neither daemon runs. The PC profile selects only the original
bidirectional horn mapping from the gateway configuration.
Both CAN directions carry one byte (`0` or `1`): targets use `0x321`, feedback
uses `0x322`. No Body Control simulator overwrites manual feedback.

For automation, the app also accepts `--mode publish --value false` and
`--mode receive`. The previous automatic speed-echo behavior is available
with `--mode echo` or `--response-speed 42.5`, for the legacy sample-source
profile only; it is not compatible with PC horn frames.

To test the relocated archive end-to-end after building and packaging, stop
other CAN demos first (the test shares `vcan0` but isolates its SHM instances):

```sh
SDV_TEST_PC_PACKAGE=1 python3 -m unittest discover \
  -s sdv-hack-demo/tests/socketcan -p test_pc_package.py
```

### Run the Volvo profile

The Volvo package uses the local Body Control example as its shared-memory
source. After building and packaging the Volvo profile, start these processes
from the repository root in separate terminals:

```sh
# Terminal 1: offer the Body Control SHM datapoint and actuator services
./sdv-hack-demo/.build/communication/bazel-bin/score/mw/com/example/vehicle-dynamics-example/body-control-module-example \
  --run-mode both \
  --service-instance-manifest "$PWD/sdv-hack-demo/.build/pc-demo/etc/body_control_module_socketcan_lola_config.json"

# Terminal 2: start the KUKSA Databroker and provider
cd sdv-hack-demo/dist/volvo-pc
bash kuksa-to-shm/start.sh

# Terminal 3: start the SocketCAN bridge
cd sdv-hack-demo/dist/volvo-pc
bash can/start.sh

# Terminal 4: receive CAN actuation frames
cd sdv-hack-demo/dist/volvo-pc
python3 can/can_echo_test.py --mode receive
```

In another terminal, publish feedback to KUKSA and check it:

```sh
cd sdv-hack-demo/dist/volvo-pc
python3 can/can_echo_test.py --mode publish --value 80
./kuksa-to-shm/databroker-cli get Vehicle.ADAS.CruiseControl.SpeedSet
```

To send a KUKSA actuator target and verify the corresponding CAN frame in
Terminal 4:

```sh
./kuksa-to-shm/databroker-cli actuate Vehicle.ADAS.CruiseControl.SpeedSet 90
```

## Repository layout

- [sdv-hack-demo/patches](sdv-hack-demo/patches/) contains the reproducible
  KUKSA Databroker/provider integration patches and pinned source revisions.
- [sdv-hack-demo/sdv-runtime](sdv-hack-demo/sdv-runtime/) contains the
  reproducible SDV Runtime and Velocitas integration patches.
- The external `kuksa-databroker/` and `patch/sdv-runtime/` source checkouts are
  generated locally and ignored by Git; the integration patches remain tracked.
- [communication](communication/) and [baselibs](baselibs/) provide the S-CORE
  mw::com/LoLa implementation and dependencies.
- The SocketCAN bridge source is maintained separately in
  [sdv-hack-demo/socketcan-bridge](sdv-hack-demo/socketcan-bridge/). Its build
  script uses an ignored workspace copy under `sdv-hack-demo/.build/` and does
  not modify `communication/`.

## Build for Raspberry Pi ARM64

Build on an x86-64 Linux host with Rust 1.96+, Bazel, Docker Buildx, and an
AArch64 GNU cross-toolchain. The build also needs the S-CORE `communication`
checkout and the `baselibs/` sources. Configure the cross-toolchain with
`AARCH64_TOOLCHAIN_ROOT`, or set `AARCH64_CC`, `AARCH64_CXX`, and `AARCH64_AR`
to the compiler and archiver executables. If `communication/` is outside this
repository, set `COMMUNICATION_ROOT`.

From the repository root:

```sh
bash sdv-hack-demo/scripts/build-aarch64.sh
bash sdv-hack-demo/scripts/package-aarch64.sh
```

The build applies the pinned KUKSA patches, builds the ARM64 Databroker/provider,
Body Control example, and SocketCAN bridge, then builds and exports the patched
ARM64 Runtime image. Patch application is idempotent and stops on conflicting
source state.
The package is written to
`sdv-hack-demo/dist/vehicle-aarch64.tar.gz`.

## Deploy and run

On the Raspberry Pi, create the isolated virtual CAN interface once per boot:

```sh
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link set up vcan0
```

Copy the package to the Raspberry Pi, extract it, and start the local
Databroker/provider, Body Control example, and SocketCAN bridge:

```sh
mkdir -p ~/sdv-demo
tar -xzf vehicle-aarch64.tar.gz -C ~/sdv-demo
cd ~/sdv-demo
./run/start-body-control.sh
```

The launcher runs in the foreground and stops the local processes when
interrupted. In a second terminal, start the test application; it displays
outbound `Vehicle.Speed` frames on CAN ID `0x321` and echoes them back on
`0x322`:

```sh
cd ~/sdv-demo
./run/can-echo-test.py --mode echo
```

The payload is a four-byte little-endian float32 in km/h, constrained to
0–300. To test a different returned speed, use
`./run/can-echo-test.py --response-speed 42.5`. In another terminal, the KUKSA
CLI can inspect the returned datapoint or request an actuation:

```sh
cd ~/sdv-demo
./databroker-cli
```

At the CLI prompt, for example:

```text
get Vehicle.Speed
actuate Vehicle.Body.Horn.IsActive true
```

The test app uses only `vcan0`; the CAN frames are not sent to a physical bus.

To run the Runtime image from the same package, load it and use host networking
so its default broker address (`127.0.0.1:55555`) reaches the local Databroker:

```sh
sudo docker load -i ~/sdv-demo/sdv-runtime-mw-com.tar
sudo docker run -d --name sdv-runtime --network host \
  -e KUKSA_DATABROKER_HOST=127.0.0.1 \
  -e KUKSA_DATABROKER_PORT=55555 \
  -e SDV_DATABROKER_API=kuksa-val-v2 \
  -e RUNTIME_NAME=sdv-hackathon \
  sdv-runtime:mw-com
```

## Focused checks

Run the patch reconstruction and composition checks from the repository root:

```sh
bash sdv-hack-demo/tests/databroker-mw-com/patch_application_test.sh
bash sdv-hack-demo/tests/databroker-mw-com/run.sh build
bash sdv-hack-demo/tests/databroker-mw-com/cargo_wrapper_test.sh
python3 -m unittest discover -s sdv-hack-demo/tests/socketcan
```

The full upstream reconstruction test additionally requires local clones of the
pinned KUKSA Databroker, incubation, and proto repositories; see
[patch instructions](sdv-hack-demo/patches/README.md).
