<!-- SPDX-License-Identifier: Apache-2.0 -->

# SDV Blueprint Proposal: Hackathon-in-a-Box

## Overview

Hackathon-in-a-Box is a reusable SDV demo environment for local meetups,
community hackathons, university workshops, and member demonstrations. It
provides a reproducible vehicle-data workflow that participants can build on
without requiring a fleet of devices or a remote vehicle setup.

The current reference implementation focuses on one Linux PC and one clear
integration boundary: KUKSA VAL gRPC on the application side and
mw::com/LoLa shared memory between the Databroker provider and a local vehicle
service.

## Goals

- Make a working SDV application environment easy to build and run.
- Demonstrate KUKSA vehicle data, actuator targets, and datapoint feedback.
- Show local service-oriented communication through mw::com/LoLa.
- Provide reproducible, pinned integrations for KUKSA and the SDV Runtime.
- Keep the example small enough for participants to understand and extend.

## Reference architecture

```mermaid
flowchart LR
    Runtime["SDV Runtime / vehicle app"] <-->|"KUKSA VAL gRPC"| Broker
    subgraph Composition["databroker-mw-com process"]
        Broker["KUKSA Databroker"]
        Provider["mw_com_provider"]
        Broker --- Provider
    end
    Provider <-->|"mw::com / LoLa shared memory"| SHM["local shared memory"]
    SHM <-->|"BodyControl Tx/Rx: horn"| Bridge["SocketCAN bridge"]
    Bridge <-->|"vcan0: CAN 0x321 / 0x322"| Test["Publish / Receive test app"]
```

`databroker-mw-com` hosts the Databroker and provider in one process. The
Runtime connects to the broker over KUKSA VAL gRPC. The provider sends
actuator commands and receives datapoint feedback through the local
BodyControlModuleService over mw::com/LoLa shared memory. For the
PC CAN test, a separate bridge forwards boolean horn actuator targets to CAN
ID `0x321`. The test application's Receive menu displays them without replying.
Its Publish menu sends entered boolean values on `0x322`; the bridge publishes
these as horn feedback for the provider and Databroker. Both paths reuse the
original bidirectional horn mapping and gateway-facing SHM interfaces.

The demo remains local: it does not build or package a network gateway,
SOME/IP/UDP protocol path, or remote-device application. SocketCAN is used
only with `vcan0`, not a physical vehicle bus.

## Example interaction

The demo uses VSS paths such as:

```text
Vehicle.Body.Horn.IsActive
Vehicle.Speed
```

An application writes an actuator target through KUKSA. The provider receives
that target and publishes the corresponding mw::com command to the Body
Control service. Datapoint readings from the service flow back through the
provider and become current values in the Databroker. The target requested by
an application remains distinct from the current value reported by the
service. For the PC CAN test, both horn directions use a one-byte boolean.

The PC test uses the same horn signal in both directions: targets on CAN
`0x321`, feedback on CAN `0x322`. The speed sensor is not turned into an actuator.

## Build and deployment

The repository pins the KUKSA source revisions and keeps the integration
patches under `sdv-hack-demo/patches/`. SDV Runtime patches are tracked under
`sdv-hack-demo/sdv-runtime/`. The source checkouts and build products are
created externally or ignored; only the patches and reproducible scripts are
maintained here.

The PC build restores the original integration in an isolated pinned checkout
using the existing patches, packages `kuksa-to-shm/` and `can/`, and reuses an existing local
Runtime image. Its bridge runs continuously without an automatic sample source.

The ARM64 build produces the Databroker/provider composition, the S-CORE Body
Control example, SocketCAN bridge, and patched SDV Runtime image. The package
contains those artifacts, the CAN echo test app, their local configs, and a
launcher for the broker/provider, Body Control example, and bridge. See the
[operator guide](README.md) for the current build and deployment commands.

## Eclipse technologies

- **Eclipse KUKSA** provides the Databroker, VSS model, and VAL APIs.
- **Eclipse S-CORE** provides mw::com/LoLa for local service communication.
- **Eclipse AutoWRX / SDV Runtime** provides the application runtime.

The blueprint is intentionally modular: future challenges can add services or
application behavior while preserving the current reproducible local
integration as a stable baseline.

## Community value

This reference environment gives participants a hands-on starting point for
vehicle-data access, actuator and datapoint semantics, local middleware, and
runtime integration. It is designed to be adapted for local events while
keeping the initial setup and architecture straightforward.
