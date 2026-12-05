"""Etape 3 : construction des morceaux de ville (.glb) pour la visionneuse web.

Chaque morceau de 250 m contient :
  - terrain : maillage du MNT (2 m) texture avec l'orthophoto 10 cm
  - toits   : geometrie swissBUILDINGS3D texturee avec la meme orthophoto (vraies couleurs)
  - murs    : geometrie + attributs pour l'atlas de facades (_FACUV, _FACINFO, _TEINTE)
"""
import glob, io, json, os, pickle, sys, time, zlib
import numpy as np
import rasterio
from rasterio.windows import from_bounds
from PIL import Image
from scipy import ndimage
import config as C
from glb import GLB

MARGE = 25.0   # marge de texture autour du morceau (toits qui depassent)

PALETTES = {
    0: [(236, 214, 170), (240, 228, 200), (232, 206, 188), (220, 216, 206), (242, 226, 176), (214, 218, 196),
        (238, 222, 206), (226, 196, 160), (245, 238, 222)],
    1: [(246, 244, 238), (240, 234, 220), (236, 236, 232), (242, 232, 212), (228, 226, 220), (238, 228, 214)],
    2: [(236, 236, 234), (220, 220, 218), (206, 204, 200), (244, 242, 238), (214, 210, 202)],
    3: [(176, 150, 118), (150, 130, 104), (190, 188, 182), (160, 158, 154), (200, 176, 140)],
    4: [(214, 206, 188), (205, 198, 182)],   # pierre (eglises, tours)
}


# ------------------------------------------------------------------ MNT
class Relief:
    def __init__(self):
        fs = glob.glob(os.path.join(C.BRUT, 'relief', '*_0.5_*.tif'))
        tiles = {}
        for f in fs:
            with rasterio.open(f) as r:
                tiles[(int(r.bounds.left), int(r.bounds.bottom))] = r.read(1)
        es = sorted({k[0] for k in tiles}); ns = sorted({k[1] for k in tiles})
        self.e0, self.n1 = es[0], ns[-1] + 1000
        W, H = len(es) * 2000, len(ns) * 2000
        self.a = np.full((H, W), np.nan, np.float32)
        for (e, n), arr in tiles.items():
            c = (e - self.e0) // 1000 * 2000
            r = (self.n1 - (n + 1000)) // 1000 * 2000
            self.a[r:r + 2000, c:c + 2000] = arr
        # tuiles absentes (hors commune) : relief 2 m des environs, sinon altitude moyenne
        m = np.isnan(self.a)
        if m.any():
            for f in glob.glob(os.path.join(C.BRUT, 'contexte_relief', '*.tif')):
                with rasterio.open(f) as r:
                    e, n = int(r.bounds.left), int(r.bounds.bottom)
                    if not (self.e0 <= e < self.e0 + W // 2 and self.n1 - H // 2 <= n < self.n1):
                        continue
                    c = (e - self.e0) // 1000 * 2000
                    rr = (self.n1 - (n + 1000)) // 1000 * 2000
                    bloc = self.a[rr:rr + 2000, c:c + 2000]
                    if np.isnan(bloc).all():
                        bloc[:] = np.repeat(np.repeat(r.read(1).astype(np.float32), 4, 0), 4, 1)[:2000, :2000]
            m = np.isnan(self.a)
            if m.any():
                self.a[m] = np.nanmean(self.a)

    def h(self, e, n):
        col = (np.asarray(e) - self.e0) / 0.5 - 0.5
        row = (self.n1 - np.asarray(n)) / 0.5 - 0.5
        return ndimage.map_coordinates(self.a, [row.ravel(), col.ravel()], order=1, mode='nearest').reshape(np.shape(e))


# ------------------------------------------------------------- Orthophoto
ORTHO = []
for f in glob.glob(os.path.join(C.BRUT, 'orthophoto', '*_0.1_*.tif')):
    with rasterio.open(f) as r:
        ORTHO.append((f, r.bounds))


def ortho_jpeg(e0, n0, e1, n1, tailles):
    res = 0.1
    W = int(round((e1 - e0) / res)); H = int(round((n1 - n0) / res))
    canvas = np.full((H, W, 3), 128, np.uint8)
    for f, b in ORTHO:
        ie0, in0 = max(e0, b.left), max(n0, b.bottom)
        ie1, in1 = min(e1, b.right), min(n1, b.top)
        if ie0 >= ie1 or in0 >= in1:
            continue
        with rasterio.open(f) as r:
            win = from_bounds(ie0, in0, ie1, in1, r.transform).round_offsets().round_lengths()
            data = r.read([1, 2, 3], window=win)
        c0 = int(round((ie0 - e0) / res)); r0 = int(round((n1 - in1) / res))
        hh, ww = data.shape[1], data.shape[2]
        canvas[r0:r0 + hh, c0:c0 + ww] = np.moveaxis(data, 0, -1)[:H - r0, :W - c0]
    out = []
    for taille, q in tailles:
        img = Image.fromarray(canvas).resize((taille, taille), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, 'JPEG', quality=q, optimize=True, progressive=False)
        out.append(buf.getvalue())
    return out


# ------------------------------------------------------------- Batiments
def h32(s):
    return zlib.crc32(s.encode('utf-8'))


def tri_normals(T):
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    l = np.linalg.norm(n, axis=1, keepdims=True)
    return n / np.maximum(l, 1e-9), l[:, 0] / 2


def style_batiment(b):
    obj = b['objektart']
    ht = b['zmax'] - b['zmin']
    sol = b['sol']
    aire = tri_normals(sol)[1].sum() if len(sol) else 0.0
    if obj in ('Sakrales Gebaeude', 'Kapelle', 'Turm'):
        return 4
    if obj in ('Flugdach', 'Offenes Gebaeude', 'Lagertank', 'Mauer gross', 'Im Bau') or aire < 35 or ht < 4.0:
        return 3
    toits = b['toit']
    plat = False
    if len(toits):
        n, a = tri_normals(toits)
        plat = (np.abs(n[:, 2]) * a).sum() / max(a.sum(), 1e-6) > 0.97
    vv = (b['e'] - C.VIEILLE_VILLE[0]) ** 2 + (b['n'] - C.VIEILLE_VILLE[1]) ** 2 < C.VIEILLE_VILLE[2] ** 2
    if vv and not plat:
        return 0
    if plat:
        return 2
    return 1


def _couper(valeurs, ecart):
    """Indices tries regroupes la ou l'ecart entre valeurs consecutives depasse `ecart`."""
    o = np.argsort(valeurs)
    v = valeurs[o]
    coupe = np.nonzero(np.diff(v) > ecart)[0] + 1
    return np.split(o, coupe)


def regrouper_facades(nh, d, u):
    """Regroupe les triangles d'un meme pan de mur (orientation +-4 deg, plan +-0,8 m,
    continuite le long du mur). Renvoie une liste de masques booleens."""
    k = len(nh)
    ang = np.degrees(np.arctan2(nh[:, 2], nh[:, 0]))
    groupes_ang = _couper(ang, 4.0)
    # raccord -180 / +180
    if len(groupes_ang) > 1 and (ang[groupes_ang[0]].min() + 360 - ang[groupes_ang[-1]].max()) < 4.0:
        groupes_ang[0] = np.concatenate([groupes_ang[0], groupes_ang.pop()])
    out = []
    for ga in groupes_ang:
        for gd in _couper(d[ga], 0.8):
            idx = ga[gd]
            # continuite le long du mur (deux murs paralleles separes = deux facades)
            lo, hi = u[idx].min(axis=1), u[idx].max(axis=1)
            o = np.argsort(lo)
            cur, fin = [idx[o[0]]], hi[o[0]]
            for q in o[1:]:
                if lo[q] > fin + 0.5:
                    m = np.zeros(k, bool); m[cur] = True; out.append(m)
                    cur, fin = [], -1e18
                cur.append(idx[q]); fin = max(fin, hi[q])
            m = np.zeros(k, bool); m[cur] = True; out.append(m)
    return out


def murs_batiment(b, style, relief):
    T = b['mur']
    if not len(T):
        return None
    n, aire = tri_normals(T)
    ok = (np.abs(n[:, 2]) < 0.35) & (aire > 1e-4)
    T, n = T[ok], n[ok]
    if not len(T):
        return None
    # orientation vers l'exterieur
    cen = np.array([b['e'], b['n']])
    v = T.mean(axis=1)[:, :2] - cen
    flip = (n[:, 0] * v[:, 0] + n[:, 1] * v[:, 1]) < 0
    T[flip] = T[flip][:, ::-1]
    n[flip] *= -1
    # coordonnees three.js
    P = np.stack(C.to_local(T[..., 0], T[..., 1], T[..., 2]), -1)          # (k,3,3)
    nh = np.stack([n[:, 0], np.zeros(len(n)), -n[:, 1]], -1)
    nh /= np.maximum(np.linalg.norm(nh, axis=1, keepdims=True), 1e-9)
    t = np.stack([nh[:, 2], np.zeros(len(nh)), -nh[:, 0]], -1)               # tangente = haut x n
    u = np.einsum('kvc,kc->kv', P, t)
    d = np.einsum('kc,kc->k', P.mean(axis=1), nh)
    U = np.zeros_like(u); top = np.zeros(len(T)); plain = np.zeros(len(T))
    H = np.zeros(P.shape[:2])
    for m in regrouper_facades(nh, d, u):
        umin, umax = u[m].min(), u[m].max()
        L = umax - umin
        nb = max(1, int(round(L / 3.0)))
        U[m] = (u[m] - umin) / (L / nb) if L > 1e-6 else 0
        # niveau de la rue DEVANT cette facade : terrain echantillonne 1,5 m a l'exterieur
        # (les murs LOD2 descendent souvent sous la rue : fondations cote pente)
        Tm = T[m]
        cx = Tm[..., 0].mean(axis=1) + n[m, 0] * 1.5
        cy = Tm[..., 1].mean(axis=1) + n[m, 1] * 1.5
        terr = float(np.median(relief.h(cx, cy)))
        base_l = terr - C.H0
        H[m] = P[m][..., 1] - base_l
        top[m] = P[m][..., 1].max() - base_l
        plain[m] = 1.0 if L < 2.2 else 0.0
    if style == 4:
        plain[:] = 1.0
    k = len(T)
    pos = P.reshape(-1, 3)
    nor = np.repeat(nh, 3, axis=0)
    facuv = np.stack([U.ravel(), H.ravel()], -1).astype(np.float32)
    st = 0 if style == 4 else style
    facinfo = np.stack([np.repeat(top, 3), np.full(3 * k, st, np.float32), np.repeat(plain, 3)], -1).astype(np.float32)
    pal = PALETTES[style]
    hs = h32(b['id'])
    col = np.array(pal[hs % len(pal)], np.float32)
    col *= 0.94 + 0.12 * ((hs >> 8) % 100) / 100.0
    teinte = np.tile(np.clip(col, 0, 255).astype(np.uint8), (3 * k, 1))
    teinte = np.hstack([teinte, np.full((3 * k, 1), (hs >> 16) % 256, np.uint8)])   # alpha = graine aleatoire
    return pos, nor, facuv, facinfo, teinte


def toits_batiment(b):
    T = b['toit'].copy()
    if not len(T):
        return None
    n, a = tri_normals(T)
    ok = a > 1e-4
    T, n = T[ok], n[ok]
    flip = n[:, 2] < 0
    T[flip] = T[flip][:, ::-1]
    n[flip] *= -1
    return T, n


def construire(ch, relief, batiments_ch):
    i, j, e0, n0, e1, n1 = ch
    g = GLB()
    me0, mn0, me1, mn1 = e0 - MARGE, n0 - MARGE, e1 + MARGE, n1 + MARGE
    # orthophoto en fichiers separes : HD (proche) et BD (loin), chargees a la demande
    # campagne / foret : texture 1024 suffit (gain de place) ; ville : 2048
    taille = C.TEX_ORTHO if len(batiments_ch) >= 4 else C.TEX_ORTHO // 2
    hd, bd = ortho_jpeg(me0, mn0, me1, mn1, [(taille, 80), (512, 78)])
    base = os.path.join(C.WEB_DATA, 'morceaux', f'c_{i}_{j}')
    with open(base + '_hd.jpg', 'wb') as f:
        f.write(hd)
    with open(base + '_bd.jpg', 'wb') as f:
        f.write(bd)
    m_sol = g.material('sol', None, rough=0.95)
    m_toit = g.material('toit', None, rough=0.8, double=True)
    m_mur = g.material('facade', None, rough=0.9, double=True)

    def uv_of(e, n):
        return np.stack([(e - me0) / (me1 - me0), (mn1 - n) / (mn1 - mn0)], -1)

    # terrain
    ne = int(round((e1 - e0) / C.PAS_TERRAIN)) + 1
    nn = int(round((n1 - n0) / C.PAS_TERRAIN)) + 1
    E, N = np.meshgrid(np.linspace(e0, e1, ne), np.linspace(n0, n1, nn))
    Hh = relief.h(E, N)
    x, y, z = C.to_local(E, N, Hh)
    pos = np.stack([x, y, z], -1).reshape(-1, 3)
    gy, gx = np.gradient(Hh, C.PAS_TERRAIN)
    nrm = np.stack([-gx, np.ones_like(Hh), gy], -1)     # (dE, haut, -dN)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    uv = uv_of(E, N).reshape(-1, 2)
    a = np.arange(ne * nn).reshape(nn, ne)
    q = np.stack([a[:-1, :-1], a[:-1, 1:], a[1:, 1:], a[1:, :-1]], -1).reshape(-1, 4)
    idx = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])   # normales vers le haut
    g.mesh('terrain', m_sol, pos, idx, nrm.reshape(-1, 3), uv)
    ymin, ymax = float(y.min()), float(y.max())

    # toits
    tp, tn = [], []
    for b in batiments_ch:
        r = toits_batiment(b)
        if r is not None:
            tp.append(r[0]); tn.append(r[1])
    if tp:
        T = np.concatenate(tp); Nn = np.concatenate(tn)
        P = np.stack(C.to_local(T[..., 0], T[..., 1], T[..., 2]), -1).reshape(-1, 3)
        UV = uv_of(T[..., 0], T[..., 1]).reshape(-1, 2)
        NR = np.repeat(np.stack([Nn[:, 0], Nn[:, 2], -Nn[:, 1]], -1), 3, axis=0)
        g.mesh('toits', m_toit, P, np.arange(len(P)).reshape(-1, 3), NR, UV)
        ymax = max(ymax, float(P[:, 1].max()))

    # murs
    acc = [[], [], [], [], []]
    nb_style = [0] * 5
    for b in batiments_ch:
        st = style_batiment(b)
        r = murs_batiment(b, st, relief)
        if r is None:
            continue
        nb_style[st] += 1
        for k in range(5):
            acc[k].append(r[k])
    if acc[0]:
        pos, nor, facuv, facinfo, teinte = [np.concatenate(a) for a in acc]
        g.mesh('murs', m_mur, pos, np.arange(len(pos)).reshape(-1, 3), nor, None,
               extra={'_FACUV': facuv, '_FACINFO': facinfo, '_TEINTE': teinte})
    nom = f'c_{i}_{j}.glb'
    g.save(os.path.join(C.WEB_DATA, 'morceaux', nom))
    x0, _, z1 = C.to_local(e0, n0, 0)
    x1, _, z0 = C.to_local(e1, n1, 0)
    return {'f': nom, 'i': i, 'j': j, 'b': [round(x0, 1), round(ymin, 1), round(z0, 1), round(x1, 1), round(ymax, 1), round(z1, 1)],
            'nbat': len(batiments_ch)}, nb_style


def main():
    t0 = time.time()
    os.makedirs(os.path.join(C.WEB_DATA, 'morceaux'), exist_ok=True)
    relief = Relief()
    with open(os.path.join(C.TRAVAIL, 'batiments.pkl'), 'rb') as f:
        bats = pickle.load(f)
    par_ch = {}
    for b in bats:
        if b['objektart'] == 'Unterirdisches Gebaeude':   # souterrain : invisible
            continue
        par_ch.setdefault(C.chunk_de(b['e'], b['n']), []).append(b)
    infos, styles = [], [0] * 5
    chs = C.chunks()
    reprendre = os.environ.get('D3D_REPRENDRE') == '1'
    for k, ch in enumerate(chs):
        side = os.path.join(C.WEB_DATA, 'morceaux', f'c_{ch[0]}_{ch[1]}.info.json')
        if reprendre and os.path.exists(side):          # deja construit : reprise
            with open(side, encoding='utf-8') as f:
                infos.append(json.load(f))
            continue
        if time.time() - t0 > float(os.environ.get('D3D_LIMITE_S', '1e9')):
            print('Limite de temps atteinte : relancer avec D3D_REPRENDRE=1', flush=True)
            sys.exit(3)
        info, nbs = construire(ch, relief, par_ch.get((ch[0], ch[1]), []))
        with open(side, 'w', encoding='utf-8') as f:
            json.dump(info, f)
        infos.append(info)
        styles = [a + b for a, b in zip(styles, nbs)]
        print(f'[{k + 1}/{len(chs)}] {info["f"]}  {info["nbat"]} batiments  ({time.time() - t0:.0f} s)', flush=True)
    xa, _, zb = C.to_local(C.EMIN, C.NMIN, 0)
    xb, _, za = C.to_local(C.EMAX, C.NMAX, 0)
    index = {
        'zone': C.ZONE, 'origine_lv95': [C.E0, C.N0, C.H0], 'taille_morceau': C.CHUNK,
        'emprise': [xa, za, xb, zb], 'morceaux': infos,
        'credits': ['Batiments 3D, relief, orthophoto, LiDAR : (c) swisstopo',
                    'Rues, mobilier, lieux : (c) contributeurs OpenStreetMap (ODbL)'],
    }
    C.save_json(os.path.join(C.WEB_DATA, 'index.json'), index)
    print('Styles (vieille ville, maison, moderne, annexe, pierre) :', styles)
    print('Termine en', round(time.time() - t0), 's')


if __name__ == '__main__':
    main()
