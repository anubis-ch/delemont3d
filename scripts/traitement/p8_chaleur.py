# -*- coding: utf-8 -*-
"""
Delemont3D - p8 : carte canicule (ilots de chaleur)

Combine :
  1) la temperature de surface mesuree par satellite les jours d'ete sans nuages
     (Landsat 8/9 Collection 2 niveau 2, bande ST_B10, USGS) ;
  2) la canopee (couronnes des arbres detectes dans le LiDAR swisstopo, arbres.json).

Methode
  - chaque scene est reprojetee en LV95 sur une grille de 10 m et les nuages masques (QA_PIXEL) ;
  - on garde l'ecart a la mediane de la commune ce jour-la (anomalie, en degC), puis on fait la moyenne ;
  - le capteur thermique mesure a ~100 m : on affine a 10 m avec la canopee
    (sous les arbres plus frais, a decouvert plus chaud) : indice = anomalie + K * (canopee_100m - canopee_10m) ;
  - 5 classes, du plus chaud au plus frais : violet, rouge, orange, jaune, vert.

Usage : python p8_chaleur.py <dossier_tif> <commune.geojson> <arbres.json> <dossier_sortie>
"""
import json, sys, glob, os
import numpy as np
from PIL import Image
import rasterio
from rasterio.warp import reproject, Resampling
from rasterio.transform import from_origin
from scipy.ndimage import gaussian_filter, zoom, binary_dilation
from shapely.geometry import shape
from shapely import contains_xy

E0, N0 = 2592000.0, 1245000.0          # origine du repere local (x = E-E0, z = -(N-N0))
EMIN, EMAX, NMIN, NMAX = 2588750.0, 2595000.0, 1244000.0, 1249500.0
RES = 10.0
K_CANOPEE = 8.0                         # degC d'ecart surface entre plein ombrage et plein soleil (ordre de grandeur publie : 8-15)
SEUILS = [-2.0, 2.0, 5.0, 8.0]          # bornes des classes (degC, ecart a la mediane de la commune)
CLASSES = [  # du plus frais au plus chaud
    ('vert',   'Frais',              (46, 160, 67)),
    ('jaune',  'Modéré',             (240, 210, 40)),
    ('orange', 'Chaud',              (245, 140, 30)),
    ('rouge',  'Très chaud',         (220, 40, 35)),
    ('violet', 'Extrême (îlot)',     (130, 40, 160)),
]

def main(dossier, geojson, arbres_json, sortie):
    os.makedirs(sortie, exist_ok=True)
    nx, ny = int((EMAX - EMIN) / RES), int((NMAX - NMIN) / RES)
    tr = from_origin(EMIN, NMAX, RES, RES)
    ce = EMIN + (np.arange(nx) + 0.5) * RES
    cn = NMAX - (np.arange(ny) + 0.5) * RES
    EE, NN = np.meshgrid(ce, cn)

    gj = json.load(open(geojson, encoding='utf-8-sig'))
    if 'features' in gj: gj = gj['features'][0]
    poly = shape(gj.get('geometry', gj))
    dans = contains_xy(poly, EE, NN)
    dans_large = contains_xy(poly.buffer(150), EE, NN)

    # ---------- 1) temperatures de surface ----------
    scenes = json.load(open(os.path.join(dossier, 'scenes.json'), encoding='utf-8-sig'))
    if isinstance(scenes, dict): scenes = [scenes]
    anomalies, infos = [], []
    for s in scenes:
        f_st = os.path.join(dossier, s['id'] + '_ST_B10.tif')
        f_qa = os.path.join(dossier, s['id'] + '_QA_PIXEL.tif')
        if not (os.path.exists(f_st) and os.path.exists(f_qa)):
            print('  manque', s['id']); continue
        st = np.full((ny, nx), np.nan, np.float32)
        qa = np.zeros((ny, nx), np.uint16)
        with rasterio.open(f_st) as src:
            brut = src.read(1).astype(np.float32)
            brut[brut == 0] = np.nan
            reproject(brut, st, src_transform=src.transform, src_crs=src.crs, dst_transform=tr,
                      dst_crs='EPSG:2056', resampling=Resampling.bilinear, src_nodata=np.nan, dst_nodata=np.nan)
        with rasterio.open(f_qa) as src:
            reproject(src.read(1), qa, src_transform=src.transform, src_crs=src.crs, dst_transform=tr,
                      dst_crs='EPSG:2056', resampling=Resampling.nearest)
        tc = st * 0.00341802 + 149.0 - 273.15
        # bits QA : 0 remplissage, 1 nuage dilate, 2 cirrus, 3 nuage, 4 ombre de nuage, 5 neige
        mauvais = (qa & 0b111111) != 0
        mauvais = binary_dilation(mauvais, iterations=3)
        tc[mauvais | (qa == 0)] = np.nan
        part = np.isfinite(tc[dans]).mean()
        if part < 0.8:
            print(f"  {s['date']} ecarte (seulement {part:.0%} de la commune sans nuages)"); continue
        med = float(np.nanmedian(tc[dans]))
        anomalies.append(tc - med)
        infos.append({'date': s['date'], 'satellite': s['plateforme'], 'mediane_C': round(med, 1),
                      'p95_C': round(float(np.nanpercentile(tc[dans], 95)), 1),
                      'max_C': round(float(np.nanmax(tc[dans])), 1)})
        print(f"  {s['date']} {s['plateforme']}: mediane {med:.1f} C, 95e centile {infos[-1]['p95_C']} C")
    if not anomalies:
        sys.exit('Aucune scene exploitable')
    pile = np.stack(anomalies)
    anom = np.nanmean(pile, axis=0)
    # combler les rares trous par lissage
    trou = ~np.isfinite(anom)
    if trou.any():
        a0 = np.where(trou, 0, anom); w = gaussian_filter((~trou).astype(np.float32), 3)
        anom = np.where(trou, gaussian_filter(a0, 3) / np.maximum(w, 1e-3), anom)

    # ---------- 2) canopee a 1 m puis 10 m ----------
    arbres = json.load(open(arbres_json, encoding='utf-8'))
    pas = 1.0
    w1, h1 = int((EMAX - EMIN) / pas), int((NMAX - NMIN) / pas)
    can = np.zeros((h1, w1), np.uint8)
    gab = {}
    for a in arbres:
        x, z, r = a[0], a[2], a[4]
        e, n = x + E0, N0 - z
        ci, cj = int((e - EMIN) / pas), int((NMAX - n) / pas)
        rr = int(np.ceil(r))
        if rr not in gab:
            yy, xx = np.mgrid[-rr:rr + 1, -rr:rr + 1]
            gab[rr] = (xx * xx + yy * yy) <= r * r + 0.5
        m = gab[rr]
        i0, i1, j0, j1 = ci - rr, ci + rr + 1, cj - rr, cj + rr + 1
        if i0 < 0 or j0 < 0 or i1 > w1 or j1 > h1: continue
        can[j0:j1, i0:i1] |= m
    f = int(RES / pas)
    can10 = can.reshape(ny, f, nx, f).mean(axis=(1, 3)).astype(np.float32)
    can_fin = gaussian_filter(can10, 0.8)            # l'ombre deborde un peu des couronnes
    can_large = gaussian_filter(can10, 4.0)          # echelle du capteur thermique (~100 m)

    indice = anom + K_CANOPEE * (can_large - can_fin)
    indice = gaussian_filter(indice, 0.6)

    # ---------- 3) classes, sur une grille a 5 m (rendu plus doux) ----------
    ind5 = zoom(indice, 2, order=1)
    dans5 = zoom(dans_large.astype(np.uint8), 2, order=0).astype(bool)
    cl = np.digitize(ind5, SEUILS)                    # 0 = vert ... 4 = violet
    rgba = np.zeros(cl.shape + (4,), np.uint8)
    for k, (_, _, c) in enumerate(CLASSES):
        rgba[cl == k, :3] = c
    rgba[..., 3] = np.where(dans5, 255, 0)
    Image.fromarray(rgba, 'RGBA').save(os.path.join(sortie, 'chaleur.png'), optimize=True)

    parts = [float((cl[dans5] == k).mean()) for k in range(5)]
    meta = {
        'emprise_lv95': [EMIN, NMIN, EMAX, NMAX],
        'emprise_locale': {'x0': EMIN - E0, 'x1': EMAX - E0, 'z0': -(NMAX - N0), 'z1': -(NMIN - N0)},
        'resolution_m': RES / 2,
        'seuils_C': SEUILS,
        'classes': [{'couleur': c[0], 'nom': c[1], 'rgb': list(c[2]), 'part': round(p, 3)} for c, p in zip(CLASSES, parts)],
        'scenes': infos,
        'k_canopee_C': K_CANOPEE,
        'canopee_commune': round(float(can10[dans].mean()), 3),
        'methode': "Ecart de la temperature de surface a la mediane de la commune, moyenne de jours d'ete sans nuages "
                   "(Landsat 8/9, ~100 m), affine a 10 m avec la couverture des arbres (LiDAR swisstopo).",
        'sources': ["Temperature de surface : Landsat 8/9 Collection 2 Level-2, USGS, via Microsoft Planetary Computer",
                    "Canopee : arbres detectes dans swissSURFACE3D (LiDAR) (c) swisstopo"],
    }
    json.dump(meta, open(os.path.join(sortie, 'chaleur.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('Parts des classes (vert -> violet):', ' '.join(f'{p:.0%}' for p in parts))
    np.save(os.path.join(sortie, '_indice.npy'), indice)

if __name__ == '__main__':
    main(*sys.argv[1:5])
