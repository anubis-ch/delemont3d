"""Etape 2a : lecture des batiments 3D swissBUILDINGS3D (CityGML) -> batiments.pkl

Lecture en flux (fichiers de plusieurs centaines de Mo) ; on ne garde que les
batiments dont le centre tombe dans l'emprise du projet.
"""
import glob, os, pickle, sys, time, zipfile
import numpy as np
from lxml import etree
import mapbox_earcut as earcut
import config as C

NS = {'gml': 'http://www.opengis.net/gml', 'bldg': 'http://www.opengis.net/citygml/building/2.0',
      'gen': 'http://www.opengis.net/citygml/generics/2.0'}
TAG_BLDG = '{%s}Building' % NS['bldg']
TYPES = {'RoofSurface': 'toit', 'WallSurface': 'mur', 'GroundSurface': 'sol', 'ClosureSurface': 'mur'}


def triangulate(ring_outer, rings_inner):
    """Polygone 3D plan -> triangles (k,3,3)."""
    pts = [ring_outer] + rings_inner
    allp = np.vstack(pts)
    if len(ring_outer) == 3 and not rings_inner:
        return ring_outer[None, :, :]
    # normale (Newell) -> projection sur le plan dominant
    p, q = ring_outer, np.roll(ring_outer, -1, axis=0)
    n = np.array([np.sum((p[:, 1] - q[:, 1]) * (p[:, 2] + q[:, 2])),
                  np.sum((p[:, 2] - q[:, 2]) * (p[:, 0] + q[:, 0])),
                  np.sum((p[:, 0] - q[:, 0]) * (p[:, 1] + q[:, 1]))])
    drop = int(np.argmax(np.abs(n)))
    keep = [k for k in range(3) if k != drop]
    xy = (allp[:, keep] - allp[:, keep].mean(axis=0)).astype(np.float64)
    ends = np.cumsum([len(r) for r in pts]).astype(np.uint32)
    try:
        tri = np.asarray(earcut.triangulate_float64(xy, ends)).reshape(-1, 3)
    except Exception:
        return np.zeros((0, 3, 3))
    return allp[tri]


def read_ring(poslist_el):
    a = np.array(poslist_el.text.split(), dtype=np.float64).reshape(-1, 3)
    if len(a) > 1 and np.allclose(a[0], a[-1]):
        a = a[:-1]
    return a


CHUNKS_OK = None


def main():
    global CHUNKS_OK
    t0 = time.time()
    CHUNKS_OK = {(c[0], c[1]) for c in C.chunks()} if C.POLYGONE is not None else None
    fichiers = []   # (zip, nom du .gml dans le zip) : lecture directe, sans decompresser sur le disque
    for z in sorted(glob.glob(os.path.join(C.BRUT, 'batiments', '*.zip'))):
        with zipfile.ZipFile(z) as zf:
            fichiers += [(z, n) for n in zf.namelist() if n.lower().endswith('.gml')]
    batiments = []
    vus = set()
    for z, f in fichiers:
        print('Lecture', os.path.basename(f), flush=True)
        n_tot = 0
        zf = zipfile.ZipFile(z)
        for _, el in etree.iterparse(zf.open(f), events=('end',), tag=TAG_BLDG, huge_tree=True):
            n_tot += 1
            gid = el.get('{%s}id' % NS['gml'])
            surf = {'toit': [], 'mur': [], 'sol': []}
            for s in el.iter():
                if not isinstance(s.tag, str):
                    continue
                loc = etree.QName(s).localname
                if loc not in TYPES:
                    continue
                for poly in s.iter('{%s}Polygon' % NS['gml']):
                    ext = poly.find('gml:exterior//gml:posList', NS)
                    if ext is None:
                        continue
                    inner = [read_ring(p) for p in poly.findall('gml:interior//gml:posList', NS)]
                    tris = triangulate(read_ring(ext), inner)
                    if len(tris):
                        surf[TYPES[loc]].append(tris)
            attrs = {}
            for a in el.iter('{%s}stringAttribute' % NS['gen'], '{%s}intAttribute' % NS['gen'],
                             '{%s}measureAttribute' % NS['gen']):
                k = a.get('name')
                v = a.find('gen:value', NS)
                if k and v is not None and k not in attrs:
                    attrs[k] = v.text
            parent = el.getparent()
            el.clear()
            if parent is not None:
                parent.clear()
                while parent.getprevious() is not None:
                    del parent.getparent()[0]
            allt = [t for k in surf for t in surf[k]]
            if not allt or gid in vus:
                continue
            P = np.vstack([t.reshape(-1, 3) for t in allt])
            ce, cn = P[:, 0].mean(), P[:, 1].mean()
            if not (C.EMIN <= ce < C.EMAX and C.NMIN <= cn < C.NMAX):
                continue
            if CHUNKS_OK is not None and C.chunk_de(ce, cn) not in CHUNKS_OK:
                continue
            vus.add(gid)
            b = {'id': gid, 'e': ce, 'n': cn, 'zmin': P[:, 2].min(), 'zmax': P[:, 2].max(),
                 'objektart': attrs.get('OBJEKTART', ''), 'egid': attrs.get('EGID', ''),
                 'hauteur': attrs.get('citygml_measured_height')}
            for k in surf:
                b[k] = np.vstack(surf[k]).astype(np.float64) if surf[k] else np.zeros((0, 3, 3))
            batiments.append(b)
        zf.close()
        print(f'  {n_tot} batiments lus, {len(batiments)} retenus ({time.time() - t0:.0f} s)', flush=True)
    with open(os.path.join(C.TRAVAIL, 'batiments.pkl'), 'wb') as f:
        pickle.dump(batiments, f, protocol=4)
    from collections import Counter
    print('Types :', Counter(b['objektart'] for b in batiments).most_common(15))
    print('Termine :', len(batiments), 'batiments')


if __name__ == '__main__':
    main()
