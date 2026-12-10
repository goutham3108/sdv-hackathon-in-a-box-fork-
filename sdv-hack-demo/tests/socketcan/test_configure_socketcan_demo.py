# SPDX-License-Identifier: Apache-2.0

import copy
import importlib.util
import json
from pathlib import Path
import unittest

script_path = Path(__file__).resolve().parents[2] / "tools/configure_socketcan_demo.py"
spec = importlib.util.spec_from_file_location("configure_socketcan_demo", script_path)
configure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(configure)


def service_instance(specifier, instance_id):
    return {
        "instanceSpecifier": specifier,
        "instances": [{
            "instanceId": instance_id,
            "allowedProvider": {"QM": [4001, 4002, 0]},
            "allowedConsumer": {"QM": [4001, 4002, 0]},
            "events": [],
        }],
    }


class SocketCanConfigTests(unittest.TestCase):
    def setUp(self):
        self.body = {
            "global": {"applicationID": 4001},
            "serviceInstances": [
                service_instance(configure.BODY_CONTROL_INSTANCE, 1),
                service_instance("/standard_vehicle_actuators", 2),
            ],
        }
        self.provider_lola = copy.deepcopy(self.body)
        self.provider_lola["global"]["applicationID"] = 4002
        self.provider = {"mappings": [{
            "vss_path": "Vehicle.Speed", "datatype": "float",
            "service": "BodyControlModuleService",
            "instance": "standard_vehicle_datapoints",
            "member": "vehicle_speed", "direction": "datapoint",
        }, {
            "vss_path": "Vehicle.Body.Horn.IsActive", "datatype": "bool",
            "service": "BodyControlModuleService",
            "instance": "standard_vehicle_actuators",
            "member": "horn_is_active", "direction": "actuator",
        }]}

    def test_isolates_source_and_routes_response_to_original_broker_instance(self):
        inputs = copy.deepcopy((self.body, self.provider, self.provider_lola))
        outputs = configure.prepare_configs(self.body, self.provider, self.provider_lola)
        self.assertEqual(inputs, (self.body, self.provider, self.provider_lola))
        self.assertEqual(outputs["socketcan_provider_config.json"], self.provider)
        self.assertEqual(outputs["socketcan_provider_lola_config.json"], self.provider_lola)
        source = configure._datapoint_instance(
            outputs["body_control_module_socketcan_lola_config.json"]
        )["instances"][0]
        bridge = outputs["socketcan_bridge_lola_config.json"]
        bridge_source = configure._datapoint_instance(bridge)["instances"][0]
        returned = next(
            item for item in bridge["serviceInstances"]
            if item["instanceSpecifier"] == configure.CAN_RETURN_INSTANCE
        )["instances"][0]
        self.assertEqual(source["instanceId"], bridge_source["instanceId"])
        self.assertNotEqual(source["instanceId"], returned["instanceId"])
        self.assertEqual(returned["instanceId"], 1)
        self.assertIn(4003, source["allowedConsumer"]["QM"])
        self.assertIn(4003, returned["allowedProvider"]["QM"])
        self.assertEqual(bridge["global"]["applicationID"], 4003)
        self.assertIn(4003, bridge["serviceInstances"][1]["instances"][0]["allowedConsumer"]["QM"])

    def test_rejects_unsupported_mapping_and_instance_collision(self):
        self.provider["mappings"][0]["service"] = "VehicleDynamicsService"
        with self.assertRaisesRegex(ValueError, "existing BodyControl"):
            configure.prepare_configs(self.body, self.provider, self.provider_lola)
        self.provider["mappings"][0]["service"] = "BodyControlModuleService"
        self.body["serviceInstances"][1]["instances"][0]["instanceId"] = 100
        with self.assertRaisesRegex(ValueError, "already in use"):
            configure.prepare_configs(self.body, self.provider, self.provider_lola)

    def test_rejects_duplicate_speed_mapping(self):
        self.provider["mappings"].append(copy.deepcopy(self.provider["mappings"][0]))
        with self.assertRaisesRegex(ValueError, "exactly one Vehicle.Speed"):
            configure.prepare_configs(self.body, self.provider, self.provider_lola)

    def test_routes_existing_horn_targets_without_changing_provider(self):
        inputs = copy.deepcopy((self.body, self.provider, self.provider_lola))
        outputs = configure.prepare_configs(
            self.body, self.provider, self.provider_lola,
        )
        self.assertEqual(inputs, (self.body, self.provider, self.provider_lola))
        mapping = outputs["socketcan_provider_config.json"]["mappings"][0]
        self.assertEqual(mapping["direction"], "datapoint")
        self.assertEqual(mapping["instance"], "standard_vehicle_datapoints")
        self.assertNotIn("actuation_binding", mapping)
        self.assertEqual(outputs["socketcan_provider_config.json"], self.provider)
        bridge = outputs["socketcan_bridge_lola_config.json"]
        actuators = next(
            item for item in bridge["serviceInstances"]
            if item["instanceSpecifier"] == "/standard_vehicle_actuators"
        )["instances"][0]
        self.assertEqual(actuators["instanceId"], 2)
        self.assertIn(4003, actuators["allowedConsumer"]["QM"])
        self.assertEqual(outputs["socketcan_provider_lola_config.json"], self.provider_lola)


class GatewayHornConfigTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2]
        self.provider = json.loads((root / "can-test/horn_provider_config.json").read_text())
        self.manifest = {
            "global": {"applicationID": 4001},
            "serviceTypes": [{"serviceTypeName": "/body_control_module_rx",
                              "bindings": [{"serviceId": 17153}]}],
            "serviceInstances": [
                service_instance(specifier, instance_id)
                for specifier, instance_id in [
                    ("/body_control_module/local_tx", 4096),
                    ("/body_control_module/network_rx", 4097),
                    ("/vehicle_high_beam/local_tx", 4096),
                    ("/vehicle_high_beam/network_rx", 4097),
                    ("/Vehicle/Service2/Instance", 2),
                ]
            ],
        }

    def test_reuses_bidirectional_horn_binding_and_physical_instances(self):
        original = copy.deepcopy((self.provider, self.manifest))
        outputs = configure.prepare_horn_configs(self.provider, self.manifest)
        self.assertEqual((self.provider, self.manifest), original)
        self.assertEqual(outputs["socketcan_provider_config.json"], self.provider)
        for filename, application_id in (
            ("socketcan_provider_lola_config.json", 4002),
            ("socketcan_bridge_lola_config.json", 4003),
        ):
            manifest = outputs[filename]
            self.assertEqual(manifest["global"]["applicationID"], application_id)
            self.assertEqual(manifest["serviceInstances"][:5], self.manifest["serviceInstances"])
            self.assertEqual(manifest["serviceInstances"][-1]["instanceSpecifier"],
                             "/score_app_command/menu_tx")

    def test_rejects_wrong_binding_or_missing_original_instance(self):
        self.provider["mappings"][0]["direction"] = "actuator"
        with self.assertRaisesRegex(ValueError, "original bidirectional"):
            configure.prepare_horn_configs(self.provider, self.manifest)
        self.provider["mappings"][0]["direction"] = "bidirectional"
        self.manifest["serviceInstances"].pop(0)
        with self.assertRaisesRegex(ValueError, "/body_control_module/local_tx"):
            configure.prepare_horn_configs(self.provider, self.manifest)

    def test_rejects_optional_ingress_id_collisions(self):
        self.manifest["serviceTypes"][0]["bindings"][0]["serviceId"] = 32766
        with self.assertRaisesRegex(ValueError, "service ID 32766"):
            configure.prepare_horn_configs(self.provider, self.manifest)
        self.manifest["serviceTypes"][0]["bindings"][0]["serviceId"] = 17153
        self.manifest["serviceInstances"][0]["instances"][0]["instanceId"] = 32766
        with self.assertRaisesRegex(ValueError, "instance ID 32766"):
            configure.prepare_horn_configs(self.provider, self.manifest)


class VolvoProfileConfigTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2]
        self.provider = json.loads((root / "can-test/volvo_provider_config.json").read_text())
        self.manifest = {
            "global": {"applicationID": 4001},
            "serviceInstances": [
                service_instance(configure.BODY_CONTROL_INSTANCE, 1),
                service_instance("/standard_vehicle_actuators", 2),
            ],
        }
        for item in self.manifest["serviceInstances"]:
            item["instances"][0]["events"] = [{"eventName": "vehicle_speed"}]

    def test_routes_can_feedback_and_kuksa_actuation_via_existing_speed_member(self):
        original = copy.deepcopy((self.provider, self.manifest))
        outputs = configure.prepare_volvo_configs(self.provider, self.manifest)
        self.assertEqual((self.provider, self.manifest), original)
        mapping = outputs["socketcan_provider_config.json"]["mappings"][0]
        self.assertEqual(mapping["vss_path"], "Vehicle.ADAS.CruiseControl.SpeedSet")
        self.assertEqual(mapping["direction"], "bidirectional")
        self.assertEqual(mapping["actuation_binding"]["instance"], "standard_vehicle_actuators")

        provider = outputs["socketcan_provider_lola_config.json"]
        bridge = outputs["socketcan_bridge_lola_config.json"]
        self.assertEqual(provider["global"]["applicationID"], 4002)
        self.assertEqual(bridge["global"]["applicationID"], 4003)
        for manifest in (provider, bridge):
            datapoints = configure._configured_instance(
                manifest, configure.BODY_CONTROL_INSTANCE
            )
            actuators = configure._configured_instance(
                manifest, "/standard_vehicle_actuators"
            )
            self.assertIn(4003, datapoints["allowedProvider"]["QM"])
            self.assertIn(4002, datapoints["allowedConsumer"]["QM"])
            self.assertIn(4002, actuators["allowedProvider"]["QM"])
            self.assertIn(4003, actuators["allowedConsumer"]["QM"])

    def test_rejects_non_bidirectional_or_wrong_speed_mapping(self):
        self.provider["mappings"][0]["vss_path"] = "Vehicle.Speed"
        with self.assertRaisesRegex(ValueError, "bidirectional Volvo SpeedSet"):
            configure.prepare_volvo_configs(self.provider, self.manifest)


if __name__ == "__main__":
    unittest.main()
