"""Etape 2c : OpenStreetMap -> mobilier.json (lampadaires, bancs, fontaines...) et lieux.json (rues, lieux)."""
import glob, os
import numpy as np
import rasterio
from lxml import etree
import config as C

MOBILIER = {
    ('highway', 'street_lamp'): 'lampadaire',
    ('amenity', 'bench'): 'banc',
    ('leisure', 'picnic_table'): 'banc',
    ('amenity', 'fountain'): 'fontaine',
    ('amenity', 'drinking_water'): 'fontaine',
    ('man_made', 'water_well'): 'fontaine',
    ('amenity', 'waste_basket'): 'poubelle',
    ('amenity', 'recycling'): 'poubelle',
    ('highway', 'bus_stop'): 'arret_bus',
    ('amenity', 'post_box'): 'boite_lettres',
    ('amenity', 'bicycle_parking'): 'velos',
}


class MNT:
    def __init__(self):
        self.cache = {}

    def h(self, e, n):
        k = (int(e // 1000), int(n // 1000))
        if k not in self.cache:
            f = glob.glob(os.path.join(C.BRUT, 'relief', f'*_{k[0]}-{k[1]}_0.5_*.tif'))
            self.cache[k] = rasterio.open(f[0]).read(1) if f else None
        a = self.cache[k]
        if a is None:
            return C.H0
        col = int(np.clip((e - k[0] * 1000) / 0.5, 0, 1999))
        row = int(np.clip((k[1] * 1000 + 1000 - n) / 0.5, 0, 1999))
        return float(a[row, col])


def lire_osm():
    fs = sorted(glob.glob(os.path.join(C.BRUT, 'osm', '*.osm')))
    nodes, ways = {}, {}
    if not fs:
        print('Pas de fichier OSM .osm')
        return nodes, []
    for f in fs:   # plusieurs morceaux (commune) : fusion sans doublons
        try:
            tree = etree.parse(f)
        except Exception as e:
            print('  fichier OSM illisible ignore :', os.path.basename(f), e)
            continue
        for nd in tree.iter('node'):
            nodes[nd.get('id')] = (float(nd.get('lat')), float(nd.get('lon')),
                                   {t.get('k'): t.get('v') for t in nd.findall('tag')})
        for w in tree.iter('way'):
            ways[w.get('id')] = ([r.get('ref') for r in w.findall('nd')], {t.get('k'): t.get('v') for t in w.findall('tag')})
    return nodes, list(ways.values())


def main():
    from pyproj import Transformer
    tr = Transformer.from_crs('EPSG:4326', 'EPSG:2056', always_xy=True)
    mnt = MNT()
    nodes, ways = lire_osm()

    def loc(lat, lon):
        e, n = tr.transform(lon, lat)
        return e, n

    mob = {}
    for nid, (lat, lon, tags) in nodes.items():
        for (k, v), typ in MOBILIER.items():
            if tags.get(k) == v:
                e, n = loc(lat, lon)
                if C.EMIN <= e < C.EMAX and C.NMIN <= n < C.NMAX:
                    x, y, z = C.to_local(e, n, mnt.h(e, n))
                    mob.setdefault(typ, []).append([round(x, 2), round(y, 2), round(z, 2)])
                break
    # rues et lieux nommes (pour la recherche)
    lieux, rues = [], {}
    for refs, tags in ways:
        pts = [nodes[r] for r in refs if r in nodes]
        if not pts or 'name' not in tags:
            continue
        if 'highway' in tags:
            rues.setdefault(tags['name'], []).extend(pts)
        elif any(k in tags for k in ('amenity', 'tourism', 'historic', 'building', 'leisure', 'shop')):
            lat = np.mean([p[0] for p in pts]); lon = np.mean([p[1] for p in pts])
            lieux.append((tags['name'], lat, lon))
    for nid, (lat, lon, tags) in nodes.items():
        if 'name' in tags and any(k in tags for k in ('amenity', 'tourism', 'historic', 'shop', 'railway')):
            lieux.append((tags['name'], lat, lon))
    out = []
    for nom, pts in rues.items():
        # point le plus proche du centre de la rue
        lat = np.array([p[0] for p in pts]); lon = np.array([p[1] for p in pts])
        i = int(np.argmin((lat - lat.mean()) ** 2 + (lon - lon.mean()) ** 2))
        out.append((nom, 'rue', lat[i], lon[i]))
    out += [(n, 'lieu', la, lo) for n, la, lo in lieux]
    res, vus = [], set()
    for nom, typ, lat, lon in sorted(out, key=lambda t: t[0].lower()):
        e, n = loc(lat, lon)
        if not (C.EMIN <= e < C.EMAX and C.NMIN <= n < C.NMAX) or (nom, typ) in vus:
            continue
        vus.add((nom, typ))
        x, y, z = C.to_local(e, n, mnt.h(e, n))
        res.append({'nom': nom, 'type': typ, 'p': [round(x, 1), round(y, 1), round(z, 1)]})
    C.save_json(os.path.join(C.WEB_DATA, 'mobilier.json'), mob)
    C.save_json(os.path.join(C.WEB_DATA, 'lieux.json'), res)
    print('Mobilier :', {k: len(v) for k, v in mob.items()})
    print('Lieux :', len(res), '(dont rues :', sum(1 for r in res if r['type'] == 'rue'), ')')


if __name__ == '__main__':
    main()
