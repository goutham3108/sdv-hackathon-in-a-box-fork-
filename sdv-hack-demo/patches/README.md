<!-- SPDX-License-Identifier: Apache-2.0 -->

# KUKSA Databroker mw::com integration

These tracked patches adapt the pinned KUKSA Databroker and mw-com-provider
sources for the local Body Control Module shared-memory demo. The provider
connects the broker to S-CORE mw::com/LoLa; no gateway or remote transport is
included.

## Pinned sources

Use the exact revisions in [databroker-baseline.env](databroker-baseline.env):

| Source | Pinned commit |
| --- | --- |
| [KUKSA Databroker](https://github.com/eclipse-kuksa/kuksa-databroker) | `4cb080eecee2ea5033d34b5f1f0f6ca2c8b76424` |
| [KUKSA incubation provider/composition](https://github.com/eclipse-kuksa/kuksa-incubation/tree/34d0f759645392cc14dc1f5426e9ad6089f27491/mw-com-provider) | `34d0f759645392cc14dc1f5426e9ad6089f27491` |
| [KUKSA proto submodule](https://github.com/eclipse-kuksa/kuksa-proto) | `28bf76ae57085dad425eedd95bc7bd442e1314a7` |

`mw-com-provider-demo.patch` reproduces the provider source and generated
configuration for BCM service mappings. `databroker-mw-com-demo.patch` adds the
composition's mw::com/LoLa adapter and the workspace integration needed to
build the composition with the pinned KUKSA sources. The provider and broker
remain separate tracked patches so each upstream boundary can be reconstructed
and tested independently.

The external checkout belongs at `kuksa-databroker/` and is ignored by Git.
`apply-patches.sh` checks the pinned revisions, obtains missing provider and
composition source, checks both patches before applying either, and skips
already-applied patches. It never resets an existing checkout.

From the repository root:

```sh
bash sdv-hack-demo/scripts/apply-patches.sh
```

Set `KUKSA_ROOT` to apply and verify the same patches in a separate checkout.
The PC build uses this with the pinned isolated checkout at
`sdv-hack-demo/.build/kuksa-pc/`; it does not modify the existing external checkout.

The build script runs this automatically before compiling the ARM64 Databroker
and Body Control example. Keep the provider, composition, generated config,
LoLa config, and application artifacts from the same build together.

## Verification

Focused local checks:

```sh
bash sdv-hack-demo/tests/databroker-mw-com/patch_application_test.sh
bash sdv-hack-demo/tests/databroker-mw-com/run.sh build
bash sdv-hack-demo/tests/databroker-mw-com/cargo_wrapper_test.sh
```

To reconstruct the patches from local clones of the pinned repositories:

```sh
bash sdv-hack-demo/tests/databroker-mw-com/upstream_reconstruction_test.sh \
  /path/to/kuksa-databroker-git \
  /path/to/kuksa-incubation-git \
  /path/to/kuksa-proto-git
```

The reconstruction test compares the generated source with the checksum
manifest and the broker core with pinned upstream. Update the manifest only
when intentionally changing the expected reconstructed integration.
