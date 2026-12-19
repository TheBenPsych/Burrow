"""Signed updates: an installer is only run when its signature was made with Burrow's release key."""
import base64
import importlib.util
from pathlib import Path


def _key():
    from cryptography.hazmat.primitives.asymmetric import rsa
    k = rsa.generate_private_key(65537, 2048)
    n = k.public_key().public_numbers().n
    return k, base64.b64encode(n.to_bytes((n.bit_length() + 7) // 8, "big")).decode()


def _sign(k, msg):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    return base64.b64encode(k.sign(msg, padding.PKCS1v15(), hashes.SHA256())).decode()


def _xml(k):
    """What Windows' RSACryptoServiceProvider.ToXmlString(true) gives."""
    p = k.private_numbers()

    def b(x):
        return base64.b64encode(x.to_bytes((x.bit_length() + 7) // 8, "big")).decode()
    return (f"<RSAKeyValue><Modulus>{b(p.public_numbers.n)}</Modulus><Exponent>AQAB</Exponent><P>{b(p.p)}</P>"
            f"<Q>{b(p.q)}</Q><DP>{b(p.dmp1)}</DP><DQ>{b(p.dmq1)}</DQ><InverseQ>{b(p.iqmp)}</InverseQ><D>{b(p.d)}</D>"
            "</RSAKeyValue>")


def test_good_and_bad_signatures(tmp_path, monkeypatch):
    from burrow import signed
    k, pub = _key()
    monkeypatch.setattr(signed, "RELEASE_KEY", pub)
    f = tmp_path / "Burrow-Setup.exe"
    f.write_bytes(b"installer bytes")
    digest = signed.file_sha256(f)
    sig = _sign(k, signed.message("9.9.9", digest))
    assert signed.good("9.9.9", digest, sig)
    assert not signed.good("9.9.8", digest, sig)  # a signature for another version
    assert not signed.good("9.9.9", digest, "not base64!")
    assert not signed.good("9.9.9", digest, sig, _key()[1])  # made with some other key
    assert signed.check(f, "9.9.9", sig) == ""
    f.write_bytes(b"swapped installer")
    assert "doesn't match" in signed.check(f, "9.9.9", sig)


def test_no_signature_follows_required(tmp_path, monkeypatch):
    from burrow import signed
    f = tmp_path / "Burrow-Setup.exe"
    f.write_bytes(b"x")
    monkeypatch.setattr(signed, "RELEASE_KEY", _key()[1])
    monkeypatch.setattr(signed, "REQUIRED", False)
    assert signed.check(f, "1.0.0", None) == ""
    monkeypatch.setattr(signed, "REQUIRED", True)
    assert "no signature" in signed.check(f, "1.0.0", "")
    monkeypatch.setattr(signed, "RELEASE_KEY", "")
    assert "no signature" in signed.check(f, "1.0.0", "")
    monkeypatch.setattr(signed, "REQUIRED", False)
    assert signed.check(f, "1.0.0", "anything") == ""  # no key in the build yet: nothing to check against


def test_release_tool_signs_with_the_windows_key(tmp_path, monkeypatch):
    from burrow import signed
    tool = Path(__file__).resolve().parents[2] / "tools" / "sign_release.py"
    spec = importlib.util.spec_from_file_location("sign_release", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    k, pub = _key()
    f = tmp_path / "Burrow-Setup.exe"
    f.write_bytes(b"installer bytes")
    monkeypatch.setattr(mod.signed, "RELEASE_KEY", pub)
    monkeypatch.setenv("BURROW_RELEASE_KEY", _xml(k))
    monkeypatch.setattr("sys.argv", ["sign_release.py", "sign", "9.9.9", str(f)])
    assert mod.main() == 0
    assert signed.good("9.9.9", signed.file_sha256(f), (tmp_path / "Burrow-Setup.exe.sig").read_text(), pub)
    monkeypatch.setattr("sys.argv", ["sign_release.py", "check", "9.9.8", str(f)])
    assert mod.main() == 1
