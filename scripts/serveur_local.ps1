# =====================================================================
#  Delemont3D - petit serveur web local pour ouvrir la visionneuse
#  (les navigateurs refusent de charger les modeles 3D depuis un simple fichier)
#  Ferme cette fenetre pour arreter le serveur.
# =====================================================================
param([int]$Port = 8080)

$Racine = [IO.Path]::GetFullPath((Join-Path (Split-Path -Parent $PSScriptRoot) 'web'))
$Mime = @{
    '.html' = 'text/html; charset=utf-8'; '.js' = 'text/javascript; charset=utf-8'; '.json' = 'application/json; charset=utf-8'
    '.glb' = 'model/gltf-binary'; '.jpg' = 'image/jpeg'; '.png' = 'image/png'; '.css' = 'text/css'; '.ico' = 'image/x-icon'
}

$ecoute = New-Object System.Net.HttpListener
foreach ($p in $Port..($Port + 10)) {
    try {
        $ecoute = New-Object System.Net.HttpListener
        $ecoute.Prefixes.Add("http://localhost:$p/")
        $ecoute.Start()
        $Port = $p
        break
    } catch { $ecoute = $null }
}
if (-not $ecoute) { Write-Host 'Impossible de demarrer le serveur (ports 8080-8090 occupes).' -ForegroundColor Red; Read-Host 'Entree pour fermer'; exit 1 }

$url = "http://localhost:$Port/"
Write-Host ''
Write-Host "  Delemont 3D est ouvert dans ton navigateur : $url" -ForegroundColor Green
Write-Host '  Laisse cette fenetre ouverte pendant la visite. Ferme-la pour arreter.'
Write-Host ''
Start-Process $url

while ($ecoute.IsListening) {
    try {
        $ctx = $ecoute.GetContext()
        $chemin = [Uri]::UnescapeDataString($ctx.Request.Url.AbsolutePath.TrimStart('/'))
        if ($chemin -eq '') { $chemin = 'index.html' }
        $fichier = [IO.Path]::GetFullPath((Join-Path $Racine $chemin))
        $rep = $ctx.Response
        if ($fichier.StartsWith($Racine.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $fichier -PathType Leaf)) {
            $octets = [IO.File]::ReadAllBytes($fichier)
            $ext = [IO.Path]::GetExtension($fichier).ToLower()
            if ($Mime.ContainsKey($ext)) { $rep.ContentType = $Mime[$ext] } else { $rep.ContentType = 'application/octet-stream' }
            $rep.ContentLength64 = $octets.Length
            $rep.OutputStream.Write($octets, 0, $octets.Length)
        } else {
            $rep.StatusCode = 404
        }
        $rep.Close()
    } catch {
        # navigateur qui ferme une connexion en cours : on continue
    }
}
