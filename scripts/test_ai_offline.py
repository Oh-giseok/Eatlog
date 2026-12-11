"""Run AI regression tests with an isolated PostgreSQL database and offline model transports."""
import ipaddress
import os
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

import httpx
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps/api/src"))
sys.path.insert(0, str(ROOT / "tests"))


def main():
    dsn = os.environ.get("EATLOG_TEST_DATABASE_URL", "")
    config = conninfo_to_dict(dsn)
    if not config.get("dbname", "").endswith("_test"):
        raise SystemExit("Set EATLOG_TEST_DATABASE_URL to an isolated PostgreSQL test database.")
    os.environ["DATABASE_URL"] = dsn
    os.environ["OPENAI_API_KEY"] = "offline-fixture"
    host = config.get("hostaddr") or config.get("host") or "localhost"
    port = int(config.get("port") or 5432)
    database_ips = {addr[4][0] for addr in socket.getaddrinfo(host, port)}
    connect = socket.socket.connect
    handle = httpx.MockTransport.handle_request
    actual_transport = httpx.HTTPTransport.handle_request
    mock_calls = 0

    def local_connect(sock, address):
        if isinstance(address, tuple):
            ip = ipaddress.ip_address(address[0])
            if not ip.is_loopback and not (str(ip) in database_ips and address[1] == port):
                raise AssertionError("Unexpected network connection in offline AI suite")
        return connect(sock, address)

    def local_http(transport, request):
        if request.url.host not in ("localhost", "127.0.0.1", "::1"):
            raise AssertionError("External HTTP transport in offline AI suite")
        return actual_transport(transport, request)

    def count_mock(transport, request):
        nonlocal mock_calls
        if request.url.host == "api.openai.com":
            mock_calls += 1
        return handle(transport, request)

    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test_ai*.py")
    with patch.object(socket.socket, "connect", local_connect), patch.object(
        httpx.HTTPTransport, "handle_request", local_http
    ), patch.object(httpx.MockTransport, "handle_request", count_mock):
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    print(f"Offline AI tests: {result.testsRun}; Responses MockTransport requests: {mock_calls}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
