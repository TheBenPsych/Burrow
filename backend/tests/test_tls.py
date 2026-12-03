"""v0.16.0: the secure (https) address for phones."""
import asyncio
import ssl

import pytest
from fastapi.testclient import TestClient

from conftest import docker_only


@pytest.fixture(scope="module")
def client(_env):
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_home_addresses_only():
    from burrow import tls
    assert tls.home_address("192.168.1.23:7700") == "192.168.1.23"
    assert tls.home_address("10.0.0.5") == "10.0.0.5"
    assert tls.home_address("bens-pc.local:7700") == "bens-pc.local"
    for bad in ("8.8.8.8", "example.com", "[::1]:7700", "bens-pc", "", "172.32.0.1"):
        assert tls.home_address(bad) is None


@docker_only
def test_certificate_is_limited_to_home_addresses(client):
    from cryptography import x509
    from burrow import tls
    client.get("/api/health", headers={"Host": "192.168.1.23:7700"})  # the phone's visit is noted
    assert "192.168.1.23" in tls.hosts()
    tls.ensure()
    f = tls._files()
    ca = x509.load_pem_x509_certificate(f["ca"].read_bytes())
    nc = ca.extensions.get_extension_for_class(x509.NameConstraints)
    assert nc.critical and nc.value.permitted_subtrees
    cert = x509.load_pem_x509_certificate(f["cert"].read_bytes())
    ips = [str(i) for i in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)]
    assert "192.168.1.23" in ips and "127.0.0.1" in ips
    assert (cert.not_valid_after_utc - cert.not_valid_before_utc).days <= 825
    oct_mode = oct(f["ca_key"].stat().st_mode)[-3:]
    assert oct_mode == "600"
    r = client.get("/api/tls/burrow-home.crt")
    assert r.status_code == 200 and r.headers["content-type"] == "application/x-x509-ca-cert"
    st = client.get("/api/tls").json()
    assert st["running"] is False and st["fingerprint"].count(":") == 7


def test_front_door_passes_traffic(_env, monkeypatch):
    from burrow import tls

    async def go():
        async def inner(r, w):
            await r.readuntil(b"\r\n\r\n")
            w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello")
            await w.drain()
            w.close()
        srv = await asyncio.start_server(inner, "127.0.0.1", 0)
        monkeypatch.setattr(tls, "INNER_PORT", srv.sockets[0].getsockname()[1])
        monkeypatch.setattr(tls, "PORT", 0)
        await tls.front.start()
        assert tls.front.running(), tls.front.error
        port = tls.front.server.sockets[0].getsockname()[1]
        ctx = ssl.create_default_context(cafile=str(tls._files()["ca"]))
        r, w = await asyncio.open_connection("127.0.0.1", port, ssl=ctx, server_hostname="127.0.0.1")
        w.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        await w.drain()
        body = await r.read()
        w.close()
        await tls.front.stop()
        srv.close()
        return body

    assert asyncio.run(go()).endswith(b"hello")
