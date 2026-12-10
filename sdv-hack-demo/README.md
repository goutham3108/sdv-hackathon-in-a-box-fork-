<!--
Copyright (c) 2026 Contributors to the Eclipse Foundation

SPDX-License-Identifier: Apache-2.0
-->

# SDV Hackathon Demo

This demo runs the SDV Runtime and KUKSA Databroker/provider on one Linux PC
or Raspberry Pi. The Runtime uses KUKSA VAL gRPC; the provider exchanges
Body Control service data through mw::com/LoLa shared memory. A separate
SocketCAN bridge transfers horn targets and feedback between shared memory
and `vcan0` on the PC.
The PC uses a manual Publish/Receive test app; the legacy ARM64 profile uses
the Body Control sample source and optional CAN echo mode.
The demo does not include a network gateway or remote-device path.

Use the [operator guide](../README.md) for prerequisites, build, packaging,
deployment, and startup instructions. See [ARCHITECTURE.md](../ARCHITECTURE.md)
for process and signal flow.

## PC build and split package

```sh
bash sdv-hack-demo/scripts/build-pc.sh
bash sdv-hack-demo/scripts/package-pc.sh
```

The build clones the pinned broker/proto revisions into `.build/kuksa-pc/`
(or `.build/kuksa-pc-volvo-v3/` for the Volvo profile) and applies the integration
patches there. This restores the original gateway adapter and its bidirectional
horn Tx/Rx bindings.
The existing external checkout and original patch files stay untouched.
The bridge builds in the separate
S-CORE workspace copy. The package creates
`dist/pc/kuksa-to-shm/` and `dist/pc/can/`, plus `dist/vehicle-pc.tar.gz`.
The first folder contains the restored broker/provider, CLI, original horn binding,
LoLa config, and launchers; the second contains the bridge, runfiles, config,
and menu test app. There is no automatic source in the PC launcher.
The Runtime launcher uses the existing local amd64 Docker
image without rebuilding or exporting it.

See the [PC operator instructions](../README.md#build-and-package-on-the-pc)
for startup commands and the optional relocated-package integration test.
The existing ARM64 scripts remain separate; do not use them for a PC build.

The Volvo cruise-control profile uses [volvo.dbc](can-test/volvo.dbc), which is
included in the repository. It uses `CC_SetSpeed_x2DF` on CAN `0x2DF`, maps it
bidirectionally through the existing `vehicle_speed` SHM event to
`Vehicle.ADAS.CruiseControl.SpeedSet`, and writes the package to
`dist/volvo-pc/` without replacing the horn package:

```sh
CAN_DEMO_PROFILE=volvo bash sdv-hack-demo/scripts/build-pc.sh
CAN_DEMO_PROFILE=volvo bash sdv-hack-demo/scripts/package-pc.sh
```

The Volvo test app accepts only whole-number values from 0 to 249 km/h; higher
raw values are documented as error/unavailable in the DBC. Run this profile on
`vcan0` only, not a physical vehicle bus. For PC end-to-end tests, start the
Body Control sample with the generated
`.build/pc-demo/etc/body_control_module_socketcan_lola_config.json` before
starting the broker/provider and CAN bridge; the PC package does not bundle
that SHM source application. See the [Volvo run instructions](../README.md#run-the-volvo-profile).

The default test-app menu provides:

- **Publish:** enter `true`/`false` (or `1`/`0`); CAN `0x322` -> bridge ->
  `/body_control_module/network_rx` -> KUKSA horn current value. Check with
  `databroker-cli get Vehicle.Body.Horn.IsActive`.
- **Receive:** `databroker-cli actuate Vehicle.Body.Horn.IsActive true` ->
  provider -> `/body_control_module/local_tx` -> bridge -> CAN `0x321` -> displayed
  boolean horn target. Use `false` to switch it off.
  Receive never automatically replies or changes the current value.

Enter `b` in Publish, or Ctrl+C in Receive, to return to the menu.
Both modes use the same bidirectional horn signal. Both CAN frames carry
one byte (`0` or `1`). The original SHM layouts remain different:
Tx uses the existing 32-byte `HighBeamCommand` envelope; Rx uses the one-byte
`HighBeamState`. The bridge performs this conversion without new provider code.
The [horn DBC](can-test/horn_demo.dbc) defines both CAN messages and the
`IsActive` signal. The build validates it with `cantools` and generates the
Rust bridge constants from it; the CAN test app also encodes and decodes using
that same DBC.

## KUKSA integration patches

The demo-specific provider and Databroker composition changes are maintained
as separate patches in [patches/](patches/). The
[ARM64 build](scripts/build-aarch64.sh) applies them before compiling. The
external KUKSA checkout is created at `kuksa-databroker/` and is ignored by
Git; the tracked patches and pinned baseline remain in this repository.

The provider uses KUKSA's actuator-target API for commands and current values
for datapoint feedback. The composition selects the local LoLa runtime adapter
for BCM shared-memory communication.

## Virtual CAN round trip

The ARM64 package includes `socketcan-bridge` and `run/can-echo-test.py`. The
bridge forwards the Body Control speed on standard CAN ID `0x321`; the test
application displays it and returns a response on ID `0x322`. Both frames
contain a four-byte little-endian float32 in km/h, limited to 0–300. The bridge
publishes the response as the existing `BodyControlModuleService.vehicle_speed`
event on the broker's original SHM instance. Only the CAN-side source manifest
uses a separate numeric SHM instance, so the provider's source code, generated
bindings, original configs, and `Vehicle.Speed` mapping remain unchanged.

Create and bring up `vcan0` before starting `run/start-body-control.sh`:

```sh
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link set up vcan0
```

In another terminal, run `./run/can-echo-test.py --mode echo`; pass
`--response-speed 42.5` to return a fixed speed instead of echoing. This is a
virtual-only test path and does not transmit on a physical CAN bus.

## SDV Runtime integration patches

The [Runtime build script](scripts/build-runtime-aarch64.sh) creates the
external ignored checkout under `patch/sdv-runtime/`, applies the tracked
patches, builds the ARM64 image, and exports it for packaging. Those changes
disable the Runtime image's bundled Databroker/provider and point the Runtime
to the external KUKSA broker.

## SocketCAN bridge source and build

The bridge source and its Bazel target fragment live in
[socketcan-bridge/](socketcan-bridge/), not in the S-CORE
`communication/` checkout. [build-socketcan-bridge.sh](scripts/build-socketcan-bridge.sh)
copies that checkout into the ignored `sdv-hack-demo/.build/communication/`
workspace, adds the bridge target only to that copy, and builds it there. The
original `communication/` tree remains unchanged.

## Source map

| Location | Purpose |
| --- | --- |
| [scripts/](scripts/) | ARM64 builds, packaging, and patch application |
| [socketcan-bridge/](socketcan-bridge/) | Bridge sources and separate Bazel target fragment |
| [deploy/start-body-control.sh](deploy/start-body-control.sh) | Starts the local Databroker/provider, BCM application, and SocketCAN bridge |
| [can-test/](can-test/) | Publish/Receive menu and optional legacy echo test |
| [tools/](tools/) | Generates bridge/provider LoLa configurations |
| [patches/](patches/) | KUKSA source patches, revision pins, and reconstruction guide |
| [sdv-runtime/](sdv-runtime/) | Runtime and Velocitas patches |
| [tests/](tests/) | Patch, composition, and build-helper tests |
