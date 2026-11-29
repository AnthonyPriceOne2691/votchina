"""Читатель готового GLB для проверок аниматора: узлы, кожа, сетки, клипы — без Blender, только numpy.

Проверки идут по самому файлу, который возьмёт Godot, а не по данным скрипта: если экспорт что-то повернул или
потерял, это видно здесь. Кватернионы glTF — (x, y, z, w).
"""
import json
import struct

import numpy as np

_CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class GLB:
    def __init__(self, path):
        with open(path, "rb") as fh:
            data = fh.read()
        self.bytes = len(data)
        clen = struct.unpack("<I", data[12:16])[0]
        self.js = json.loads(data[20:20 + clen])
        off = 20 + clen
        blen = struct.unpack("<I", data[off:off + 4])[0]
        self.bin = data[off + 8:off + 8 + blen]

    def acc(self, i):
        a = self.js["accessors"][i]
        bv = self.js["bufferViews"][a["bufferView"]]
        dt = np.dtype(_CT[a["componentType"]])
        nc = _NC[a["type"]]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0) or dt.itemsize * nc
        n = a["count"]
        raw = np.frombuffer(self.bin, dtype=np.uint8, count=stride * (n - 1) + dt.itemsize * nc, offset=start)
        rows = np.lib.stride_tricks.as_strided(raw, shape=(n, dt.itemsize * nc), strides=(stride, 1))
        out = np.frombuffer(rows.copy().tobytes(), dtype=dt).reshape(n, nc)
        if a.get("normalized"):
            out = out.astype(np.float64) / np.iinfo(dt).max
        return out.astype(np.float64) if dt == np.float32 else out

    # ------------------------------------------------ узлы
    def node_trs(self, i):
        n = self.js["nodes"][i]
        t = np.array(n.get("translation", [0, 0, 0]), float)
        r = np.array(n.get("rotation", [0, 0, 0, 1]), float)
        s = np.array(n.get("scale", [1, 1, 1]), float)
        if "matrix" in n:
            m = np.array(n["matrix"], float).reshape(4, 4).T
            t = m[:3, 3]
            s = np.linalg.norm(m[:3, :3], axis=0)
            r = mat_to_quat(m[:3, :3] / s)
        return t, r, s

    def parents(self):
        par = {}
        for i, n in enumerate(self.js["nodes"]):
            for c in n.get("children", []):
                par[c] = i
        return par

    def names(self):
        return [n.get("name", "") for n in self.js["nodes"]]

    # ------------------------------------------------ клипы
    def animations(self):
        """{имя: {узел: {'translation'|'rotation'|'scale': (times, values)}}}"""
        out = {}
        for a in self.js.get("animations", []):
            ch = {}
            for c in a["channels"]:
                s = a["samplers"][c["sampler"]]
                tm = self.acc(s["input"])[:, 0]
                vals = self.acc(s["output"])
                ch.setdefault(c["target"]["node"], {})[c["target"]["path"]] = (tm, vals, s.get("interpolation", "LINEAR"))
            out[a["name"]] = ch
        return out


def quat_to_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_to_quat(m):
    tr = m[0, 0] + m[1, 1] + m[2, 2]
    if tr > 0:
        s = np.sqrt(tr + 1.0) * 2
        return np.array([(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s])
    i = int(np.argmax([m[0, 0], m[1, 1], m[2, 2]]))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = np.sqrt(1.0 + m[i, i] - m[j, j] - m[k, k]) * 2
    q = np.zeros(4)
    q[i] = 0.25 * s
    q[j] = (m[j, i] + m[i, j]) / s
    q[k] = (m[k, i] + m[i, k]) / s
    q[3] = (m[k, j] - m[j, k]) / s
    return q


def trs_mat(t, r, s):
    m = np.eye(4)
    m[:3, :3] = quat_to_mat(r) * s
    m[:3, 3] = t
    return m


def sample(times, vals, t, interp="LINEAR", quat=False):
    """Значение дорожки в момент t (линейно; кватернионы — nlerp с нормировкой, как при плотных ключах)."""
    if t <= times[0]:
        return vals[0]
    if t >= times[-1]:
        return vals[-1]
    j = int(np.searchsorted(times, t)) - 1
    if interp == "STEP":
        return vals[j]
    a = (t - times[j]) / (times[j + 1] - times[j])
    v0, v1 = vals[j], vals[j + 1]
    if quat:
        if np.dot(v0, v1) < 0:
            v1 = -v1
        v = v0 * (1 - a) + v1 * a
        return v / np.linalg.norm(v)
    return v0 * (1 - a) + v1 * a


def world_mats(g, anim=None, t=0.0):
    """Мировые матрицы всех узлов: исходные TRS, поверх — значения клипа в момент t."""
    nodes = g.js["nodes"]
    par = g.parents()
    local = []
    for i in range(len(nodes)):
        tr, rq, sc = g.node_trs(i)
        if anim and i in anim:
            ch = anim[i]
            if "translation" in ch:
                tr = sample(ch["translation"][0], ch["translation"][1], t, ch["translation"][2])
            if "rotation" in ch:
                rq = sample(ch["rotation"][0], ch["rotation"][1], t, ch["rotation"][2], quat=True)
            if "scale" in ch:
                sc = sample(ch["scale"][0], ch["scale"][1], t, ch["scale"][2])
        local.append(trs_mat(tr, rq, sc))
    W = [None] * len(nodes)

    def w(i):
        if W[i] is None:
            W[i] = local[i] if i not in par else w(par[i]) @ local[i]
        return W[i]

    for i in range(len(nodes)):
        w(i)
    return W


def skinned_positions(g, mesh_node, W, prim_index=0):
    """Положения вершин сетки с кожей при мировых матрицах W (линейное смешивание, как в Godot)."""
    node = g.js["nodes"][mesh_node]
    skin = g.js["skins"][node["skin"]]
    joints = skin["joints"]
    ibm = g.acc(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    pr = g.js["meshes"][node["mesh"]]["primitives"][prim_index]
    P = g.acc(pr["attributes"]["POSITION"])
    J = g.acc(pr["attributes"]["JOINTS_0"]).astype(int)
    Wt = g.acc(pr["attributes"]["WEIGHTS_0"])
    S = np.stack([W[joints[k]] @ ibm[k] for k in range(len(joints))])     # (n_joints, 4, 4)
    Ph = np.concatenate([P, np.ones((len(P), 1))], 1)
    out = np.zeros((len(P), 3))
    for c in range(4):
        M = S[J[:, c]]                                                       # (n, 4, 4)
        out += Wt[:, c:c + 1] * np.einsum("nij,nj->ni", M, Ph)[:, :3]
    return out, P, J, Wt


def mesh_data(g, mesh_node, prim_index=0):
    """Исходные данные сетки: положения, нормали, цвета (линейные 0..1), треугольники."""
    node = g.js["nodes"][mesh_node]
    pr = g.js["meshes"][node["mesh"]]["primitives"][prim_index]
    at = pr["attributes"]
    out = dict(P=g.acc(at["POSITION"]), N=g.acc(at["NORMAL"]) if "NORMAL" in at else None,
               tri=g.acc(pr["indices"]).reshape(-1, 3).astype(int))
    if "COLOR_0" in at:
        c = g.acc(at["COLOR_0"])
        out["C"] = c[:, :3].astype(np.float64)
    return out
