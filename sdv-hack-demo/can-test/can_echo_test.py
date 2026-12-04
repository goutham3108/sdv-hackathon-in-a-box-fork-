#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0

import argparse
import math
import socket
import struct
import sys

CAN_INTERFACE = "vcan0"
SPEED_TO_TEST_CAN_ID = 0x321
HORN_TO_TEST_CAN_ID = 0x321
HORN_FROM_TEST_CAN_ID = 0x322
SPEED_FROM_TEST_CAN_ID = 0x322
CAN_STANDARD_ID_MASK = 0x7FF
CAN_EFF_FLAG = 0x80000000
CAN_RTR_FLAG = 0x40000000
CAN_ERR_FLAG = 0x20000000
MAX_SPEED_KMH = 300.0
CAN_FRAME = struct.Struct("=IB3x8s")


def encode_speed_frame(can_id: int, speed_kmh: float) -> bytes:
    if not 0 <= can_id <= CAN_STANDARD_ID_MASK:
        raise ValueError("CAN ID must be an 11-bit standard identifier")
    if not math.isfinite(speed_kmh) or not 0 <= speed_kmh <= MAX_SPEED_KMH:
        raise ValueError("Vehicle.Speed must be finite and between 0 and 300 km/h")
    payload = struct.pack("<f", speed_kmh)
    return CAN_FRAME.pack(can_id, len(payload), payload.ljust(8, b"\0"))


def decode_payload(frame: bytes, expected_id: int, expected_length: int) -> bytes | None:
    if len(frame) != CAN_FRAME.size:
        raise ValueError("SocketCAN frame must contain exactly 16 bytes")

    raw_can_id, data_length, data = CAN_FRAME.unpack(frame)
    if raw_can_id & (CAN_EFF_FLAG | CAN_RTR_FLAG | CAN_ERR_FLAG):
        return None
    if raw_can_id & CAN_STANDARD_ID_MASK != expected_id:
        return None
    if data_length != expected_length:
        raise ValueError(f"CAN payload must contain exactly {expected_length} bytes")
    return data[:data_length]


def decode_speed_frame(frame: bytes, expected_id: int) -> float | None:
    payload = decode_payload(frame, expected_id, 4)
    if payload is None:
        return None
    speed_kmh = struct.unpack("<f", payload)[0]
    if not math.isfinite(speed_kmh) or not 0 <= speed_kmh <= MAX_SPEED_KMH:
        raise ValueError("Vehicle.Speed must be finite and between 0 and 300 km/h")
    return speed_kmh


def decode_horn_frame(frame: bytes) -> bool | None:
    payload = decode_payload(frame, HORN_TO_TEST_CAN_ID, 1)
    if payload is None:
        return None
    if payload[0] not in (0, 1):
        raise ValueError("Horn target must be encoded as 0 or 1")
    return bool(payload[0])


def encode_horn_frame(active: bool) -> bytes:
    return CAN_FRAME.pack(HORN_FROM_TEST_CAN_ID, 1, bytes([active]) + b"\0" * 7)


def run(response_speed: float | None) -> None:
    with socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as can_socket:
        can_socket.bind((CAN_INTERFACE,))
        print(
            f"Listening on {CAN_INTERFACE}: 0x{SPEED_TO_TEST_CAN_ID:03X} Vehicle.Speed; "
            f"replying on 0x{SPEED_FROM_TEST_CAN_ID:03X}",
            flush=True,
        )
        while True:
            frame = can_socket.recv(CAN_FRAME.size)
            try:
                received_speed = decode_speed_frame(frame, SPEED_TO_TEST_CAN_ID)
            except ValueError as error:
                print(f"Ignoring invalid CAN frame: {error}", file=sys.stderr, flush=True)
                continue
            if received_speed is None:
                continue

            reply_speed = received_speed if response_speed is None else response_speed
            can_socket.sendall(encode_speed_frame(SPEED_FROM_TEST_CAN_ID, reply_speed))
            print(
                f"received Vehicle.Speed={received_speed:.2f} km/h; "
                f"sent response={reply_speed:.2f} km/h",
                flush=True,
            )


def parse_horn(text: str) -> bool:
    value = text.strip().lower()
    if value in ("true", "1"):
        return True
    if value in ("false", "0"):
        return False
    raise ValueError("horn value must be true/false or 1/0")


def publish_value(active: bool) -> None:
    with socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as can_socket:
        can_socket.bind((CAN_INTERFACE,))
        can_socket.sendall(encode_horn_frame(active))
    print(f"Published Vehicle.Body.Horn.IsActive={str(active).lower()} on CAN 0x322", flush=True)


def receive_values() -> None:
    with socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as can_socket:
        can_socket.bind((CAN_INTERFACE,))
        print(
            "Receiving Vehicle.Body.Horn.IsActive targets on CAN 0x321. Ctrl+C returns to the menu.",
            flush=True,
        )
        while True:
            frame = can_socket.recv(CAN_FRAME.size)
            try:
                active = decode_horn_frame(frame)
            except ValueError as error:
                print(f"Ignoring invalid CAN frame: {error}", file=sys.stderr, flush=True)
                continue
            if active is not None:
                print(
                    f"Received Vehicle.Body.Horn.IsActive target={str(active).lower()}",
                    flush=True,
                )


def menu() -> None:
    while True:
        print("\n1. Publish Vehicle.Body.Horn.IsActive\n2. Receive Vehicle.Body.Horn.IsActive\n0. Exit", flush=True)
        try:
            choice = input("Select: ").strip()
            if choice == "0":
                return
            if choice == "1":
                while True:
                    value = input("Horn value (true/false or 1/0), or b for menu: ").strip()
                    if value.lower() == "b":
                        break
                    try:
                        active = parse_horn(value)
                    except ValueError as error:
                        print(f"Invalid horn value: {error}", file=sys.stderr, flush=True)
                        continue
                    publish_value(active)
            elif choice == "2":
                receive_values()
            else:
                print("Select 1, 2, or 0.", file=sys.stderr, flush=True)
        except KeyboardInterrupt:
            print("\nReturning to menu.", flush=True)
        except EOFError:
            return


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Publish horn feedback or receive horn targets over vcan0."
    )
    parser.add_argument("--mode", choices=["publish", "receive", "echo"])
    parser.add_argument("--value", type=parse_horn, help="true/false value for --mode publish")
    parser.add_argument(
        "--response-speed",
        type=float,
        help="send this fixed speed in every response; default is to echo the received value",
    )
    args = parser.parse_args()
    if args.value is not None and args.mode != "publish":
        parser.error("--value requires --mode publish")
    if args.mode == "publish" and args.value is None:
        parser.error("--mode publish requires --value")
    if args.response_speed is not None and args.mode not in (None, "echo"):
        parser.error("--response-speed is only available in echo mode")
    if args.response_speed is not None and (
        not math.isfinite(args.response_speed)
        or not 0 <= args.response_speed <= MAX_SPEED_KMH
    ):
        parser.error("--response-speed must be finite and between 0 and 300 km/h")

    try:
        if args.mode == "publish":
            publish_value(args.value)
        elif args.mode == "receive":
            receive_values()
        elif args.mode == "echo" or args.response_speed is not None:
            run(args.response_speed)
        else:
            menu()
    except KeyboardInterrupt:
        print("\nStopped CAN test application.", flush=True)
    except OSError as error:
        parser.exit(1, f"SocketCAN error: {error}\n")


if __name__ == "__main__":
    main()
