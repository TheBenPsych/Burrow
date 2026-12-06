"""A secure (https) address for your phone (v0.16.0).

Phone access normally uses plain http on your home Wi-Fi. That works, but phones treat it as "not secure": the
microphone (voice typing), "Add to Home Screen" as a real app and copying to the clipboard are blocked, and anyone
on the same Wi-Fi could read what goes back and forth.

When phone access is on, Burrow also answers on https://<your PC's address>:7443. It makes its own small
certificate authority ("Burrow home certificate") the first time, kept only on this PC (never in backups). You
install that certificate on your phone once, and from then on the phone trusts Burrow's https address.

Safety: the certificate authority is limited (X.509 "name constraints") to home-network addresses (192.168.x.x,
10.x.x.x, 172.16-31.x.x, localhost and .local/.lan/.home.arpa names). Even if someone stole it, it can't be used to
pretend to be a real website such as your bank.

How it works: a small TLS front door on port 7443 that passes the decrypted traffic to Burrow on port 7700 inside the
container. Burrow notes which address your phone used (from plain-http visits), and puts it in the certificate.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import hashlib
import ipaddress
import json
import os
import socket
import ssl
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from . import config, db

router = APIRouter()

TLS_DIR = config.DATA_DIR / "tls"
PORT = int(os.environ.get("BURROW_HTTPS_PORT", "7443"))
INNER_PORT = int(os.environ.get("BURROW_PORT", "7700"))
MAX_HOSTS = 8
CERT_DAYS = 800  # phones refuse server certificates that last longer than 825 days
RENEW_DAYS = 30
PRIVATE_NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")]
HOME_DNS = ("localhost", "local", "lan", "home.arpa", "internal")  # what the authority may vouch for

_hosts_seen: set[str] = set()


def _files() -> dict[str, Any]:
    return {k: TLS_DIR / f"{k}.pem" for k in ("ca_key", "ca", "key", "cert")}


def _write(path: Any, data: bytes) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.chmod(tmp, 0o600)
    tmp.replace(path)


# ---------- which addresses the certificate covers ----------

def home_address(name: str) -> str | None:
    """The bare address if `name` (a Host header) is a home-network address the certificate can cover, else None."""
    name = (name or "").strip().lower()
    if name.startswith("["):
        return None  # IPv6: phones on home Wi-Fi use the IPv4 address
    name = name.rsplit(":", 1)[0].rstrip(".")
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        if name == "localhost" or any(name.endswith("." + s) for s in HOME_DNS):
            return name
        return None
    return name if ip.version == 4 and any(ip in n for n in PRIVATE_NETS) else None


def hosts() -> list[str]:
    v = db.get_setting("tls_hosts", []) or []
    return [h for h in v if isinstance(h, str) and home_address(h)]


def note_host(host_header: str | None) -> None:
    """Called for each request: remember a new home address your phone used, and refresh the certificate."""
    if not host_header or host_header in _hosts_seen:
        return
    _hosts_seen.add(host_header)
    addr = home_address(host_header)
    if not addr or addr in ("localhost", "127.0.0.1") or addr in hosts():
        return
    db.set_setting("tls_hosts", (hosts() + [addr])[-MAX_HOSTS:])
    if front.running():
        with contextlib.suppress(Exception):
            ensure(force_cert=True)
            front.reload()


# ---------- the certificates ----------

def ensure(force_cert: bool = False) -> None:
    """Make the authority once, and a server certificate for the current addresses (again when they change)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    TLS_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(TLS_DIR, 0o700)
    f = _files()
    now = dt.datetime.now(dt.timezone.utc)
    pem = serialization.Encoding.PEM
    if not f["ca_key"].exists() or not f["ca"].exists():
        ca_key = ec.generate_private_key(ec.SECP256R1())
        who = socket.gethostname()[:30] or "PC"
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Burrow home certificate ({who})"),
                          x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Burrow (on your own PC)")])
        permitted: list[x509.GeneralName] = [x509.IPAddress(n) for n in PRIVATE_NETS]
        permitted += [x509.DNSName(d) for d in HOME_DNS]
        ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(ca_key.public_key())
              .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(hours=1))
              .not_valid_after(now + dt.timedelta(days=3650))
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
              .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                           data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                           crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
              .add_extension(x509.NameConstraints(permitted_subtrees=permitted, excluded_subtrees=None), critical=True)
              .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
              .sign(ca_key, hashes.SHA256()))
        _write(f["ca_key"], ca_key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        _write(f["ca"], ca.public_bytes(pem))
        force_cert = True
    ca_key = serialization.load_pem_private_key(f["ca_key"].read_bytes(), None)
    ca = x509.load_pem_x509_certificate(f["ca"].read_bytes())
    want = sorted({"localhost", "127.0.0.1", *hosts()})
    if not force_cert and f["cert"].exists() and f["key"].exists():
        old = x509.load_pem_x509_certificate(f["cert"].read_bytes())
        have = json.loads((TLS_DIR / "names.json").read_text()) if (TLS_DIR / "names.json").exists() else []
        if have == want and old.not_valid_after_utc - now > dt.timedelta(days=RENEW_DAYS):
            return
    key = ec.generate_private_key(ec.SECP256R1())
    alt: list[x509.GeneralName] = []
    for h in want:
        try:
            alt.append(x509.IPAddress(ipaddress.ip_address(h)))
        except ValueError:
            alt.append(x509.DNSName(h))
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Burrow")]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(hours=1)).not_valid_after(now + dt.timedelta(days=CERT_DAYS))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    _write(f["key"], key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    _write(f["cert"], cert.public_bytes(pem) + ca.public_bytes(pem))  # the chain: server, then authority
    (TLS_DIR / "names.json").write_text(json.dumps(want))


def ca_der() -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    return x509.load_pem_x509_certificate(_files()["ca"].read_bytes()).public_bytes(serialization.Encoding.DER)


def fingerprint() -> str:
    """The authority's SHA-256 fingerprint, the way phones show it (AB:CD:…), first 8 bytes."""
    if not _files()["ca"].exists():
        return ""
    h = hashlib.sha256(ca_der()).hexdigest().upper()
    return ":".join(h[i:i + 2] for i in range(0, 16, 2))


# ---------- the https front door ----------

class Front:
    def __init__(self) -> None:
        self.server: asyncio.base_events.Server | None = None
        self.ctx: ssl.SSLContext | None = None
        self.error = ""

    def running(self) -> bool:
        return self.server is not None and self.server.is_serving()

    def reload(self) -> None:
        if self.ctx:  # new connections use the new certificate
            f = _files()
            self.ctx.load_cert_chain(f["cert"], f["key"])

    async def start(self) -> None:
        if self.running():
            return
        try:
            await asyncio.to_thread(ensure)
            ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            f = _files()
            ctx.load_cert_chain(f["cert"], f["key"])
            self.ctx = ctx
            self.server = await asyncio.start_server(self._handle, "0.0.0.0", PORT, ssl=ctx)
            self.error = ""
        except Exception as e:  # noqa: BLE001 - plain http keeps working; Settings shows the reason
            self.error = f"{e.__class__.__name__}: {e}"
            self.server = None

    async def stop(self) -> None:
        if self.server:
            self.server.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.server.wait_closed(), 3)
        self.server = None

    async def _handle(self, cr: asyncio.StreamReader, cw: asyncio.StreamWriter) -> None:
        try:
            ur, uw = await asyncio.open_connection("127.0.0.1", int(os.environ.get("BURROW_PORT") or INNER_PORT))
        except OSError:
            cw.close()
            return

        async def pipe(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            try:
                while data := await r.read(65536):
                    w.write(data)
                    await w.drain()
            except (OSError, ssl.SSLError, asyncio.IncompleteReadError):
                pass
            finally:
                with contextlib.suppress(Exception):
                    w.close()

        await asyncio.gather(pipe(cr, uw), pipe(ur, cw))


front = Front()


async def on_start() -> None:
    from . import phone
    if phone.wanted() or os.environ.get("BURROW_HTTPS") == "always":
        await front.start()


# ---------- API ----------

@router.get("/api/tls")
def get_status() -> dict[str, Any]:
    return {"running": front.running(), "port": PORT, "hosts": hosts(), "fingerprint": fingerprint(),
            "error": front.error}


@router.get("/api/tls/burrow-home.crt")
def download_ca() -> Response:
    if not _files()["ca"].exists():
        ensure()
    return Response(ca_der(), media_type="application/x-x509-ca-cert",
                    headers={"Content-Disposition": 'attachment; filename="burrow-home.crt"'})


@router.post("/api/tls/renew")
async def renew() -> dict[str, Any]:
    """Make a fresh server certificate (the authority stays, so the phone doesn't need a new install)."""
    try:
        await asyncio.to_thread(ensure, True)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"Couldn't make a new certificate: {e}") from e
    front.reload()
    return get_status()
