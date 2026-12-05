"""Delemont3D - construit la ville 3D a partir des donnees telechargees.

    python construire.py pilote      (Vieille Ville + gare)
    python construire.py commune     (toute la commune + environs)

Prerequis Python : pip install numpy scipy rasterio laspy lazrs pyproj shapely lxml pillow mapbox_earcut
"""
import os, subprocess, sys, time

zone = sys.argv[1] if len(sys.argv) > 1 else 'pilote'
ici = os.path.dirname(os.path.abspath(__file__))
env = dict(os.environ, D3D_ZONE=zone)
if 'D3D_RACINE' not in env:
    env['D3D_RACINE'] = os.path.abspath(os.path.join(ici, '..', '..'))
etapes = [('Batiments 3D', 'p1_batiments.py'), ('Arbres (LiDAR)', 'p2_arbres.py'), ('OpenStreetMap', 'p3_osm.py'),
          ('Atlas de facades', 'p4_facades.py'), ('Morceaux de ville', 'p5_morceaux.py'), ("Vue d'ensemble", 'p6_apercu.py')]
t0 = time.time()
for nom, script in etapes:
    print(f'\n=== {nom} ({script}) ===', flush=True)
    r = subprocess.run([sys.executable, os.path.join(ici, script)], env=env, cwd=ici)
    if r.returncode != 0:
        print(f'ERREUR a l\'etape {nom}. Arret.')
        sys.exit(r.returncode)
print(f'\nVille "{zone}" construite en {time.time() - t0:.0f} s. Ouvre voir_en_local.bat pour la visiter.')
