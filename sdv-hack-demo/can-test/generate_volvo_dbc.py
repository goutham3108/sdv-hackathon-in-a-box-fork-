#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0

import argparse
from pathlib import Path
import re
import sys

import cantools

MESSAGE_NAME = "REMODUL_BB2_0x2DF"
SIGNAL_NAME = "CC_SetSpeed_x2DF"


def parse_volvo_database(path: Path) -> dict[str, int | float]:
    database = cantools.database.load_file(path, strict=True)
    try:
        message = database.get_message_by_name(MESSAGE_NAME)
        signal = message.get_signal_by_name(SIGNAL_NAME)
    except KeyError as error:
        raise ValueError(
            f"DBC must contain {MESSAGE_NAME}.{SIGNAL_NAME}"
        ) from error
    if message.is_extended_frame or message.frame_id > 0x7FF:
        raise ValueError(f"{MESSAGE_NAME} must use a standard CAN identifier")
    if not 1 <= message.length <= 8:
        raise ValueError(f"{MESSAGE_NAME} must fit in a classic CAN frame")
    if (
        signal.length != 8
        or signal.byte_order != "little_endian"
        or signal.is_signed
        or signal.start % 8 != 0
        or signal.scale != 1
        or signal.offset != 0
    ):
        raise ValueError(
            f"{SIGNAL_NAME} must be an unsigned, byte-aligned 8-bit signal "
            "with scale 1 and offset 0"
        )

    error_value = re.search(r"(\d+)\s*-\s*\d+\s+Error", signal.comment or "", re.IGNORECASE)
    unavailable_value = re.search(
        r"(\d+)\s+Not available",
        signal.comment or "",
        re.IGNORECASE,
    )
    if error_value is None or unavailable_value is None:
        raise ValueError(f"{SIGNAL_NAME} must document its error and unavailable raw values")
    max_valid_raw = min(int(error_value.group(1)), int(unavailable_value.group(1))) - 1
    if not signal.minimum <= max_valid_raw <= signal.maximum:
        raise ValueError(f"{SIGNAL_NAME} has invalid documented raw-value bounds")

    return {
        "can_id": message.frame_id,
        "dlc": message.length,
        "byte_index": signal.start // 8,
        "min_raw": int(signal.minimum),
        "max_valid_raw": max_valid_raw,
    }


def rust_source(definition: dict[str, int | float]) -> str:
    return "\n".join(
        [
            "// Generated from the selected Volvo DBC; do not edit.",
            f"pub const VOLVO_SPEEDSET_CAN_ID: u32 = {definition['can_id']};",
            f"pub const VOLVO_SPEEDSET_DLC: usize = {definition['dlc']};",
            f"pub const VOLVO_SPEEDSET_BYTE_INDEX: usize = {definition['byte_index']};",
            f"pub const VOLVO_SPEEDSET_MIN_RAW: u8 = {definition['min_raw']};",
            f"pub const VOLVO_SPEEDSET_MAX_VALID_RAW: u8 = {definition['max_valid_raw']};",
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate the Volvo cruise-control speed signal and generate Rust metadata."
    )
    parser.add_argument("--dbc", type=Path, required=True)
    parser.add_argument("--rust-output", type=Path, required=True)
    args = parser.parse_args()
    try:
        generated = rust_source(parse_volvo_database(args.dbc))
    except (OSError, cantools.database.errors.Error, ValueError) as error:
        parser.exit(1, f"Volvo DBC error: {error}\n")
    args.rust_output.parent.mkdir(parents=True, exist_ok=True)
    args.rust_output.write_text(generated, encoding="utf-8")


if __name__ == "__main__":
    main()
