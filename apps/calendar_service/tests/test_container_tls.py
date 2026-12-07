import datetime
import ipaddress
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


class ContainerTlsTest(unittest.TestCase):
    def test_container_command_serves_https_and_requires_certificate(self):
        dockerfile = Path(__file__).resolve().parents[1] / "Dockerfile"
        command = next(
            json.loads(line[4:])
            for line in dockerfile.read_text().splitlines()
            if line.startswith("CMD ")
        )
        self.assertEqual(command[0], "uvicorn")
        self.assertIn("--ssl-certfile", command)
        self.assertIn("--ssl-keyfile", command)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
            now = datetime.datetime.now(datetime.UTC)
            certificate = (
                x509.CertificateBuilder()
                .subject_name(name)
                .issuer_name(name)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=1))
                .not_valid_after(now + datetime.timedelta(days=1))
                .add_extension(
                    x509.SubjectAlternativeName(
                        [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
                    ),
                    critical=False,
                )
                .sign(key, hashes.SHA256())
            )
            certfile, keyfile = root / "tls.crt", root / "tls.key"
            certfile.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
            keyfile.write_bytes(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]

            args = [sys.executable, "-m", *command]
            for flag, value in (
                ("--host", "127.0.0.1"),
                ("--port", str(port)),
                ("--ssl-certfile", str(certfile)),
                ("--ssl-keyfile", str(keyfile)),
            ):
                args[args.index(flag) + 1] = value
            env = {
                key: value for key, value in os.environ.items() if not key.startswith("CALENDAR_")
            }
            env.update(
                {
                    "CALENDAR_AUTH_ENABLED": "false",
                    "CALENDAR_DB_BACKEND": "sqlite",
                    "CALENDAR_DB_NAME": str(root / "calendar.db"),
                    "CALENDAR_AUTO_CREATE_SCHEMA": "true",
                }
            )
            app_src = str(dockerfile.parent / "src")
            env["PYTHONPATH"] = os.pathsep.join(filter(None, [app_src, env.get("PYTHONPATH")]))

            missing = args.copy()
            missing[missing.index("--ssl-keyfile") + 1] = str(root / "missing.key")
            result = subprocess.run(missing, cwd=root, env=env, capture_output=True, timeout=90)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"FileNotFoundError", result.stderr)

            with (root / "server.log").open("w+") as log:
                process = subprocess.Popen(args, cwd=root, env=env, stdout=log, stderr=log)
                try:
                    self._check_https(process, port, certfile, log)
                finally:
                    process.terminate()
                    process.wait(timeout=10)

    def _check_https(self, process, port, certfile, log):
        with httpx.Client(
            verify=ssl.create_default_context(cafile=str(certfile)),
            trust_env=False,
            timeout=1,
        ) as client:
            deadline = time.monotonic() + 90
            while True:
                try:
                    response = client.get(f"https://127.0.0.1:{port}/health")
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    if process.poll() is not None or time.monotonic() >= deadline:
                        log.seek(0)
                        self.fail(f"HTTPS server did not start: {log.read()}")
                    time.sleep(0.1)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "ok"})
            with self.assertRaises(httpx.TransportError):
                client.get(f"http://127.0.0.1:{port}/health")
