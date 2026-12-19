"""Sign or check a Burrow installer for the release build.

  python tools/sign_release.py sign  <version> <Burrow-Setup.exe>   # key from env BURROW_RELEASE_KEY, writes .sig
  python tools/sign_release.py check <version> <Burrow-Setup.exe>   # the .sig next to it against the key in the app
"""
import base64
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("signed", Path(__file__).resolve().parents[1] / "backend" / "burrow" / "signed.py")
signed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(signed)


def private_key(xml: str):  # noqa: ANN201
    """The private key from the XML that Windows' key-making command puts on the clipboard."""
    import re

    from cryptography.hazmat.primitives.asymmetric import rsa

    def n(tag: str) -> int:
        return int.from_bytes(base64.b64decode(re.search(rf"<{tag}>([^<]+)</{tag}>", xml).group(1)), "big")
    pub = rsa.RSAPublicNumbers(n("Exponent"), n("Modulus"))
    return rsa.RSAPrivateNumbers(n("P"), n("Q"), n("D"), n("DP"), n("DQ"), n("InverseQ"), pub).private_key()


def main() -> int:
    what, version, path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    sig = path.with_name(path.name + ".sig")
    digest = signed.file_sha256(path)
    if what == "sign":
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        key = private_key(os.environ["BURROW_RELEASE_KEY"])
        made = key.sign(signed.message(version, digest), padding.PKCS1v15(), hashes.SHA256())
        sig.write_text(base64.b64encode(made).decode() + "\n")
    if not signed.RELEASE_KEY:
        print("no release key inside the app yet: nothing to check against")
        return 1
    if not signed.good(version, digest, sig.read_text()):
        print("the signature does not match the release key inside the app")
        return 1
    print(f"signature fine for {version} {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
