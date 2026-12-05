"""Etape 2b : detection des arbres dans le LiDAR swissSURFACE3D -> arbres.json

Principe : hauteur de la vegetation au-dessus du sol (MNH) sur une grille de 1 m,
puis recherche des sommets locaux = un arbre (position, hauteur, rayon de couronne).
"""
import glob, json, os, sys, zipfile, time
import numpy as np
import laspy, rasterio
from scipy import ndimage
import config as C

CLASSE_VEG = 3


def mnt_1m(e0, n0):
    f = glob.glob(os.path.join(C.BRUT, 'relief', f'*_{int(e0 // 1000)}-{int(n0 // 1000)}_0.5_*.tif'))
    if not f:
        return None
    with rasterio.open(f[0]) as r:
        a = r.read(1).astype(np.float32)
    a = a.reshape(1000, 2, 1000, 2).mean(axis=(1, 3))   # 0.5 m -> 1 m
    return a[::-1]   # ligne 0 = sud


def main():
    t0 = time.time()
    arbres = []
    garder = {(c[0], c[1]) for c in C.chunks()} if C.POLYGONE is not None else None
    for z in sorted(glob.glob(os.path.join(C.BRUT, 'lidar', '*.zip'))):
        cache = os.path.join(C.TRAVAIL, 'arbres_' + os.path.basename(z).replace('.las.zip', '.json'))
        if os.path.exists(cache):                       # tuile deja traitee (reprise)
            with open(cache) as f:
                arbres += json.load(f)
            continue
        if time.time() - t0 > float(os.environ.get('D3D_LIMITE_S', '1e9')):
            print('Limite de temps atteinte : relancer', flush=True)
            sys.exit(3)
        avant = len(arbres)
        with zipfile.ZipFile(z) as zf:
            name = [n for n in zf.namelist() if n.lower().endswith(('.las', '.laz'))][0]
            e0, n0 = [int(v) * 1000 for v in os.path.basename(name).split('.')[0].split('_')[:2]]
            if e0 >= C.EMAX or n0 >= C.NMAX or e0 + 1000 <= C.EMIN or n0 + 1000 <= C.NMIN:
                continue
            print('LiDAR', name, flush=True)
            hmax = np.full((1000, 1000), -1e9, np.float32)
            with laspy.open(zf.open(name)) as f:
                for pts in f.chunk_iterator(2_000_000):
                    cl = np.asarray(pts.classification)
                    m = cl == CLASSE_VEG
                    if not m.any():
                        continue
                    x = np.asarray(pts.x)[m]; y = np.asarray(pts.y)[m]; zz = np.asarray(pts.z)[m].astype(np.float32)
                    ix = np.clip((x - e0).astype(np.int32), 0, 999)
                    iy = np.clip((y - n0).astype(np.int32), 0, 999)
                    np.maximum.at(hmax, (iy, ix), zz)
        mnt = mnt_1m(e0, n0)
        if mnt is None:
            continue
        chm = np.where(hmax > -1e8, hmax - mnt, 0).astype(np.float32)
        chm = np.clip(chm, 0, 45)
        lisse = ndimage.gaussian_filter(chm, 1.2)
        pic = (lisse == ndimage.maximum_filter(lisse, size=5)) & (lisse >= 3.0)
        iy, ix = np.nonzero(pic)
        h = chm[iy, ix]
        # hauteur reelle = max du MNH brut autour du sommet
        h = np.maximum(h, ndimage.maximum_filter(chm, size=3)[iy, ix])
        # rayon de couronne : surface de vegetation > 45 % de h autour du sommet (borne)
        r = np.clip(0.16 * h + 1.3, 1.3, 7.0)
        e = e0 + ix + 0.5
        n = n0 + iy + 0.5
        sol = mnt[iy, ix]
        ok = (e >= C.EMIN) & (e < C.EMAX) & (n >= C.NMIN) & (n < C.NMAX)
        if garder is not None:
            ok &= np.array([C.chunk_de(a, b) in garder for a, b in zip(e, n)], bool)
        x, y, zl = C.to_local(e[ok], n[ok], sol[ok])
        for a in zip(x, y, zl, h[ok], r[ok]):
            arbres.append([round(float(v), 1) for v in a])
        with open(cache, 'w') as f:
            json.dump(arbres[avant:], f)
        print(f'  {int(ok.sum())} arbres ({time.time() - t0:.0f} s)', flush=True)
    C.save_json(os.path.join(C.WEB_DATA, 'arbres.json'), arbres)
    print('Termine :', len(arbres), 'arbres')


if __name__ == '__main__':
    main()
