# SPDX-License-Identifier: Apache-2.0

import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch

script_path = (
    Path(__file__).resolve().parents[2] / "can-test" / "can_echo_test.py"
)
spec = importlib.util.spec_from_file_location("can_echo_test", script_path)
can_echo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(can_echo)
generator_path = script_path.with_name("generate_can_dbc.py")
generator_spec = importlib.util.spec_from_file_location("generate_can_dbc", generator_path)
generator = importlib.util.module_from_spec(generator_spec)
generator_spec.loader.exec_module(generator)


class CanEchoProtocolTests(unittest.TestCase):
    def test_dbc_defines_ids_lengths_and_generated_rust_contract(self):
        definitions = generator.parse_can_database(
            script_path.with_name("horn_demo.dbc")
        )
        self.assertEqual(
            definitions,
            {
                "HORN_TARGET": {"can_id": 0x321, "dlc": 1, "start_bit": 0},
                "HORN_FEEDBACK": {"can_id": 0x322, "dlc": 1, "start_bit": 0},
            },
        )
        generated = generator.rust_source(definitions)
        self.assertIn("HORN_TARGET_CAN_ID: u32 = 801", generated)
        self.assertIn("HORN_FEEDBACK_CAN_ID: u32 = 802", generated)

    def test_menu_publishes_entered_value_without_waiting_for_a_frame(self):
        with (
            patch("builtins.input", side_effect=["1", "nan", "hello", "true", "b", "0"]),
            patch("sys.stdout", new_callable=io.StringIO),
            patch("sys.stderr", new_callable=io.StringIO) as errors,
            patch.object(can_echo.socket, "socket") as socket_factory,
        ):
            can_echo.menu()
            can_socket = socket_factory.return_value.__enter__.return_value
            can_socket.sendall.assert_called_once_with(
                can_echo.encode_horn_frame(True)
            )
            can_socket.recv.assert_not_called()
            self.assertEqual(errors.getvalue().count("Invalid horn value:"), 2)

    def test_menu_receives_without_echoing_and_returns_on_interrupt(self):
        frame = can_echo.CAN_FRAME.pack(can_echo.HORN_TO_TEST_CAN_ID, 1, b"\x01" + b"\0" * 7)
        with (
            patch("builtins.input", side_effect=["2", "0"]),
            patch("sys.stdout", new_callable=io.StringIO) as output,
            patch.object(can_echo.socket, "socket") as socket_factory,
        ):
            can_socket = socket_factory.return_value.__enter__.return_value
            can_socket.recv.side_effect = [frame, KeyboardInterrupt]
            can_echo.menu()
            self.assertIn("Received Vehicle.Body.Horn.IsActive target=true", output.getvalue())
            can_socket.sendall.assert_not_called()

    def test_horn_decoder_accepts_both_states_and_rejects_bad_payloads(self):
        for value in (0, 1):
            frame = can_echo.CAN_FRAME.pack(can_echo.HORN_TO_TEST_CAN_ID, 1, bytes([value]) + b"\0" * 7)
            self.assertEqual(can_echo.decode_horn_frame(frame), bool(value))
        for length, value in ((1, 2), (4, 1), (0, 0)):
            frame = can_echo.CAN_FRAME.pack(can_echo.HORN_TO_TEST_CAN_ID, length, bytes([value]) + b"\0" * 7)
            with self.subTest(length=length, value=value), self.assertRaises(ValueError):
                can_echo.decode_horn_frame(frame)
        speed = can_echo.encode_speed_frame(can_echo.SPEED_FROM_TEST_CAN_ID, 42.5)
        self.assertIsNone(can_echo.decode_horn_frame(speed))

    def test_publish_accepts_only_boolean_input(self):
        for value in ("nan", "2", "-1", "42.5", "not-a-boolean"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                can_echo.parse_horn(value)
        for text, expected in (("true", True), ("1", True), ("false", False), ("0", False)):
            self.assertEqual(can_echo.parse_horn(text), expected)
            frame = can_echo.encode_horn_frame(expected)
            raw = can_echo.decode_payload(frame, can_echo.HORN_FROM_TEST_CAN_ID, 1)
            self.assertEqual(
                can_echo.HORN_FEEDBACK_MESSAGE.decode(
                    raw,
                    decode_choices=False,
                    scaling=False,
                )["IsActive"],
                expected,
            )

    def test_speed_frame_round_trip(self):
        frame = can_echo.encode_speed_frame(can_echo.SPEED_TO_TEST_CAN_ID, 42.5)
        self.assertEqual(
            can_echo.decode_speed_frame(frame, can_echo.SPEED_TO_TEST_CAN_ID),
            42.5,
        )

    def test_response_uses_distinct_identifier(self):
        frame = can_echo.encode_speed_frame(can_echo.SPEED_FROM_TEST_CAN_ID, 12.0)
        self.assertEqual(
            can_echo.decode_speed_frame(frame, can_echo.SPEED_FROM_TEST_CAN_ID),
            12.0,
        )
        self.assertIsNone(
            can_echo.decode_speed_frame(frame, can_echo.SPEED_TO_TEST_CAN_ID)
        )

    def test_rejects_malformed_or_out_of_range_speed(self):
        with self.assertRaises(ValueError):
            can_echo.encode_speed_frame(can_echo.SPEED_TO_TEST_CAN_ID, 301.0)
        with self.assertRaises(ValueError):
            can_echo.decode_speed_frame(b"short", can_echo.SPEED_TO_TEST_CAN_ID)
        with self.assertRaises(ValueError):
            can_echo.decode_speed_frame(
                can_echo.CAN_FRAME.pack(
                    can_echo.SPEED_TO_TEST_CAN_ID,
                    3,
                    b"\0" * 8,
                ),
                can_echo.SPEED_TO_TEST_CAN_ID,
            )


if __name__ == "__main__":
    unittest.main()
