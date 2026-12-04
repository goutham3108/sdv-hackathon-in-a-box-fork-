# Demo Architecture

[Back to the operator guide](README.md)

## Scope and processes

The demo runs on one Linux PC (or the ARM64 deployment) and keeps vehicle I/O local. Its runtime
processes are:

1. `sdv-runtime` runs the application container and connects to KUKSA VAL.
2. `databroker-mw-com` hosts the KUKSA Databroker and `mw_com_provider`.
3. In the legacy ARM64 profile, `body-control-module-example` offers/subscribes
   to the BCM mw::com service. The PC menu profile does not start this simulator.
4. `socketcan-bridge` transfers horn targets to CAN and horn feedback to
   LoLa shared memory in the PC profile.
5. `can_echo_test.py` provides Publish and Receive modes. A separate explicit
   echo mode preserves the legacy test behavior.

The provider is embedded in the Databroker composition; it is not a separate
network service. The Runtime and Databroker communicate over KUKSA VAL gRPC.
The provider and Body Control example communicate locally through mw::com/LoLa
shared memory. The bridge and test client use Linux `vcan0`, not a physical
vehicle bus.

```mermaid
flowchart LR
    App["SDV Runtime / vehicle app"] <-->|"KUKSA VAL gRPC"| Broker
    subgraph Composition["databroker-mw-com process"]
        Broker["Databroker"]
        Provider["mw_com_provider"]
        Broker --- Provider
    end
    Provider -->|"actuator command"| SHM["mw::com / LoLa shared memory"]
    SHM -->|"horn_state Tx: instance 4096"| Bridge["socketcan-bridge"]
    Bridge <-->|"vcan0: 0x321 / 0x322"| Test["Publish / Receive test app"]
    Bridge -->|"horn_state Rx: instance 4097"| SHM
    SHM -->|"current value"| Provider
    Provider --> Broker
```

There is no gateway daemon, SOME/IP daemon, UDP bridge, or remote device in
this profile. S-CORE `communication/` supplies mw::com and LoLa, and the
PC package includes the SocketCAN bridge; the Body Control interface is
shared with the provider without starting the sample application.

## Signal behavior

The provider maps KUKSA VSS paths to BCM service members using
`mw_com_provider/generated/mw_com_provider_config.json`. Actuator writes are
published as commands to the provider's target-only subscriber and sent over
the BCM Tx binding. Datapoint readings from the BCM Rx binding update the
Databroker's current value. An actuator target and its current value are
separate KUKSA state.

The PC package selects the original gateway profile's bidirectional horn mapping:

- Publish in the test app: entered value -> CAN `0x322` -> bridge ->
  `BodyControlModuleRx.horn_state` on SHM Rx instance 4097 ->
  provider -> KUKSA horn current value.
- Receive in the test app:
  `databroker-cli actuate Vehicle.Body.Horn.IsActive true` ->
  provider -> `BodyControlModuleTx.horn_state` on SHM Tx instance 4096 -> bridge ->
  CAN `0x321` -> displayed boolean horn target. `false` switches it off.

Both CAN frames carry one byte, strictly `0` or `1`.
The bridge offers feedback under `/body_control_module/network_rx` and consumes
targets under `/body_control_module/local_tx`. Logical instance specifiers
are process-local; matching service and numeric instance IDs join the peers.
Separate instances and CAN IDs avoid feedback loops. Receive mode does not
automatically publish a response, and no simulator overwrites manual values.
A CLI current-value `publish` does not transmit a target: use `actuate`.

Both directions use `Vehicle.Body.Horn.IsActive`. The original gateway profile
already supports this through separate Tx and Rx bindings; the BCM sample
profile previously used by the PC demo did not.
SHM targets retain the 32-byte, 16-byte-aligned `HighBeamCommand` envelope
(`size=1`, boolean at `data[0]`); feedback retains the one-byte `HighBeamState`.
The CAN bridge converts those existing layouts without changing provider code.

The legacy ARM64 profile retains the sample source on numeric instance 100
and starts the bridge with `--sample-source`; echo mode then returns its
samples on the original broker-facing instance 1. Its provider is unchanged.

The PC package has two independent folders: `kuksa-to-shm/` contains the
restored Databroker/provider integration, CLI, horn profile, and Runtime launcher; `can/`
contains the CAN bridge, test application, and CAN-side config.
The Runtime launcher reuses an existing local amd64 image. See the
[PC instructions](README.md#build-and-package-on-the-pc).

Create and enable `vcan0` before starting the launcher:

```sh
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link set up vcan0
```

After PC startup, run `python3 can/can_echo_test.py` from the extracted package.
Enter `b` in Publish, or Ctrl+C in Receive, to return to the menu.
Explicit `--mode echo` or `--response-speed 42.5` retains the old speed-echo
behavior for the legacy sample-source profile only, not the PC horn profile.

## Patch and build boundaries

KUKSA source revisions are pinned in
[databroker-baseline.env](sdv-hack-demo/patches/databroker-baseline.env).
The provider and composition changes are preserved as separate patches under
[sdv-hack-demo/patches](sdv-hack-demo/patches/). The ARM64 build script checks and
applies both before compiling; it does not commit the external KUKSA checkout.

The PC build creates `sdv-hack-demo/.build/kuksa-pc/` from the pinned broker
and proto commits and applies both existing integration patches there.
This restores `GatewayScoreRuntimeAdapter` and the generated gateway bindings.
The existing external checkout and original patch files are not edited.
The one-signal [horn profile](sdv-hack-demo/can-test/horn_provider_config.json)
uses the original gateway horn mapping unchanged. Its LoLa manifests derive
from the existing communication example, preserving Tx/Rx service and event IDs
and the original optional application-command discovery instance.
Both profiles build the bridge in a separate communication
workspace; the original S-CORE sources remain untouched.

The SDV Runtime source is likewise external and ignored under `patch/`. Its
tracked patches under [sdv-hack-demo/sdv-runtime](sdv-hack-demo/sdv-runtime/)
disable the Runtime image's bundled Databroker/provider and configure the
Runtime to use the external KUKSA broker.

The legacy ARM64 deployment archive contains only:

- `databroker-mw-com` and the KUKSA CLI;
- `body-control-module-example`, `socketcan-bridge`, and their Bazel runfiles;
- the CAN echo test app and BCM/provider/LoLa/service-instance configurations;
- `start-body-control.sh`; and
- the ARM64 SDV Runtime image archive.

The build/package flow is implemented by
[build-aarch64.sh](sdv-hack-demo/scripts/build-aarch64.sh),
[build-rpi-aarch64.sh](sdv-hack-demo/scripts/build-rpi-aarch64.sh),
[build-runtime-aarch64.sh](sdv-hack-demo/scripts/build-runtime-aarch64.sh),
and [package-aarch64.sh](sdv-hack-demo/scripts/package-aarch64.sh).
