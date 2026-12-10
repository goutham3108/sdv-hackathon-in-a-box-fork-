#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0

import argparse
from pathlib import Path
import socket
import struct
import sys

for dependency_path in (
    Path(__file__).resolve().parent / "python-packages",
    Path(__file__).resolve().parents[1] / ".build" / "can-python-packages",
):
    if dependency_path.is_dir():
        sys.path.insert(0, str(dependency_path))

import cantools

CAN_INTERFACE = "vcan0"
CAN_STANDARD_ID_MASK = 0x7FF
CAN_EFF_FLAG = 0x80000000
CAN_RTR_FLAG = 0x40000000
CAN_ERR_FLAG = 0x20000000
CAN_FRAME = struct.Struct("=IB3x8s")
MESSAGE_NAME = "REMODUL_BB2_0x2DF"
SPEEDSET_SIGNAL = "CC_SetSpeed_x2DF"
COMPANION_SIGNAL = "CC_Byte6_TEST_x2DF"
MIN_SPEED_KMH = 0
MAX_SPEED_KMH = 249
COMPANION_NOT_AVAILABLE = 255


def load_database(path: Path):
    database = cantools.database.load_file(path, strict=True)
    try:
        message = database.get_message_by_name(MESSAGE_NAME)
        message.get_signal_by_name(SPEEDSET_SIGNAL)
        message.get_signal_by_name(COMPANION_SIGNAL)
    except KeyError as error:
        raise ValueError(f"DBC must contain {MESSAGE_NAME} and both mapped signals") from error
    return database


def encode_speed_frame(speed_kmh: int, database) -> bytes:
    if not MIN_SPEED_KMH <= speed_kmh <= MAX_SPEED_KMH:
        raise ValueError(f"cruise speed must be between {MIN_SPEED_KMH} and {MAX_SPEED_KMH} km/h")
    message = database.get_message_by_name(MESSAGE_NAME)
    payload = message.encode(
        {
            SPEEDSET_SIGNAL: speed_kmh,
            COMPANION_SIGNAL: COMPANION_NOT_AVAILABLE,
        },
        scaling=False,
        strict=True,
    )
    return CAN_FRAME.pack(message.frame_id, len(payload), payload.ljust(8, b"\0"))


def decode_speed_frame(frame: bytes, database) -> int | None:
    if len(frame) != CAN_FRAME.size:
        raise ValueError("SocketCAN frame must contain exactly 16 bytes")

    raw_can_id, data_length, data = CAN_FRAME.unpack(frame)
    if raw_can_id & (CAN_EFF_FLAG | CAN_RTR_FLAG | CAN_ERR_FLAG):
        return None
    message = database.get_message_by_name(MESSAGE_NAME)
    if raw_can_id & CAN_STANDARD_ID_MASK != message.frame_id:
        return None
    if data_length != message.length:
        raise ValueError(f"CAN payload must contain exactly {message.length} bytes")

    decoded = message.decode(
        data[:data_length],
        decode_choices=False,
        scaling=False,
        allow_truncated=False,
    )
    speed_kmh = decoded[SPEEDSET_SIGNAL]
    if not MIN_SPEED_KMH <= speed_kmh <= MAX_SPEED_KMH:
        return None
    return speed_kmh


def parse_speed(text: str) -> int:
    try:
        speed = int(text.strip())
    except ValueError as error:
        raise ValueError("enter a whole-number speed in km/h") from error
    if not MIN_SPEED_KMH <= speed <= MAX_SPEED_KMH:
        raise ValueError(f"speed must be between {MIN_SPEED_KMH} and {MAX_SPEED_KMH} km/h")
    return speed


def publish_speed(speed_kmh: int, database) -> None:
    frame = encode_speed_frame(speed_kmh, database)
    with socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as can_socket:
        can_socket.bind((CAN_INTERFACE,))
        can_socket.sendall(frame)
    message = database.get_message_by_name(MESSAGE_NAME)
    print(
        f"Published {SPEEDSET_SIGNAL}={speed_kmh} km/h on CAN "
        f"0x{message.frame_id:03X} via {CAN_INTERFACE}",
        flush=True,
    )


def receive_speeds(database) -> None:
    message = database.get_message_by_name(MESSAGE_NAME)
    with socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as can_socket:
        can_socket.bind((CAN_INTERFACE,))
        print(
            f"Receiving {SPEEDSET_SIGNAL} updates on CAN "
            f"0x{message.frame_id:03X} via {CAN_INTERFACE}. Ctrl+C returns to the menu.",
            flush=True,
        )
        while True:
            frame = can_socket.recv(CAN_FRAME.size)
            try:
                speed_kmh = decode_speed_frame(frame, database)
            except ValueError as error:
                print(f"Ignoring invalid CAN frame: {error}", file=sys.stderr, flush=True)
                continue
            if speed_kmh is not None:
                print(f"Received {SPEEDSET_SIGNAL}={speed_kmh} km/h", flush=True)


def menu(database) -> None:
    while True:
        print(
            "\n1. Publish cruise-control set speed to vcan0\n"
            "2. Receive KUKSA actuation frames from vcan0\n"
            "0. Exit",
            flush=True,
        )
        try:
            choice = input("Select: ").strip()
            if choice == "0":
                return
            if choice == "1":
                while True:
                    value = input("Speed in km/h (0-249), or b for menu: ").strip()
                    if value.lower() == "b":
                        break
                    try:
                        publish_speed(parse_speed(value), database)
                    except ValueError as error:
                        print(f"Invalid speed: {error}", file=sys.stderr, flush=True)
            elif choice == "2":
                receive_speeds(database)
            else:
                print("Select 1, 2, or 0.", file=sys.stderr, flush=True)
        except KeyboardInterrupt:
            print("\nReturning to menu.", flush=True)
        except EOFError:
            return


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Send or receive Volvo cruise-control set-speed frames on vcan0."
    )
    parser.add_argument("--dbc", type=Path, default=Path(__file__).resolve().with_name("volvo.dbc"))
    parser.add_argument("--mode", choices=["publish", "receive"])
    parser.add_argument("--value", help="integer km/h value for --mode publish")
    args = parser.parse_args()
    if args.value is not None and args.mode != "publish":
        parser.error("--value requires --mode publish")
    if args.mode == "publish" and args.value is None:
        parser.error("--mode publish requires --value")

    try:
        database = load_database(args.dbc)
        if args.mode == "publish":
            publish_speed(parse_speed(args.value), database)
        elif args.mode == "receive":
            receive_speeds(database)
        else:
            menu(database)
    except (OSError, ValueError, cantools.database.errors.Error) as error:
        parser.exit(1, f"DBC/SocketCAN error: {error}\n")
    except KeyboardInterrupt:
        print("\nStopped Volvo CAN test application.", flush=True)


if __name__ == "__main__":
    main()
