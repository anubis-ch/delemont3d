# Delémont 3D

Visite en 3D de toute la commune de Delémont (Jura, Suisse), dans le navigateur :
bâtiments avec façades, relief, orthophotos, 107 000 arbres détectés par LiDAR,
recherche de rues, mode piéton, soleil réglable heure par heure et carte des
îlots de chaleur en été.

**Voir en ligne :** https://VOTRE-NOM.github.io/delemont3d/
(remplacer `VOTRE-NOM` par le nom du compte GitHub)

## Utilisation

- Souris : clic gauche = déplacer · clic droit = pivoter · molette = zoom · double-clic = aller à ce point
- **À pied** : Z Q S D ou flèches pour marcher, Maj pour courir
- **Îlots de chaleur** : colore le sol et les toits du violet (le plus chaud) au vert (le plus frais).
  Ajouter `?chaleur=1` à l'adresse pour l'afficher dès l'ouverture.

Un ordinateur est conseillé : la ville se charge par morceaux (environ 170 Mo au total).

## Carte canicule : méthode

Écart de la température de surface à la médiane de la commune, en moyenne sur
6 journées d'été sans nuages (2022–2026, satellites Landsat 8/9, résolution ~100 m),
affiné à 10 m avec la couverture des arbres (LiDAR swisstopo). Classes :
violet > +8 °C, rouge +5 à +8 °C, orange +2 à +5 °C, jaune −2 à +2 °C, vert < −2 °C.
Il s'agit de la température du sol et des toits, pas de l'air : indicatif.

## Reconstruire les données (Windows)

Prérequis : Windows 10/11, Python 3, environ 12 Go d'espace disque.

1. `01_telecharger_commune.bat` : télécharge les données swisstopo et OpenStreetMap (~9,5 Go)
2. `02_construire_commune.bat` : construit la ville 3D (bâtiments, arbres, façades, morceaux)
3. `03_telecharger_chaleur.bat` puis `04_calculer_chaleur.bat` : carte canicule
4. `voir_en_local.bat` : ouvre la visionneuse sur http://localhost:8080

`scripts/traitement/p7_paquets.py` regroupe les morceaux en paquets compacts
pour la mise en ligne (c'est cette version qui se trouve dans `web/data/`).

## Licences

- **Code** (scripts, visionneuse) : [Apache 2.0](LICENSE)
- **Données** dans `web/data/` : pas sous Apache 2.0, voir [NOTICE](NOTICE)
  - Source : Office fédéral de topographie swisstopo (géodonnées OGD)
  - © contributeurs OpenStreetMap, ODbL 1.0
  - Landsat : courtesy of the U.S. Geological Survey

Projet de Johan Pidoux, Delémont.
