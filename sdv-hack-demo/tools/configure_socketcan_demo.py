#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0

import argparse
import copy
import json
from pathlib import Path
from typing import Any

BODY_CONTROL_INSTANCE = "/standard_vehicle_datapoints"
CAN_RETURN_INSTANCE = "/can_vehicle_datapoints"
SOURCE_INSTANCE_ID = 100
BRIDGE_APPLICATION_ID = 4003


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _datapoint_instance(manifest: dict[str, Any]) -> dict[str, Any]:
    matches = [
        item for item in manifest["serviceInstances"]
        if item["instanceSpecifier"] == BODY_CONTROL_INSTANCE
    ]
    if len(matches) != 1 or len(matches[0]["instances"]) != 1:
        raise ValueError("expected exactly one BodyControl SHM datapoint instance")
    return matches[0]


def prepare_configs(
    body_manifest: dict[str, Any],
    provider_config: dict[str, Any],
    provider_lola_config: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    provider_config = copy.deepcopy(provider_config)
    speed_mappings = [
        item for item in provider_config["mappings"]
        if item["vss_path"] == "Vehicle.Speed"
    ]
    if len(speed_mappings) != 1:
        raise ValueError("provider config must contain exactly one Vehicle.Speed mapping")
    speed = speed_mappings[0]
    if (
        speed["service"], speed["instance"], speed["member"],
        speed["datatype"], speed["direction"],
    ) != (
        "BodyControlModuleService", "standard_vehicle_datapoints",
        "vehicle_speed", "float", "datapoint",
    ):
        raise ValueError("Vehicle.Speed must use the existing BodyControl float datapoint binding")
    horn_mappings = [
        item for item in provider_config["mappings"]
        if item["vss_path"] == "Vehicle.Body.Horn.IsActive"
    ]
    if len(horn_mappings) != 1 or (
        horn_mappings[0]["service"], horn_mappings[0]["instance"],
        horn_mappings[0]["member"], horn_mappings[0]["datatype"],
        horn_mappings[0]["direction"],
    ) != (
        "BodyControlModuleService", "standard_vehicle_actuators",
        "horn_is_active", "bool", "actuator",
    ):
        raise ValueError("expected the existing BodyControl boolean horn actuator binding")

    source = copy.deepcopy(body_manifest)
    source_instance = _datapoint_instance(source)
    for instance in source["serviceInstances"]:
        for binding in instance["instances"]:
            if binding["instanceId"] == SOURCE_INSTANCE_ID:
                raise ValueError("source instance ID 100 is already in use")
    source_binding = source_instance["instances"][0]
    source_binding["instanceId"] = SOURCE_INSTANCE_ID
    consumers = source_binding["allowedConsumer"]["QM"]
    if BRIDGE_APPLICATION_ID not in consumers:
        consumers.append(BRIDGE_APPLICATION_ID)

    bridge = copy.deepcopy(source)
    bridge["global"]["applicationID"] = BRIDGE_APPLICATION_ID
    returned = copy.deepcopy(_datapoint_instance(provider_lola_config))
    returned["instanceSpecifier"] = CAN_RETURN_INSTANCE
    return_binding = returned["instances"][0]
    if return_binding["instanceId"] == SOURCE_INSTANCE_ID:
        raise ValueError("source and CAN return must use different SHM instance IDs")
    providers = return_binding["allowedProvider"]["QM"]
    if BRIDGE_APPLICATION_ID not in providers:
        providers.append(BRIDGE_APPLICATION_ID)
    bridge["serviceInstances"].append(returned)
    actuators = next(
        item for item in bridge["serviceInstances"]
        if item["instanceSpecifier"] == "/standard_vehicle_actuators"
    )
    consumers = actuators["instances"][0]["allowedConsumer"]["QM"]
    if BRIDGE_APPLICATION_ID not in consumers:
        consumers.append(BRIDGE_APPLICATION_ID)

    return {
        "body_control_module_socketcan_lola_config.json": source,
        "socketcan_bridge_lola_config.json": bridge,
        "socketcan_provider_lola_config.json": copy.deepcopy(provider_lola_config),
        "socketcan_provider_config.json": copy.deepcopy(provider_config),
    }


def prepare_horn_configs(
    provider_config: dict[str, Any],
    lola_config: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    mappings = provider_config["mappings"]
    if len(mappings) != 1:
        raise ValueError("horn profile must contain exactly one mapping")
    horn = mappings[0]
    if (
        horn["vss_path"], horn["datatype"], horn["direction"],
        horn["service"], horn["instance"], horn["member"],
        horn.get("actuation_binding"),
    ) != (
        "Vehicle.Body.Horn.IsActive", "bool", "bidirectional",
        "/body_control_module_rx", "network_rx", "horn_state",
        {"service": "/body_control_module_tx", "instance": "local_tx", "member": "horn_state"},
    ):
        raise ValueError("expected the original bidirectional gateway horn binding")
    provider = copy.deepcopy(lola_config)
    for specifier in (
        "/body_control_module/local_tx", "/body_control_module/network_rx",
        "/vehicle_high_beam/local_tx", "/vehicle_high_beam/network_rx",
        "/Vehicle/Service2/Instance",
    ):
        matches = [
            item for item in provider["serviceInstances"]
            if item["instanceSpecifier"] == specifier
        ]
        if len(matches) != 1:
            raise ValueError(f"expected exactly one SHM instance {specifier}")

    # The original adapter also discovers this optional application command ingress.
    ingress = "/score_app_command/menu_tx"
    if not any(item["instanceSpecifier"] == ingress for item in provider["serviceInstances"]):
        if any(
            binding["serviceId"] == 32766
            for service in provider["serviceTypes"] for binding in service["bindings"]
        ):
            raise ValueError("optional command-ingress service ID 32766 is already in use")
        if any(
            binding["instanceId"] == 32766
            for service in provider["serviceInstances"] for binding in service["instances"]
        ):
            raise ValueError("optional command-ingress instance ID 32766 is already in use")
        version = {"major": 1, "minor": 0}
        provider["serviceTypes"].append({
            "serviceTypeName": "/score_app_command_ingress", "version": version,
            "bindings": [{"binding": "SHM", "serviceId": 32766,
                          "events": [{"eventName": "high_beam_command", "eventId": 1}]}],
        })
        provider["serviceInstances"].append({
            "instanceSpecifier": ingress,
            "serviceTypeName": "/score_app_command_ingress", "version": version,
            "instances": [{"instanceId": 32766, "asil-level": "QM", "binding": "SHM",
                           "events": [{"eventName": "high_beam_command",
                                       "numberOfSampleSlots": 10, "maxSubscribers": 3}]}],
        })
    provider["global"]["applicationID"] = 4002
    bridge = copy.deepcopy(provider)
    bridge["global"]["applicationID"] = BRIDGE_APPLICATION_ID
    return {
        "socketcan_provider_config.json": copy.deepcopy(provider_config),
        "socketcan_provider_lola_config.json": provider,
        "socketcan_bridge_lola_config.json": bridge,
    }


def _configured_instance(manifest: dict[str, Any], specifier: str) -> dict[str, Any]:
    matches = [
        item for item in manifest["serviceInstances"]
        if item["instanceSpecifier"] == specifier
    ]
    if len(matches) != 1 or len(matches[0]["instances"]) != 1:
        raise ValueError(f"expected exactly one SHM instance {specifier}")
    return matches[0]["instances"][0]


def prepare_volvo_configs(
    provider_config: dict[str, Any],
    lola_config: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    provider_config = copy.deepcopy(provider_config)
    if len(provider_config["mappings"]) != 1:
        raise ValueError("Volvo profile must contain exactly one SpeedSet mapping")
    mapping = provider_config["mappings"][0]
    if (
        mapping["vss_path"], mapping["datatype"], mapping["direction"],
        mapping["service"], mapping["instance"], mapping["member"],
        mapping.get("actuation_binding"), mapping.get("unit"),
        mapping.get("scale"), mapping.get("offset"), mapping.get("min"),
        mapping.get("max"),
    ) != (
        "Vehicle.ADAS.CruiseControl.SpeedSet", "int32", "bidirectional",
        "BodyControlModuleService", "standard_vehicle_datapoints", "vehicle_speed",
        {
            "service": "BodyControlModuleService",
            "instance": "standard_vehicle_actuators",
            "member": "vehicle_speed",
        },
        "km/h", 1.0, 0.0, 0.0, 249.0,
    ):
        raise ValueError("expected the bidirectional Volvo SpeedSet mapping and SHM bindings")

    provider = copy.deepcopy(lola_config)
    provider["global"]["applicationID"] = 4002
    bridge = copy.deepcopy(lola_config)
    bridge["global"]["applicationID"] = BRIDGE_APPLICATION_ID
    for manifest in (provider, bridge):
        datapoints = _configured_instance(manifest, BODY_CONTROL_INSTANCE)
        actuators = _configured_instance(manifest, "/standard_vehicle_actuators")
        if not any(event["eventName"] == "vehicle_speed" for event in datapoints["events"]):
            raise ValueError("datapoint SHM instance is missing vehicle_speed")
        if not any(event["eventName"] == "vehicle_speed" for event in actuators["events"]):
            raise ValueError("actuator SHM instance is missing vehicle_speed")
        for app_id in (4002, BRIDGE_APPLICATION_ID):
            if app_id not in datapoints["allowedConsumer"]["QM"]:
                datapoints["allowedConsumer"]["QM"].append(app_id)
        if BRIDGE_APPLICATION_ID not in datapoints["allowedProvider"]["QM"]:
            datapoints["allowedProvider"]["QM"].append(BRIDGE_APPLICATION_ID)
        for app_id in (4002, BRIDGE_APPLICATION_ID):
            if app_id not in actuators["allowedConsumer"]["QM"]:
                actuators["allowedConsumer"]["QM"].append(app_id)
        if 4002 not in actuators["allowedProvider"]["QM"]:
            actuators["allowedProvider"]["QM"].append(4002)

    return {
        "socketcan_provider_config.json": provider_config,
        "socketcan_provider_lola_config.json": provider,
        "socketcan_bridge_lola_config.json": bridge,
    }


def write_configs(
    body_manifest_path: Path,
    provider_config_path: Path,
    provider_lola_config_path: Path,
    output_root: Path,
    *,
    horn_profile: bool = False,
    volvo_profile: bool = False,
) -> None:
    if horn_profile and volvo_profile:
        raise ValueError("choose either horn or Volvo profile")
    if volvo_profile:
        outputs = prepare_volvo_configs(
            _read_json(provider_config_path), _read_json(provider_lola_config_path),
        )
    elif horn_profile:
        outputs = prepare_horn_configs(
            _read_json(provider_config_path), _read_json(provider_lola_config_path),
        )
    else:
        outputs = prepare_configs(
            _read_json(body_manifest_path),
            _read_json(provider_config_path),
            _read_json(provider_lola_config_path),
        )
    for filename, config in outputs.items():
        relative = "mw_com_provider/generated" if filename.startswith("socketcan_provider") else "etc"
        target = output_root / relative / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare CAN profiles and their matching SHM/provider routing."
    )
    parser.add_argument("--body-manifest", type=Path, required=True)
    parser.add_argument("--provider-config", type=Path, required=True)
    parser.add_argument("--provider-lola-config", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--horn-profile", action="store_true")
    parser.add_argument("--volvo-profile", action="store_true")
    args = parser.parse_args()
    write_configs(
        args.body_manifest, args.provider_config, args.provider_lola_config, args.output_root,
        horn_profile=args.horn_profile,
        volvo_profile=args.volvo_profile,
    )


if __name__ == "__main__":
    main()
