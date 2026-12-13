@echo off
chcp 65001 >nul
echo Delemont3D - construction de la ville 3D (commune)
echo Necessite Python 3 et : pip install numpy scipy rasterio laspy lazrs pyproj shapely lxml pillow mapbox_earcut
py -3 "%~dp0scripts\traitement\construire.py" commune
pause
