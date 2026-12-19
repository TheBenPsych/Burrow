"""Signed updates: an installer is only run when its signature was made with Burrow's release key."""
import base64


def _key():
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.generate()
    pub = base64.b64encode(k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)).decode()
    return k, pub


def test_good_and_bad_signatures(tmp_path, monkeypatch):
    from burrow import signed
    k, pub = _key()
    monkeypatch.setattr(signed, "RELEASE_KEY", pub)
    f = tmp_path / "Burrow-Setup.exe"
    f.write_bytes(b"installer bytes")
    digest = signed.file_sha256(f)
    sig = base64.b64encode(k.sign(signed.message("9.9.9", digest))).decode()
    assert signed.good("9.9.9", digest, sig, pub)
    assert not signed.good("9.9.8", digest, sig, pub)  # a signature for another version
    assert not signed.good("9.9.9", digest, "not base64!", pub)
    assert not signed.good("9.9.9", digest, sig, _key()[1])  # made with some other key
    assert signed.check(f, "9.9.9", sig) == ""
    f.write_bytes(b"swapped installer")
    assert "doesn't match" in signed.check(f, "9.9.9", sig)


def test_no_signature_follows_required(tmp_path, monkeypatch):
    from burrow import signed
    f = tmp_path / "Burrow-Setup.exe"
    f.write_bytes(b"x")
    monkeypatch.setattr(signed, "REQUIRED", False)
    assert signed.check(f, "1.0.0", None) == ""
    monkeypatch.setattr(signed, "REQUIRED", True)
    assert "no signature" in signed.check(f, "1.0.0", "")


def test_the_real_key_is_a_valid_public_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    from burrow import signed
    Ed25519PublicKey.from_public_bytes(base64.b64decode(signed.RELEASE_KEY))
