"""Delemont3D - configuration commune a tout le pipeline.

Systeme de coordonnees du projet (celui de la visionneuse three.js) :
    x = Est  - E0          (metres)
    y = Alt. - H0          (metres, vers le haut)
    z = -(Nord - N0)       (metres)
"""
import os, json
import numpy as np

RACINE = os.environ.get('D3D_RACINE', os.path.join(os.path.expanduser('~'), 'mnt', 'Delemont3D'))
ZONE = os.environ.get('D3D_ZONE', 'pilote')

BRUT = os.path.join(RACINE, 'data', 'brut', ZONE)
TRAVAIL = os.path.join(RACINE, 'data', 'travail', ZONE)
WEB = os.path.join(RACINE, 'web')
WEB_DATA = os.path.join(WEB, 'data', ZONE)

CHUNK = 250.0          # taille d'un morceau de ville (m)

# Emprise traitee (LV95). Pilote : Vieille Ville + gare.
# (le jeu de batiments 1086-32 s'arrete a E 2593762, on coupe a 2593750)
EMPRISES = {
    'pilote': (2592000.0, 1245000.0, 2593750.0, 1247000.0),
}
POLYGONE = None        # contour de la commune (shapely), si disponible
_gj = os.path.join(BRUT, 'commune.geojson')
if os.path.exists(_gj):
    from shapely.geometry import shape
    with open(_gj, encoding='utf-8-sig') as _f:
        _d = json.load(_f)
    POLYGONE = shape(_d['geometry'] if 'geometry' in _d else _d)
    _b = POLYGONE.bounds
    EMPRISES[ZONE] = (CHUNK * (_b[0] // CHUNK), CHUNK * (_b[1] // CHUNK),
                      CHUNK * -(-_b[2] // CHUNK), CHUNK * -(-_b[3] // CHUNK))
EMIN, NMIN, EMAX, NMAX = EMPRISES[ZONE]

# Origine locale (evite les grandes coordonnees dans le moteur 3D)
E0, N0, H0 = 2592000.0, 1245000.0, 400.0

PAS_TERRAIN = 2.0      # resolution du maillage de terrain (m)
TEX_ORTHO = 2048       # resolution de la texture orthophoto par morceau (px)

# Centre approximatif de la Vieille Ville (pour le style de facade)
VIEILLE_VILLE = (2592830.0, 1246020.0, 260.0)   # E, N, rayon (m)

for d in (TRAVAIL, WEB_DATA):
    os.makedirs(d, exist_ok=True)


def to_local(e, n, h):
    """LV95 + altitude -> coordonnees three.js (fonctionne aussi avec numpy)."""
    return e - E0, h - H0, -(n - N0)


def chunks():
    """Liste des morceaux (i, j, e0, n0, e1, n1)."""
    """Indices i, j comptes depuis l'origine locale (E0, N0) : identiques quelle que soit la zone."""
    out = []
    import math
    zone_utile = POLYGONE.buffer(30) if POLYGONE is not None else None
    for e0 in np.arange(EMIN, EMAX - 1e-6, CHUNK):
        for n0 in np.arange(NMIN, NMAX - 1e-6, CHUNK):
            e1, n1 = min(e0 + CHUNK, EMAX), min(n0 + CHUNK, NMAX)
            if zone_utile is not None:
                from shapely.geometry import box
                if not zone_utile.intersects(box(e0, n0, e1, n1)):
                    continue
            i = int(math.floor((e0 - E0) / CHUNK)); j = int(math.floor((n0 - N0) / CHUNK))
            out.append((i, j, float(e0), float(n0), float(e1), float(n1)))
    return out


def chunk_de(e, n):
    import math
    return int(math.floor((e - E0) / CHUNK)), int(math.floor((n - N0) / CHUNK))


def save_json(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))
