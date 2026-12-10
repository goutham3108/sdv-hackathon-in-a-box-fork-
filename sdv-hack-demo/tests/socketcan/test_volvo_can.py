# SPDX-License-Identifier: Apache-2.0

import importlib.util
from pathlib import Path
import tempfile
import unittest

root = Path(__file__).resolve().parents[2]
test_app_path = root / "can-test/volvo_can_test.py"
test_app_spec = importlib.util.spec_from_file_location("volvo_can_test", test_app_path)
volvo_app = importlib.util.module_from_spec(test_app_spec)
test_app_spec.loader.exec_module(volvo_app)
generator_path = root / "can-test/generate_volvo_dbc.py"
generator_spec = importlib.util.spec_from_file_location("generate_volvo_dbc", generator_path)
generator = importlib.util.module_from_spec(generator_spec)
generator_spec.loader.exec_module(generator)

DBC_FIXTURE = """\
VERSION ""
NS_ :
    CM_
    BA_DEF_
    BA_
    BA_DEF_DEF_
BS_:
BU_: Node
BO_ 735 REMODUL_BB2_0x2DF: 8 Node
 SG_ CC_Byte6_TEST_x2DF : 40|8@1+ (1,0) [0|255] "" Node
 SG_ CC_SetSpeed_x2DF : 24|8@1+ (1,0) [0|255] "Km_per_h" Node
CM_ SG_ 735 CC_Byte6_TEST_x2DF "250 - 254 Error ; 255 Not available";
CM_ SG_ 735 CC_SetSpeed_x2DF "250 - 254 Error ; 255 Not available";
"""


class VolvoCanTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.dbc_path = Path(self.temporary_directory.name) / "volvo.dbc"
        self.dbc_path.write_text(DBC_FIXTURE, encoding="utf-8")
        self.database = volvo_app.load_database(self.dbc_path)

    def test_parser_generates_the_expected_standard_can_contract(self):
        definition = generator.parse_volvo_database(self.dbc_path)
        self.assertEqual(
            definition,
            {
                "can_id": 0x2DF,
                "dlc": 8,
                "byte_index": 3,
                "min_raw": 0,
                "max_valid_raw": 249,
            },
        )
        generated = generator.rust_source(definition)
        self.assertIn("VOLVO_SPEEDSET_CAN_ID: u32 = 735", generated)
        self.assertIn("VOLVO_SPEEDSET_BYTE_INDEX: usize = 3", generated)

    def test_test_app_encodes_and_decodes_the_dbc_signal(self):
        frame = volvo_app.encode_speed_frame(80, self.database)
        self.assertEqual(volvo_app.decode_speed_frame(frame, self.database), 80)

        message = self.database.get_message_by_name(volvo_app.MESSAGE_NAME)
        payload = message.encode(
            {
                volvo_app.SPEEDSET_SIGNAL: 255,
                volvo_app.COMPANION_SIGNAL: volvo_app.COMPANION_NOT_AVAILABLE,
            },
            scaling=False,
        )
        unavailable = volvo_app.CAN_FRAME.pack(
            message.frame_id,
            len(payload),
            payload.ljust(8, b"\0"),
        )
        self.assertIsNone(volvo_app.decode_speed_frame(unavailable, self.database))
        with self.assertRaises(ValueError):
            volvo_app.encode_speed_frame(250, self.database)


if __name__ == "__main__":
    unittest.main()
