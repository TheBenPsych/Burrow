import os
import pickle
import zipfile


class Evil:
    def __reduce__(self):
        return (os.system, ("echo hi",))


def test_scanner_kinds(tmp_path):
    from collections import OrderedDict

    from burrow import scanner
    from conftest import write_safetensors
    good = tmp_path / "a.safetensors"
    write_safetensors(good, {"w": None})
    assert scanner.scan(good)["ok"]
    bad_st = tmp_path / "b.safetensors"
    bad_st.write_bytes(b"MZ" + b"\0" * 16)
    assert not scanner.scan(bad_st)["ok"]
    ok_pk = tmp_path / "c.ckpt"
    ok_pk.write_bytes(pickle.dumps(OrderedDict(a=1)))
    assert scanner.scan(ok_pk)["ok"]
    evil = tmp_path / "d.ckpt"
    evil.write_bytes(pickle.dumps(Evil()))
    r = scanner.scan(evil)
    assert not r["ok"] and "system" in r["why"]
    z = tmp_path / "e.pt"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("archive/data.pkl", pickle.dumps(Evil()))
    assert not scanner.scan(z)["ok"]
    zp = tmp_path / "f.zip"
    with zipfile.ZipFile(zp, "w") as zf:
        zf.writestr("setup.exe", b"MZ")
    assert not scanner.scan(zp)["ok"]
    assert "refused" in scanner.check_download([evil])
