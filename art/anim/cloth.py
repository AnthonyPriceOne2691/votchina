"""Договор с техартом о ткани на фигуре (30.11.2026). Что кладёт в сетку аниматор, чтобы шейдер фигуры техарта
(game/art/shaders/chr_cloth.gdshader: кожа, ткани по номеру, лицо из атласа, тон болезни) положил ткань верно.
Меняет этот файл только аниматор, по согласию с техартом. Чистая математика, без bpy: берут body.py и женское тело.

1. Номер ткани — в альфе цвета вершин (COLOR_0 — RGBA): альфа = номер / 7. Материал на фигуру один, ткани в шейдере —
   массивом текстур. Цвет крашения — RGB, как прежде; ткань — множитель со средним 1, цвет не меняет.
2. TEXCOORD_0 — своя развёртка у каждой части, цилиндром вокруг её оси (части строятся кольцами):
   u — длина дуги по окружности части от шва, м (угол / 2π × обхват); шов — сзади, как у настоящей рубахи;
   v — высота вдоль оси части, м. Туловище, подол, понёва, штанины — вокруг своей оси, рукава — вокруг оси руки.
   Метры — потому что масштаб ткани ставит шейдер (плитка около 0,5 м): клетка понёвы ложится одинаково на всех.
   У грани, что легла через шов, углы с малым u берут u + обхват — экспорт удвоит только вершины шва.
   Касательные считаются по этой развёртке: они нужны Godot (ключи формы) и нормалям ткани у техарта.
3. Лицо — номер 7 на передней половине головы. TEXCOORD_0 там — прямая проекция спереди на клетку атласа
   (0,0)…(1,1): середина u = 0,5, глаза v ≈ 0,55, нос ≈ 0,42, рот ≈ 0,30 (face_uv). Номер лица — параметр экземпляра
   у окна. Шары глаз и носа остаются, пока атласа нет.
4. Волосы, бороды, усы и уборы — наши жёсткие части на кости Head (как hair_cap и beard в body.py), 100–300
   треугольников. Голову в JSON фигуры (поле head: head_center и радиусы) кладём для окна и для проверок.
5. Кто какой — описание шести человек у техарта: art/people/people.json — лицо (столбец атласа), кожа (4 тона),
   волосы (цвет, стрижка), борода и усы, убор (девушке коса и венчик, замужним повойник и платок), цвета рубахи,
   вышивки, пояса, портов, понёвы, онучей, где заплаты и потёртость. Собираем по нему.
6. Вышивка, потёртость, заплаты — цвет вершин (RGB) по месту: ворот, подол, обшлага рукавов, колени, локти.
7. Уточнения техарта 30.11, когда готовы ткани, атлас и шейдер:
   - ткань части — по человеку из people.json, функция person_fabric. Рубаха бывает linen и linen_white, порты — wool
     и linen, пояс — wool и leather; кожух снаружи — кожа, опушка — овчина. PART_FABRIC — только запасной ответ;
   - одна ткань на грань: номер не смешивается, грань берёт номер одной из вершин. На стыке частей вершины не общие;
   - касательные пишутся в GLB (export_tangents);
   - шары глаз убрать, когда подключён атлас: глаза нарисованы на их месте. Шар носа может остаться;
   - у понёвы RGB вершин — тон (#FFFFFF — как есть), раскраска — параметр экземпляра poneva 0–2, латки — цветом вершин;
   - покрывало — ткань 6, цвет из people.json blanket, развёртка в метрах;
   - волосы и бороды — номер 0, как кожа; болезнь (sick) окно ставит только на сетку тела;
   - у женской головы глаза не на v 0,551 — сказать техарту, он перерисует атлас.
"""

FABRIC = dict(skin=0, linen=1, linen_white=2, wool=3, poneva=4, leather=5, fur=6, face=7)
STEPS = 7

# ткань по части фигуры: ключи цветов body.COL и женского тела; новая часть — новая строка здесь
PART_FABRIC = {
    "skin": "skin", "nose": "skin", "eye": "skin", "hair": "skin", "beard": "skin",
    "shirt": "linen", "trim": "linen", "wrap": "linen",
    "belt": "wool", "pants": "wool", "svita": "wool",
    "strap": "leather", "shoe": "leather",
    "kozhukh": "leather", "kozhukh_trim": "fur", "hat": "wool", "hat_trim": "fur", "blanket": "fur",
    "poneva": "poneva",
    # женщина (body_woman.py) и покрывало (poses.blanket_mesh), 30.11
    "face": "face",
    "trim_dark": "linen", "wear": "linen", "patch_linen": "linen", "ubrus": "linen_white",
    "poneva_worn": "poneva", "poneva_band": "wool", "ochre": "wool", "patch": "wool", "povoi": "wool", "venchik": "wool",
    "lining": "linen", "knife": "leather", "knife_wood": "leather", "plaque": "leather", "blanket_edge": "leather",
}

# часть фигуры → поле в art/people/people.json техарта (путь от записи человека); ткань берётся оттуда, если указана
PEOPLE_PART = {
    "shirt": ("clothes", "shirt"), "trim": ("clothes", "shirt"),        # вышивка — нитью по рубахе: ткань рубахи
    "belt": ("clothes", "belt"), "pants": ("clothes", "pants"),
    "wrap": ("clothes", "onuchi"), "strap": ("clothes", "onuchi", "straps"), "shoe": ("clothes", "shoes"),
    "poneva": ("clothes", "poneva"),
    "svita": ("seasons", "svita"), "kozhukh": ("seasons", "kozhukh"), "kozhukh_trim": ("seasons", "kozhukh", "trim"),
    "hat": ("seasons", "hat", "crown"), "hat_trim": ("seasons", "hat", "trim"),
}

# покрывало спящего — овчина (мех, номер 6); ответ техарту 30.11. Рядно (лён с полосами) — летний вариант на потом
BLANKET_FABRIC = "fur"


def alpha(fabric):
    """Ткань (имя из FABRIC или номер) -> альфа цвета вершин."""
    fid = FABRIC[fabric] if isinstance(fabric, str) else int(fabric)
    if not 0 <= fid <= STEPS:
        raise ValueError(fabric)
    return fid / STEPS


def part_alpha(part):
    """Часть фигуры (ключ цвета) -> альфа. Неизвестная часть — ошибка: ткань не должна угадываться."""
    return alpha(PART_FABRIC[part])


def person_fabric(person, part):
    """Ткань части у человека — запись из списка people в people.json: поле fabric по пути PEOPLE_PART.
    Нет поля — PART_FABRIC. Волосы, борода, кожа, нос — номер 0. Покрывало — blanket_fabric."""
    node = person
    for k in PEOPLE_PART.get(part, ()):
        node = node.get(k) if isinstance(node, dict) else None
    if part in PEOPLE_PART and isinstance(node, dict) and node.get("fabric"):
        return node["fabric"]
    return PART_FABRIC[part]


def person_alpha(person, part):
    return alpha(person_fabric(person, part))


def blanket_fabric(people_json):
    """Ткань покрывала спящего — people.json blanket.fabric (овчина), иначе BLANKET_FABRIC."""
    return (people_json.get("blanket") or {}).get("fabric") or BLANKET_FABRIC


def fabric_of_alpha(a):
    """Обратно, для проверок по GLB: альфа (0…1, с округлением 16 бит) -> номер ткани."""
    return int(round(float(a) * STEPS))


def face_uv(p, head_c, head_r):
    """Прямая проекция спереди на клетку атласа (оси glTF: x — влево, y — вверх, +z — лицо):
    u = 0,5 + x / (2·rx), v = 0,5 + (y − cy) / (2·ry). У мужчины 1,70: глаза v 0,551, нос 0,43, рот 0,32."""
    return (0.5 + float(p[0]) / (2.0 * float(head_r[0])), 0.5 + (float(p[1]) - float(head_c[1])) / (2.0 * float(head_r[1])))


def ring_uv(points, axis_origin, axis, back):
    """Развёртка одного кольца части: points — вершины кольца по порядку обхода (x, y, z), axis_origin и axis — ось части
    (axis единичная), back — направление шва (назад от оси). -> (список (u, v), обхват): u — длина дуги от шва, м,
    v — высота вдоль оси от axis_origin, м. Первая точка после шва по ходу обхода — у u около 0."""
    import math

    def sub(a, b):
        return (a[0] - b[0], a[1] - b[1], a[2] - b[2])

    def dot(a, b):
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    def flat(p):                       # проекция точки на плоскость кольца
        d = sub(p, axis_origin)
        h = dot(d, axis)
        return (d[0] - h * axis[0], d[1] - h * axis[1], d[2] - h * axis[2]), h

    n = len(points)
    fl = [flat(p) for p in points]
    side = (axis[1] * back[2] - axis[2] * back[1], axis[2] * back[0] - axis[0] * back[2], axis[0] * back[1] - axis[1] * back[0])
    tau = 2 * math.pi
    ang = []
    for q, _ in fl:
        a = math.atan2(dot(q, side), dot(q, back)) % tau
        ang.append(0.0 if a > tau - 1e-7 else a)         # точка ровно у шва — ноль, а не полный обхват
    circ = sum(math.dist(points[i], points[(i + 1) % n]) for i in range(n))
    order = sorted(range(n), key=lambda i: ang[i])       # по углу от шва: годится при любом направлении обхода кольца
    u = [0.0] * n
    acc = ang[order[0]] / tau * circ                     # от самого шва, а не от первой вершины
    for k, i in enumerate(order):
        if k:
            acc += math.dist(points[order[k - 1]], points[i])
        u[i] = acc
    return [(u[i], fl[i][1]) for i in range(n)], circ


def seam_fix(face_us, circ):
    """Углы грани, легшей через шов: если разброс u больше половины обхвата, малым u прибавить обхват."""
    if max(face_us) - min(face_us) <= 0.5 * circ:
        return list(face_us)
    return [x + circ if x < 0.5 * circ else x for x in face_us]
