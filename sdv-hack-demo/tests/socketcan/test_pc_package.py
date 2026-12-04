# SPDX-License-Identifier: Apache-2.0

import os
import json
from pathlib import Path
import shlex
import signal
import socket
import subprocess
import tempfile
import time
import unittest


@unittest.skipUnless(os.environ.get("SDV_TEST_PC_PACKAGE") == "1", "requires built PC package and vcan0")
class PcPackageTests(unittest.TestCase):
    def test_relocated_package_publishes_and_receives_original_bidirectional_horn(self):
        repo = Path(__file__).resolve().parents[3]
        archive = repo / "sdv-hack-demo/dist/vehicle-pc.tar.gz"
        with tempfile.TemporaryDirectory(prefix="sdv-pc-test-") as directory:
            root = Path(directory)
            subprocess.run(["tar", "-xzf", str(archive), "-C", str(root)], check=True)
            self.assertEqual(
                {path.name for path in root.iterdir()}, {"kuksa-to-shm", "can"}
            )
            provider = json.loads((root / "kuksa-to-shm/etc/provider.json").read_text())
            horn = provider["mappings"][0]
            self.assertEqual(horn["direction"], "bidirectional")
            self.assertEqual(horn["service"], "/body_control_module_rx")
            self.assertEqual(horn["actuation_binding"]["service"], "/body_control_module_tx")
            self.assertEqual(
                provider, json.loads((repo / "sdv-hack-demo/can-test/horn_provider_config.json").read_text()),
            )
            # Keep the test's LoLa instances separate from any local demo.
            for path in (root / "kuksa-to-shm/etc/lola.json", root / "can/etc/socketcan_bridge_lola_config.json"):
                manifest = json.loads(path.read_text())
                for service in manifest["serviceInstances"]:
                    for instance in service["instances"]:
                        instance["instanceId"] += 20000
                path.write_text(json.dumps(manifest))
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            commands = [
                ["bash", str(root / "kuksa-to-shm/start.sh")],
                ["bash", str(root / "can/start.sh")],
            ]
            processes = []

            def cli_command(*arguments):
                cli = [
                    str(root / "kuksa-to-shm/databroker-cli"),
                    "--server", f"http://127.0.0.1:{port}", *arguments,
                ]
                # The upstream CLI initializes a terminal even for a single command.
                return subprocess.run(
                    ["script", "-qec", shlex.join(cli), "/dev/null"],
                    capture_output=True, text=True, timeout=4,
                )

            def wait_for_text(log, text):
                for _ in range(60):
                    self.assertTrue(all(process.poll() is None for process in processes))
                    log.seek(0)
                    if text in log.read():
                        return
                    time.sleep(0.1)
                self.fail(f"Timed out waiting for {text}")

            with (
                tempfile.TemporaryFile(mode="w+") as log,
                tempfile.TemporaryFile(mode="w+") as app_log,
            ):
                try:
                    for command in commands:
                        processes.append(subprocess.Popen(
                            command, stdout=log, stderr=subprocess.STDOUT,
                            env={**os.environ, "VDB_ADDRESS": f"127.0.0.1:{port}"},
                        ))
                    wait_for_text(log, "SocketCAN bridge ready")
                    app = subprocess.Popen(
                        ["python3", str(root / "can/can_echo_test.py")],
                        stdin=subprocess.PIPE, stdout=app_log, stderr=subprocess.STDOUT,
                        text=True,
                    )
                    processes.append(app)
                    app.stdin.write("1\ntrue\nb\n2\n")
                    app.stdin.flush()
                    wait_for_text(app_log, "Receiving Vehicle.Body.Horn.IsActive targets")
                    for _ in range(30):
                        result = cli_command("get", "Vehicle.Body.Horn.IsActive")
                        if "Vehicle.Body.Horn.IsActive: true" in result.stdout:
                            break
                        time.sleep(0.2)
                    else:
                        self.fail(f"Menu publish not visible in KUKSA: {result.stdout} {result.stderr}")
                    for target in ("true", "false"):
                        result = cli_command("actuate", "Vehicle.Body.Horn.IsActive", target)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        wait_for_text(app_log, f"Received Vehicle.Body.Horn.IsActive target={target}")
                    time.sleep(0.3)
                    result = cli_command("get", "Vehicle.Body.Horn.IsActive")
                    self.assertIn("Vehicle.Body.Horn.IsActive: true", result.stdout)
                    subprocess.run([
                        "python3", str(root / "can/can_echo_test.py"),
                        "--mode", "publish", "--value", "false",
                    ], check=True, capture_output=True, text=True, timeout=4)
                    for _ in range(30):
                        result = cli_command("get", "Vehicle.Body.Horn.IsActive")
                        if "Vehicle.Body.Horn.IsActive: false" in result.stdout:
                            break
                        time.sleep(0.1)
                    else:
                        self.fail(f"False horn feedback not visible: {result.stdout}")
                    app.send_signal(signal.SIGINT)
                    wait_for_text(app_log, "Returning to menu.")
                    app.stdin.write("0\n")
                    app.stdin.flush()
                    self.assertEqual(app.wait(timeout=4), 0)
                except (AssertionError, subprocess.SubprocessError):
                    log.seek(0)
                    print(log.read())
                    app_log.seek(0)
                    print(app_log.read())
                    raise
                finally:
                    for process in reversed(processes):
                        if process.poll() is None:
                            process.send_signal(signal.SIGTERM)
                    for process in reversed(processes):
                        try:
                            process.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                    for process in processes:
                        if process.stdin is not None:
                            process.stdin.close()


if __name__ == "__main__":
    unittest.main()
