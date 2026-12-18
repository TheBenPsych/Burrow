"""v0.96.0 batch 17 idea 7: printed parts that fit, and a measured drawing."""
import numpy as np


def box(lo, hi, n=8):
    lo, hi = np.array(lo, float), np.array(hi, float)
    verts, tris = [], []
    for axis in range(3):
        for side in (0, 1):
            u, v = [a for a in range(3) if a != axis]
            base = len(verts)
            for i in range(n + 1):
                for j in range(n + 1):
                    p = np.zeros(3)
                    p[axis] = hi[axis] if side else lo[axis]
                    p[u] = lo[u] + (hi[u] - lo[u]) * i / n
                    p[v] = lo[v] + (hi[v] - lo[v]) * j / n
                    verts.append(p)
            out = np.zeros(3)
            out[axis] = 1 if side else -1
            for i in range(n):
                for j in range(n):
                    a, b, c, d = (base + i * (n + 1) + j, base + (i + 1) * (n + 1) + j,
                                  base + (i + 1) * (n + 1) + j + 1, base + i * (n + 1) + j + 1)
                    for t in ((a, b, c), (a, c, d)):
                        p0, p1, p2 = (verts[k] for k in t)
                        if np.dot(np.cross(p1 - p0, p2 - p0), out) < 0:
                            t = (t[0], t[2], t[1])
                        tris.append(t)
    return np.array(verts, np.float32), np.array(tris, np.int64)


def test_fit_verdicts():
    from burrow import meshkit
    a = box((0, 0, 0), (10, 10, 10))
    assert meshkit.fit_report(*a, *box((10.3, 0, 0), (20, 10, 10)))["verdict"] == "good"
    assert meshkit.fit_report(*a, *box((10.05, 0, 0), (20, 10, 10)))["verdict"] == "tight"
    over = meshkit.fit_report(*a, *box((9.6, 0, 0), (20, 10, 10)))
    assert over["verdict"] == "overlap" and 0.3 <= over["overlap_mm"] <= 0.5
    assert meshkit.fit_report(*a, *box((15, 0, 0), (20, 10, 10)))["verdict"] == "apart"


def test_measured_drawing():
    from burrow import meshkit
    svg = meshkit.drawing_svg(*box((0, 0, 0), (40, 20, 10)), "bracket")
    assert svg.startswith("<svg") and "40.0 mm" in svg and "20.0 mm" in svg and "10.0 mm" in svg and "bracket" in svg
