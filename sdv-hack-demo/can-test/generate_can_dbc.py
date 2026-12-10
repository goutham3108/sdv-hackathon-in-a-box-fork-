#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0

import argparse
from pathlib import Path
import re
import sys

import cantools

EXPECTED_MESSAGES = {
    "HornTarget": "HORN_TARGET",
    "HornFeedback": "HORN_FEEDBACK",
}


def parse_can_database(path: Path):
    database = cantools.database.load_file(path, strict=True)
    if {message.name for message in database.messages} != set(EXPECTED_MESSAGES):
        raise ValueError("horn DBC must define exactly HornTarget and HornFeedback")

    definitions = {}
    for message_name, prefix in EXPECTED_MESSAGES.items():
        message = database.get_message_by_name(message_name)
        if message.is_extended_frame:
            raise ValueError(f"{message_name} must use a standard 11-bit CAN identifier")
        if message.length < 1 or message.length > 8:
            raise ValueError(f"{message_name} must fit in a classic CAN frame")
        if [signal.name for signal in message.signals] != ["IsActive"]:
            raise ValueError(f"{message_name} must contain exactly the IsActive signal")

        signal = message.signals[0]
        if (
            signal.length != 1
            or signal.byte_order != "little_endian"
            or signal.is_signed
            or signal.scale != 1
            or signal.offset != 0
            or signal.start >= 8
        ):
            raise ValueError(
                f"{message_name}.IsActive must be one unsigned little-endian boolean bit"
            )
        if set(signal.choices or {}) != {0, 1}:
            raise ValueError(f"{message_name}.IsActive must define values 0 and 1")
        definitions[prefix] = {
            "can_id": message.frame_id,
            "dlc": message.length,
            "start_bit": signal.start,
        }
    return definitions


def rust_source(definitions: dict[str, dict[str, int]]) -> str:
    lines = ["// Generated from horn_demo.dbc; do not edit."]
    for prefix, definition in definitions.items():
        rust_prefix = re.sub(r"[^A-Z0-9_]", "_", prefix)
        lines.extend(
            [
                f"pub const {rust_prefix}_CAN_ID: u32 = {definition['can_id']};",
                f"pub const {rust_prefix}_DLC: usize = {definition['dlc']};",
                f"pub const {rust_prefix}_START_BIT: usize = {definition['start_bit']};",
            ]
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate horn DBC and generate bridge constants.")
    parser.add_argument("--dbc", type=Path, required=True)
    parser.add_argument("--rust-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        generated = rust_source(parse_can_database(args.dbc))
    except (OSError, cantools.database.errors.Error, ValueError) as error:
        parser.exit(1, f"DBC error: {error}\n")
    args.rust_output.parent.mkdir(parents=True, exist_ok=True)
    args.rust_output.write_text(generated, encoding="utf-8")


if __name__ == "__main__":
    main()
