# =====================================================================
#  Delemont3D - temperatures de surface en ete (Landsat 8/9, Collection 2 niveau 2)
#  Source : USGS Landsat via le catalogue libre du Microsoft Planetary Computer
#  Telecharge la bande de temperature (ST_B10) et le masque qualite (QA_PIXEL)
#  des meilleures journees d'ete sans nuages au-dessus de Delemont.
# =====================================================================
param([int]$NbScenes = 6, [switch]$Oui)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Racine = Split-Path -Parent $PSScriptRoot
$Dossier = Join-Path $Racine 'data\brut\chaleur'
New-Item -ItemType Directory -Force -Path $Dossier | Out-Null
$UA = 'Delemont3D/1.0 (projet personnel)'

Write-Host 'Recherche des images Landsat d''ete sans nuages au-dessus de Delemont...' -ForegroundColor Cyan
$corps = @{
    collections = @('landsat-c2-l2')
    bbox        = @(7.29, 47.34, 7.41, 47.40)
    datetime    = '2021-06-01T00:00:00Z/2026-09-15T00:00:00Z'
    query       = @{ 'eo:cloud_cover' = @{ lt = 15 }; platform = @{ in = @('landsat-8', 'landsat-9') } }
    limit       = 200
} | ConvertTo-Json -Depth 6
$rep = Invoke-RestMethod -Method Post -Uri 'https://planetarycomputer.microsoft.com/api/stac/v1/search' -ContentType 'application/json' -Body $corps -UserAgent $UA
$scenes = @($rep.features | Where-Object {
    $m = ([datetime]$_.properties.datetime).Month
    $m -ge 6 -and $m -le 8 -and $_.assets.lwir11
} | Sort-Object { [double]$_.properties.'eo:cloud_cover' } | Select-Object -First $NbScenes)
if ($scenes.Count -eq 0) { Write-Host 'Aucune image trouvee.' -ForegroundColor Red; exit 1 }

$jeton = (Invoke-RestMethod -Uri 'https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2' -UserAgent $UA).token
$liste = @()
foreach ($s in $scenes) {
    $date = ([datetime]$s.properties.datetime).ToString('yyyy-MM-dd')
    Write-Host ("  {0}  {1}  nuages {2:N1} %" -f $date, $s.properties.platform, [double]$s.properties.'eo:cloud_cover')
    $liste += [pscustomobject]@{ id = $s.id; date = $date; plateforme = $s.properties.platform; nuages = $s.properties.'eo:cloud_cover'
                                 st = $s.assets.lwir11.href; qa = $s.assets.qa_pixel.href }
}
$liste | ConvertTo-Json | Set-Content -Path (Join-Path $Dossier 'scenes.json') -Encoding UTF8
Write-Host "$($liste.Count) scenes (environ 60 a 100 Mo chacune)." -ForegroundColor Yellow
if (-not $Oui) { $r = Read-Host 'Telecharger ? (O/N)'; if ($r -notmatch '^[oOyY]') { exit 0 } }

foreach ($s in $liste) {
    foreach ($b in @(@{ n = 'ST_B10'; u = $s.st }, @{ n = 'QA_PIXEL'; u = $s.qa })) {
        $dest = Join-Path $Dossier ("{0}_{1}.tif" -f $s.id, $b.n)
        if ((Test-Path $dest) -and ((Get-Item $dest).Length -gt 100000)) { continue }
        Write-Host "  $($s.date) $($b.n)..."
        & curl.exe -sS -L --fail --retry 3 -A $UA -o $dest ($b.u + '?' + $jeton)
        if ($LASTEXITCODE -ne 0) { Write-Host "  ERREUR ($LASTEXITCODE)" -ForegroundColor Red }
    }
}
@"
Temperatures de surface : Landsat 8/9 Collection 2 Level-2 (ST_B10), courtesy of the U.S. Geological Survey,
via Microsoft Planetary Computer. Telechargement : $(Get-Date -Format 'yyyy-MM-dd HH:mm')
"@ | Set-Content -Path (Join-Path $Dossier 'SOURCES.txt') -Encoding UTF8
Write-Host 'Termine.' -ForegroundColor Green
