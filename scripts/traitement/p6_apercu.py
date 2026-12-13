"""Etape 4 : vue d'ensemble (lointain) -> web/data/<zone>/apercu/

Tuiles de 1 km sur la commune ET 3 km autour :
  - terrain (relief 2 m, maillage 20-25 m) texture avec l'orthophoto 2 m
  - batiments simplifies (couleur unie : toit = couleur de l'orthophoto, murs = teinte)
    regroupes par morceau de 250 m ('bat_i_j') pour etre masques quand le morceau
    detaille est charge dans la visionneuse.
"""
import glob, io, json, os, pickle, time
import numpy as np
import rasterio
from PIL import Image
import config as C
from glb import GLB
import p5_morceaux as P5

OUT = os.path.join(C.WEB_DATA, 'apercu')
os.makedirs(OUT, exist_ok=True)


def tuiles(dossier):
    d = {}
    for f in glob.glob(os.path.join(C.BRUT, dossier, '*.tif')):
        with rasterio.open(f) as r:
            d[(int(r.bounds.left) // 1000, int(r.bounds.bottom) // 1000)] = f
    return d


def main():
    t0 = time.time()
    rel, pho = tuiles('contexte_relief'), tuiles('contexte_photo')
    if not rel:
        print('Pas de donnees de contexte (zone pilote) : etape ignoree.')
        return
    with open(os.path.join(C.TRAVAIL, 'batiments.pkl'), 'rb') as f:
        bats = pickle.load(f)
    par_tuile = {}
    for b in bats:
        if b['objektart'] == 'Unterirdisches Gebaeude':
            continue
        par_tuile.setdefault((int(b['e'] // 1000), int(b['n'] // 1000)), []).append(b)
    zone_b = C.POLYGONE.bounds if C.POLYGONE is not None else (C.EMIN, C.NMIN, C.EMAX, C.NMAX)
    infos = []
    for k, (te, tn) in enumerate(sorted(rel)):
        e0, n0 = te * 1000, tn * 1000
        with rasterio.open(rel[(te, tn)]) as r:
            H = r.read(1).astype(np.float32)[::-1]            # ligne 0 = sud, 500 x 500 (2 m)
        dans_commune = not (e0 + 1000 < zone_b[0] or e0 > zone_b[2] or n0 + 1000 < zone_b[1] or n0 > zone_b[3])
        pas = 20 if dans_commune else 25
        nv = 1000 // pas + 1
        idx = np.clip((np.arange(nv) * pas / 2).astype(int), 0, 499)
        Hs = H[np.ix_(idx, idx)]
        E, N = np.meshgrid(e0 + np.arange(nv) * pas, n0 + np.arange(nv) * pas)
        x, y, z = C.to_local(E, N, Hs - 0.6)                  # un peu sous le terrain detaille
        g = GLB()
        pos = np.stack([x, y, z], -1).reshape(-1, 3)
        gy, gx = np.gradient(Hs, pas)
        nrm = np.stack([-gx, np.ones_like(Hs), gy], -1); nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
        uv = np.stack([(E - e0) / 1000, (n0 + 1000 - N) / 1000], -1).reshape(-1, 2)
        a = np.arange(nv * nv).reshape(nv, nv)
        q = np.stack([a[:-1, :-1], a[:-1, 1:], a[1:, 1:], a[1:, :-1]], -1).reshape(-1, 4)
        tri = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
        g.mesh('terrain', g.material('apercu_sol', None, rough=1.0), pos, tri, nrm.reshape(-1, 3), uv)
        # orthophoto 2 m (image separee)
        img_rgb = None
        if (te, tn) in pho:
            with rasterio.open(pho[(te, tn)]) as r:
                img_rgb = np.moveaxis(r.read([1, 2, 3]), 0, -1)
            buf = io.BytesIO()
            Image.fromarray(img_rgb).resize((512, 512), Image.LANCZOS).save(buf, 'JPEG', quality=78)
            with open(os.path.join(OUT, f'a_{te}_{tn}.jpg'), 'wb') as f:
                f.write(buf.getvalue())
        # batiments simplifies par morceau de 250 m
        groupes = {}
        for b in par_tuile.get((te, tn), []):
            groupes.setdefault(C.chunk_de(b['e'], b['n']), []).append(b)
        m_bat = g.material('apercu_bat', None, rough=0.9)
        cles = []
        for (ci, cj), liste in sorted(groupes.items()):
            P, COL = [], []
            for b in liste:
                st = P5.style_batiment(b)
                pal = P5.PALETTES[st]; hs = P5.h32(b['id'])
                cm = np.array(pal[hs % len(pal)], np.float32) * 0.9
                if len(b['mur']):
                    P.append(b['mur']); COL.append(np.tile(cm, (len(b['mur']) * 3, 1)))
                if len(b['toit']):
                    T = b['toit']; P.append(T)
                    if img_rgb is not None:
                        c = T.mean(axis=1)
                        col = np.clip(((c[:, 0] - e0) / 2).astype(int), 0, 499)
                        row = np.clip(((n0 + 1000 - c[:, 1]) / 2).astype(int), 0, 499)
                        rc = img_rgb[row, col].astype(np.float32)
                    else:
                        rc = np.tile([150, 120, 100], (len(T), 1)).astype(np.float32)
                    COL.append(np.repeat(rc, 3, axis=0))
            if not P:
                continue
            T = np.concatenate(P)
            pos = np.stack(C.to_local(T[..., 0], T[..., 1], T[..., 2]), -1).reshape(-1, 3)
            col = np.clip(np.concatenate(COL), 0, 255).astype(np.uint8)
            col = np.hstack([col, np.full((len(col), 1), 255, np.uint8)])
            g.mesh(f'bat_{ci}_{cj}', m_bat, pos, np.arange(len(pos)).reshape(-1, 3), None, None, extra={'COLOR_0': col})
            cles.append(f'{ci}_{cj}')
        g.save(os.path.join(OUT, f'a_{te}_{tn}.glb'))
        x0, _, z1 = C.to_local(e0, n0, 0); x1, _, z0 = C.to_local(e0 + 1000, n0 + 1000, 0)
        infos.append({'f': f'a_{te}_{tn}.glb', 'img': f'a_{te}_{tn}.jpg' if img_rgb is not None else None,
                      'b': [round(x0, 1), round(float(y.min()), 1), round(z0, 1), round(x1, 1), round(float(y.max()), 1), round(z1, 1)],
                      'bat': cles})
        if (k + 1) % 20 == 0:
            print(f'  {k + 1}/{len(rel)} tuiles ({time.time() - t0:.0f} s)', flush=True)
    ij = os.path.join(C.WEB_DATA, 'index.json')
    with open(ij, encoding='utf-8') as f:
        index = json.load(f)
    index['apercu'] = infos
    C.save_json(ij, index)
    print('Termine :', len(infos), 'tuiles de vue d\'ensemble en', round(time.time() - t0), 's')


if __name__ == '__main__':
    main()
