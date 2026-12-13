"""Etape 5 (publication web) : version compacte de la zone pour un hebergement
limite (512 fichiers, 256 Mo).

    python p7_paquets.py <web_source> <web_sortie> [zone]

  - g_<I>_<J>.json : 16 morceaux (carre de 1 km), geometrie compacte
                     (entiers 16 bits, gzip, base64) + textures BD (data URI)
  - t_<I>_<J>.jpg  : mosaique HD 2 x 2 morceaux, seulement pour les morceaux batis
  - a_<n>.json     : vue d'ensemble compacte + images 512

Format binaire d'un morceau (petit-boutiste), apres gunzip :
  Int16  terrain[nT*nT]        hauteur (cm) relative a oy
  Int16  toits[nR*3]           position (2 cm) relative a (ox, oy, oz)
  Int16  murs[nM*3]            idem
  Int16  murs_uv[nM*2]         u*256, h*100
  Uint16 murs_info[nM*2]       haut*100, style*2+uni
  Uint8  murs_teinte[nM*4]
"""
import base64, glob, gzip, io, json, math, os, struct, sys
import numpy as np
from PIL import Image

src, dst, zone = sys.argv[1], sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else 'commune')
S = os.path.join(src, 'data', zone)
D = os.path.join(dst, 'data', zone)
os.makedirs(os.path.join(D, 'paquets'), exist_ok=True)
index = json.load(open(os.path.join(S, 'index.json'), encoding='utf-8'))
Q = 0.02   # pas de quantification des positions (m)


def gltf_obj(path):
    if path.endswith('.json'):
        return json.load(open(path))
    b = open(path, 'rb').read()
    jl = struct.unpack('<I', b[12:16])[0]
    j = json.loads(b[20:20 + jl])
    bl = struct.unpack('<I', b[20 + jl:24 + jl])[0]
    j['_bin'] = b[28 + jl:28 + jl + bl]
    return j


def attrs(g):
    buf = g.get('_bin') or base64.b64decode(g['buffers'][0]['uri'].split(',', 1)[1])
    out = {}
    dt = {5126: np.float32, 5121: np.uint8, 5123: np.uint16, 5125: np.uint32}
    nc = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}
    for m in g['meshes']:
        p = m['primitives'][0]
        d = {}
        for k, i in list(p['attributes'].items()) + [('INDICES', p['indices'])]:
            a = g['accessors'][i]; bv = g['bufferViews'][a['bufferView']]
            d[k] = np.frombuffer(buf, dt[a['componentType']], a['count'] * nc[a['type']], bv['byteOffset']).reshape(a['count'], -1)
        out[m['name']] = d
    return out


def b64gz(raw):
    return base64.b64encode(gzip.compress(raw, 9)).decode()


def data_uri(path):
    return 'data:image/jpeg;base64,' + base64.b64encode(open(path, 'rb').read()).decode()


def fichier(dossier, f):
    base = os.path.join(S, dossier, os.path.splitext(f)[0])
    for ext in ('.json', '.glb'):
        if os.path.exists(base + ext):
            return base + ext
    raise FileNotFoundError(base)


def compacter_morceau(m):
    A = attrs(gltf_obj(fichier('morceaux', m['f'])))
    x0, ymin, z0, x1, ymax, z1 = m['b']
    ox, oy, oz = x0, math.floor(ymin), z0
    T = A['terrain']['POSITION']
    nT = int(round(math.sqrt(len(T))))
    th = np.round((T[:, 1] - oy) * 100).astype(np.int16)
    def qpos(P):
        q = np.round((P - np.array([ox, oy, oz], np.float32)) / Q)
        assert np.abs(q).max() < 32767, 'depassement'
        return q.astype(np.int16)
    R = qpos(A['toits']['POSITION']) if 'toits' in A else np.zeros((0, 3), np.int16)
    if 'murs' in A:
        W = A['murs']
        M = qpos(W['POSITION'])
        uv = np.stack([np.round(W['_FACUV'][:, 0] * 256), np.round(W['_FACUV'][:, 1] * 100)], -1)
        uv = np.clip(uv, -32767, 32767).astype(np.int16)
        info = np.stack([np.clip(np.round(W['_FACINFO'][:, 0] * 100), 0, 65535),
                         W['_FACINFO'][:, 1] * 2 + (W['_FACINFO'][:, 2] > 0.5)], -1).astype(np.uint16)
        te = W['_TEINTE'].astype(np.uint8)
    else:
        M = np.zeros((0, 3), np.int16); uv = np.zeros((0, 2), np.int16)
        info = np.zeros((0, 2), np.uint16); te = np.zeros((0, 4), np.uint8)
    raw = th.tobytes() + R.tobytes() + M.tobytes() + uv.tobytes() + info.tobytes() + te.tobytes()
    return {'o': [ox, oy, oz], 'nT': nT, 'nR': len(R), 'nM': len(M), 'q': Q, 'd': b64gz(raw)}


# --- geometrie par carre de 1 km
paquets = {}
for m in index['morceaux']:
    paquets.setdefault((math.floor(m['i'] / 4), math.floor(m['j'] / 4)), []).append(m)
taille_g = 0
for (I, J), liste in paquets.items():
    nom = f'g_{I}_{J}.json'
    contenu = {'morceaux': {}, 'bd': {}}
    for m in liste:
        k = f"{m['i']}_{m['j']}"
        contenu['morceaux'][k] = compacter_morceau(m)
        contenu['bd'][k] = data_uri(os.path.join(S, 'morceaux', os.path.splitext(m['f'])[0] + '_bd.jpg'))
        m['paquet'] = nom
        m.pop('hd', None)
    with open(os.path.join(D, 'paquets', nom), 'w') as f:
        json.dump(contenu, f, separators=(',', ':'))
    taille_g += os.path.getsize(os.path.join(D, 'paquets', nom))
print(len(paquets), 'paquets de geometrie,', round(taille_g / 2**20, 1), 'Mo')

# --- mosaiques HD, seulement pour les morceaux batis
CASE = int(os.environ.get('D3D_CASE', '2048'))
SEUIL = int(os.environ.get('D3D_SEUIL_BAT', '4'))
QUAL = int(os.environ.get('D3D_QUALITE', '72'))
groupes = {}
for m in index['morceaux']:
    if m.get('nbat', 0) >= SEUIL:
        groupes.setdefault((math.floor(m['i'] / 2), math.floor(m['j'] / 2)), []).append(m)
taille_t = 0
for (I, J), liste in groupes.items():
    atlas = Image.new('RGB', (2 * CASE, 2 * CASE), (128, 128, 128))
    nom = f't_{I}_{J}.jpg'
    for m in liste:
        sx, sy = m['i'] - 2 * I, 1 - (m['j'] - 2 * J)
        im = Image.open(os.path.join(S, 'morceaux', os.path.splitext(m['f'])[0] + '_hd.jpg')).convert('RGB')
        if im.size != (CASE, CASE):
            im = im.resize((CASE, CASE), Image.LANCZOS)
        atlas.paste(im, (sx * CASE, sy * CASE))
        m['hd'] = [nom, sx, sy]
    p = os.path.join(D, 'paquets', nom)
    atlas.save(p, 'JPEG', quality=QUAL, optimize=True, progressive=True)
    taille_t += os.path.getsize(p)
print(len(groupes), 'mosaiques HD,', round(taille_t / 2**20, 1), 'Mo')

# --- vue d'ensemble compacte
ap = index.get('apercu', [])
taille_a = 0
if ap:
    ap_sorted = sorted(ap, key=lambda a: (a['b'][2], a['b'][0]))
    n = 0
    for k0 in range(0, len(ap_sorted), 40):
        nom = f'a_{n}.json'
        contenu = {}
        for a in ap_sorted[k0:k0 + 40]:
            A = attrs(gltf_obj(fichier('apercu', a['f'])))
            T = A['terrain']['POSITION']
            nT = int(round(math.sqrt(len(T))))
            x0, ymin, z0, x1, ymax, z1 = a['b']
            ox, oy, oz = x0, math.floor(ymin), z0
            th = np.round((T[:, 1] - oy) * 100).astype(np.int16)
            bats = {}
            for nm, d in A.items():
                if nm.startswith('bat_'):
                    P = np.round((d['POSITION'] - np.array([ox, oy, oz], np.float32)) / 0.05).astype(np.int16)
                    bats[nm[4:]] = b64gz(P.tobytes() + d['COLOR_0'][:, :3].astype(np.uint8).tobytes())
            img = os.path.join(S, 'apercu', a['img']) if a.get('img') else None
            contenu[os.path.splitext(a['f'])[0]] = {'o': [ox, oy, oz], 'nT': nT, 't': b64gz(th.tobytes()),
                                                    'bat': bats, 'img': data_uri(img) if img else None}
            a['paquet'] = nom
        p = os.path.join(D, 'paquets', nom)
        with open(p, 'w') as f:
            json.dump(contenu, f, separators=(',', ':'))
        taille_a += os.path.getsize(p)
        n += 1
    print(n, "paquets de vue d'ensemble,", round(taille_a / 2**20, 1), 'Mo')

index['paquets'] = 2
for nom in ('arbres.json', 'lieux.json', 'mobilier.json'):
    if os.path.exists(os.path.join(S, nom)):
        with open(os.path.join(S, nom), 'rb') as fi, open(os.path.join(D, nom), 'wb') as fo:
            fo.write(fi.read())
with open(os.path.join(D, 'index.json'), 'w', encoding='utf-8') as f:
    json.dump(index, f, ensure_ascii=False, separators=(',', ':'))
print('Total :', round((taille_g + taille_t + taille_a) / 2**20, 1), 'Mo')
