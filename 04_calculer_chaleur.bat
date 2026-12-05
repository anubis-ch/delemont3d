@echo off
cd /d "%~dp0"
echo Calcul de la carte canicule (necessite les temperatures telechargees par 03_telecharger_chaleur.bat)
py -3 -m pip install --quiet rasterio pyproj shapely scipy pillow numpy
py -3 scripts\traitement\p8_chaleur.py data\brut\chaleur data\brut\commune\commune.geojson web\data\commune\arbres.json web\data\chaleur
pause
