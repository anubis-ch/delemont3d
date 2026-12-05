# =====================================================================
#  Delemont3D - Etape 1 : telechargement des donnees
#  Sources : swisstopo (API STAC officielle) + OpenStreetMap
#  Zones :  -Zone pilote   (Vieille Ville + gare, ~0,8 Go)
#           -Zone commune  (toute la commune + relief environnant, ~6-8 Go)
#  Le script LISTE d'abord les fichiers et leur taille, puis demande
#  confirmation (sauf avec -Oui).
# =====================================================================
param(
    [ValidateSet('pilote', 'commune')][string]$Zone = 'pilote',
    [switch]$Oui
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Racine = Split-Path -Parent $PSScriptRoot
$DossierBrut = Join-Path $Racine "data\brut\$Zone"
New-Item -ItemType Directory -Force -Path $DossierBrut | Out-Null
$Stac = 'https://data.geo.admin.ch/api/stac/v0.9'
$UA = 'Delemont3D/1.0 (projet personnel)'

function Format-Taille([int64]$Octets) {
    if ($Octets -lt 0) { return '?' }
    if ($Octets -ge 1GB) { return ('{0:N2} Go' -f ($Octets / 1GB)) }
    return ('{0:N0} Mo' -f ($Octets / 1MB))
}

# ------------------------------------------------------------------ zones
if ($Zone -eq 'pilote') {
    $TuilesHD = @('2592-1245', '2592-1246', '2593-1245', '2593-1246')
    $BBoxHD = '7.34,47.36,7.35,47.37'
    $TuilesCtx = @()
    $BBoxCtx = $null
} else {
    # contour officiel de la commune (swissBOUNDARIES3D) via l'API de geo.admin.ch
    Write-Host 'Contour de la commune de Delemont...'
    $u = 'https://api3.geo.admin.ch/rest/services/api/MapServer/identify?geometry=2593300,1245600&geometryType=esriGeometryPoint' +
         '&layers=all:ch.swisstopo.swissboundaries3d-gemeinde-flaeche.fill&mapExtent=2585000,1241000,2598000,1253000&imageDisplay=1000,1000,96' +
         '&tolerance=0&returnGeometry=true&geometryFormat=geojson&sr=2056'
    $rep = Invoke-RestMethod -Uri $u -UseBasicParsing -UserAgent $UA
    $feat = @($rep.results) | Select-Object -First 1
    $feat | ConvertTo-Json -Depth 30 | Set-Content -Path (Join-Path $DossierBrut 'commune.geojson') -Encoding UTF8
    $geom = $feat.geometry
    $anneaux = @()
    if ($geom.type -eq 'Polygon') { $anneaux += , @($geom.coordinates[0]) }
    else { foreach ($p in $geom.coordinates) { $anneaux += , @($p[0]) } }
    Write-Host "  contour : $($anneaux.Count) partie(s), $(@($anneaux[0]).Count) sommets"

    function Dans-Polygone([double]$x, [double]$y) {
        foreach ($ring in $anneaux) {
            $dedans = $false; $n = $ring.Count; $j = $n - 1
            for ($i = 0; $i -lt $n; $i++) {
                $xi = [double]$ring[$i][0]; $yi = [double]$ring[$i][1]; $xj = [double]$ring[$j][0]; $yj = [double]$ring[$j][1]
                if ((($yi -gt $y) -ne ($yj -gt $y)) -and ($x -lt ($xj - $xi) * ($y - $yi) / ($yj - $yi) + $xi)) { $dedans = -not $dedans }
                $j = $i
            }
            if ($dedans) { return $true }
        }
        return $false
    }
    $xs = @(); $ys = @()
    foreach ($ring in $anneaux) { foreach ($pt in $ring) { $xs += [double]$pt[0]; $ys += [double]$pt[1] } }
    $xmin = ($xs | Measure-Object -Minimum).Minimum; $xmax = ($xs | Measure-Object -Maximum).Maximum
    $ymin = ($ys | Measure-Object -Minimum).Minimum; $ymax = ($ys | Measure-Object -Maximum).Maximum
    Write-Host ("  emprise E {0:N0}-{1:N0}  N {2:N0}-{3:N0}" -f $xmin, $xmax, $ymin, $ymax)
    # tuiles 1 km qui touchent la commune (echantillonnage tous les 100 m + sommets du contour)
    $TuilesHD = @()
    for ($e = [math]::Floor($xmin / 1000); $e -le [math]::Floor($xmax / 1000); $e++) {
        for ($n = [math]::Floor($ymin / 1000); $n -le [math]::Floor($ymax / 1000); $n++) {
            $touche = $false
            foreach ($ring in $anneaux) { foreach ($pt in $ring) { if ([math]::Floor($pt[0] / 1000) -eq $e -and [math]::Floor($pt[1] / 1000) -eq $n) { $touche = $true; break } }; if ($touche) { break } }
            if (-not $touche) {
                for ($a = 100; $a -lt 1000 -and -not $touche; $a += 200) { for ($b = 100; $b -lt 1000; $b += 200) { if (Dans-Polygone ($e * 1000 + $a) ($n * 1000 + $b)) { $touche = $true; break } } }
            }
            if ($touche) { $TuilesHD += "$e-$n" }
        }
    }
    Write-Host "  $($TuilesHD.Count) tuiles de 1 km touchent la commune"
    # anneau de contexte (relief + photo a 2 m) : 3 km autour
    $TuilesCtx = @()
    for ($e = [math]::Floor($xmin / 1000) - 3; $e -le [math]::Floor($xmax / 1000) + 3; $e++) {
        for ($n = [math]::Floor($ymin / 1000) - 3; $n -le [math]::Floor($ymax / 1000) + 3; $n++) { $TuilesCtx += "$e-$n" }
    }
    $BBoxHD = '7.28,47.335,7.415,47.405'
    $BBoxCtx = '7.20,47.30,7.50,47.44'
}

# ------------------------------------------------------------- produits
$Produits = @(
    @{ Nom = 'Batiments 3D (CityGML)'; Collection = 'ch.swisstopo.swissbuildings3d_3_0'; Dossier = 'batiments';  Motif = '\.citygml\.zip$';      Secours = '\.gdb\.zip$'; Tuiles = $null;     BBox = $BBoxHD },
    @{ Nom = 'Relief MNT 0,5 m';        Collection = 'ch.swisstopo.swissalti3d';          Dossier = 'relief';     Motif = '_0\.5_2056_5728\.tif$'; Secours = $null;         Tuiles = $TuilesHD; BBox = $BBoxHD },
    @{ Nom = 'Orthophoto 10 cm';        Collection = 'ch.swisstopo.swissimage-dop10';     Dossier = 'orthophoto'; Motif = '_0\.1_2056\.tif$';      Secours = $null;         Tuiles = $TuilesHD; BBox = $BBoxHD },
    @{ Nom = 'LiDAR (nuage de points)'; Collection = 'ch.swisstopo.swisssurface3d';       Dossier = 'lidar';      Motif = '\.(las\.zip|laz)$';     Secours = $null;         Tuiles = $TuilesHD; BBox = $BBoxHD }
)
if ($BBoxCtx) {
    $Produits += @{ Nom = 'Relief 2 m (environs)';      Collection = 'ch.swisstopo.swissalti3d';      Dossier = 'contexte_relief'; Motif = '_2_2056_5728\.tif$'; Secours = $null; Tuiles = $TuilesCtx; BBox = $BBoxCtx }
    $Produits += @{ Nom = 'Orthophoto 2 m (environs)';  Collection = 'ch.swisstopo.swissimage-dop10'; Dossier = 'contexte_photo';  Motif = '_2_2056\.tif$';      Secours = $null; Tuiles = $TuilesCtx; BBox = $BBoxCtx }
}

function Get-StacItems([string]$Collection, [string]$BBox) {
    $url = "$Stac/collections/$Collection/items?bbox=$BBox&limit=100"
    $items = @()
    while ($url) {
        $r = Invoke-RestMethod -Uri $url -UseBasicParsing -UserAgent $UA
        $items += @($r.features)
        $next = @($r.links | Where-Object { $_.rel -eq 'next' }) | Select-Object -First 1
        if ($next) { $url = $next.href } else { $url = $null }
    }
    return $items
}
function Find-Asset($Item, [string]$Motif) {
    if (-not $Motif) { return $null }
    foreach ($p in $Item.assets.PSObject.Properties) { if ($p.Name -match $Motif) { return $p.Value.href } }
    return $null
}
function Get-Taille([string]$Url) {
    try { $h = Invoke-WebRequest -Uri $Url -Method Head -UseBasicParsing -UserAgent $UA; return [int64](@($h.Headers['Content-Length'])[0]) } catch { return [int64]-1 }
}

Write-Host ''
Write-Host "=== Delemont3D - Etape 1 : recherche des fichiers (zone $Zone) ===" -ForegroundColor Cyan
$Liste = @()
foreach ($prod in $Produits) {
    Write-Host "Recherche : $($prod.Nom)..."
    $candidats = @()
    foreach ($it in (Get-StacItems $prod.Collection $prod.BBox)) {
        if ($it.id -notmatch '_(\d{4})_(\d{4}-\d+)$') { continue }
        $annee = [int]$Matches[1]; $tuile = $Matches[2]
        if ($prod.Tuiles -and ($prod.Tuiles -notcontains $tuile)) { continue }
        $href = Find-Asset $it $prod.Motif; $prio = 1
        if (-not $href) { $href = Find-Asset $it $prod.Secours; $prio = 0 }
        if (-not $href) { continue }
        $candidats += [pscustomobject]@{ Tuile = $tuile; Annee = $annee; Prio = $prio; Url = $href }
    }
    foreach ($g in ($candidats | Group-Object Tuile)) {
        $best = $g.Group | Sort-Object -Property @{ Expression = 'Prio'; Descending = $true }, @{ Expression = 'Annee'; Descending = $true } | Select-Object -First 1
        $fichier = Split-Path -Leaf $best.Url
        $Liste += [pscustomobject]@{ Produit = $prod.Nom; Tuile = $best.Tuile; Annee = $best.Annee; Fichier = $fichier; Taille = [int64]-1
                                     Url = $best.Url; Dest = (Join-Path (Join-Path $DossierBrut $prod.Dossier) $fichier) }
    }
}
if ($Liste.Count -eq 0) { Write-Host 'Aucun fichier trouve. Verifie la connexion internet.' -ForegroundColor Red; exit 1 }
Write-Host "Mesure de la taille de $($Liste.Count) fichiers..."
foreach ($f in $Liste) { $f.Taille = Get-Taille $f.Url }

$Liste | Group-Object Produit | ForEach-Object {
    [pscustomobject]@{ Produit = $_.Name; Fichiers = $_.Count; Taille = Format-Taille (($_.Group | Measure-Object Taille -Sum).Sum) }
} | Format-Table -AutoSize | Out-String -Width 200 | Write-Host

$aFaire = @($Liste | Where-Object { -not ((Test-Path $_.Dest) -and ((Get-Item $_.Dest).Length -eq $_.Taille)) })
$total = ($aFaire | Measure-Object -Property Taille -Sum).Sum; if (-not $total) { $total = 0 }
Write-Host "Fichiers : $($Liste.Count)  |  deja presents : $($Liste.Count - $aFaire.Count)  |  a telecharger : $(Format-Taille $total)" -ForegroundColor Yellow
$drive = (Get-Item $Racine).PSDrive
Write-Host ("Espace libre sur {0}: {1}" -f $drive.Name, (Format-Taille ([int64]$drive.Free)))
if ($Oui) { $rep = 'O'; Write-Host 'Lancement automatique (-Oui).' } else { $rep = Read-Host 'Lancer le telechargement ? (O/N)' }
if ($rep -notmatch '^[oOyY]') { Write-Host 'Annule, rien n''a ete telecharge.'; exit 0 }

$i = 0
foreach ($f in $aFaire) {
    $i++
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $f.Dest) | Out-Null
    Write-Host ("[{0}/{1}] {2}  ({3})" -f $i, $aFaire.Count, $f.Fichier, (Format-Taille $f.Taille))
    if ($Oui) { $prog = '-sS' } else { $prog = '-#' }
    & curl.exe -L --fail --retry 3 --retry-delay 5 -C - $prog -A $UA -o $f.Dest $f.Url
    if ($LASTEXITCODE -ne 0) { Write-Host "  ERREUR sur $($f.Fichier) (code $LASTEXITCODE). Relance le script : il reprendra." -ForegroundColor Red }
}

# ------------------------------------------------------- OpenStreetMap
$dossierOsm = Join-Path $DossierBrut 'osm'
New-Item -ItemType Directory -Force -Path $dossierOsm | Out-Null
$b = $BBoxHD.Split(',') | ForEach-Object { [double]::Parse($_, [Globalization.CultureInfo]::InvariantCulture) }
# decoupe en 3 x 3 (l'API OSM limite le nombre de points par requete)
$nx = 1; if ($Zone -eq 'commune') { $nx = 3 }
$k = 0
for ($ix = 0; $ix -lt $nx; $ix++) {
    for ($iy = 0; $iy -lt $nx; $iy++) {
        $k++
        $w = $b[0] + ($b[2] - $b[0]) * $ix / $nx; $e2 = $b[0] + ($b[2] - $b[0]) * ($ix + 1) / $nx
        $s = $b[1] + ($b[3] - $b[1]) * $iy / $nx; $n2 = $b[1] + ($b[3] - $b[1]) * ($iy + 1) / $nx
        $bb = [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0:F5},{1:F5},{2:F5},{3:F5}', $w, $s, $e2, $n2)
        $sortie = Join-Path $dossierOsm "osm_${Zone}_$k.osm"
        if ((Test-Path $sortie) -and ((Get-Item $sortie).Length -gt 10000)) { continue }
        Write-Host "OpenStreetMap $k/$($nx * $nx)..."
        & curl.exe -sS --fail -A $UA -o $sortie "https://api.openstreetmap.org/api/0.6/map?bbox=$bb"
        if ($LASTEXITCODE -ne 0) { Write-Host "  ERREUR OpenStreetMap (code $LASTEXITCODE). Relance le script plus tard." -ForegroundColor Red }
        Start-Sleep -Seconds 2
    }
}

$Liste | Select-Object Produit, Tuile, Annee, Fichier, Taille, Url | Export-Csv -Path (Join-Path $DossierBrut 'inventaire.csv') -NoTypeInformation -Encoding UTF8
@"
Sources des donnees - Delemont3D ($Zone)
Telechargement : $(Get-Date -Format 'yyyy-MM-dd HH:mm')
- Batiments 3D, relief, orthophoto, LiDAR, limites communales : (c) swisstopo - utilisation libre, source a citer
- Routes, mobilier urbain, lieux : (c) contributeurs OpenStreetMap - licence ODbL
"@ | Set-Content -Path (Join-Path $DossierBrut 'SOURCES.txt') -Encoding UTF8
Write-Host ''
Write-Host "Termine. Donnees dans : $DossierBrut" -ForegroundColor Green
