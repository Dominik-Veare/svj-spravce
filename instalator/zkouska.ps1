# Zkouška instalátoru na čistém počítači (GitHub Actions): instalace, spuštění, aktualizace, odinstalace.
# NESPOUŠTĚT na počítači, kde aplikaci opravdu používáte.
param([Parameter(Mandatory)][string]$Instalator)
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'Zkouška je určená jen pro GitHub Actions.' }
$app = "$env:LOCALAPPDATA\Programs\SVJ Spravce"
$data = "$env:LOCALAPPDATA\SVJ Spravce\data"

function Install-App {
    $p = Start-Process $Instalator '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=plocha' -Wait -PassThru
    if ($p.ExitCode) { throw "Instalace skončila kódem $($p.ExitCode)" }
}
function Test-App([string]$Nazev) {
    $p = Start-Process "$app\SVJ-Spravce.exe" -PassThru
    try {
        foreach ($i in 1..60) {
            Start-Sleep 1
            $c = Get-NetTCPConnection -State Listen -OwningProcess $p.Id -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($c) { break }
        }
        if (-not $c) { Get-Content "$data\logs\aplikace.log" -ErrorAction SilentlyContinue; throw 'Aplikace nenaběhla' }
        $url = "http://127.0.0.1:$($c.LocalPort)"
        if ((Invoke-WebRequest $url -UseBasicParsing).StatusCode -ne 200) { throw 'Stránka se nenačetla' }
        $svj = Invoke-RestMethod "$url/api/svj"
        if ($Nazev -and $svj.name -ne $Nazev) { throw "Data se neuchovala: '$($svj.name)'" }
        foreach ($i in 1..30) { $p.Refresh(); if ($p.MainWindowTitle) { break }; Start-Sleep 1 }
        if ($p.MainWindowTitle -ne 'SVJ Správce') { throw "Okno se neotevřelo: '$($p.MainWindowTitle)'" }
        if (-not $Nazev) {
            $svj.name = 'Zkouska'
            $body = [Text.Encoding]::UTF8.GetBytes(($svj | ConvertTo-Json -Depth 5))
            Invoke-RestMethod "$url/api/svj" -Method Put -Body $body -ContentType 'application/json' | Out-Null
        }
    } finally {
        if (-not $p.HasExited) { $null = $p.CloseMainWindow(); if (-not $p.WaitForExit(15000)) { $p.Kill(); $p.WaitForExit() } }
    }
}

Install-App
Test-App
if (-not (Test-Path "$data\svj_data.db")) { throw 'Databáze není ve složce s daty' }
Install-App
Test-App 'Zkouska'
$u = Start-Process "$app\unins000.exe" '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
foreach ($i in 1..20) { if (-not (Test-Path "$app\SVJ-Spravce.exe")) { break }; Start-Sleep 1 }
if (Test-Path "$app\SVJ-Spravce.exe") { throw 'Odinstalace nechala program na disku' }
if (-not (Test-Path "$data\svj_data.db")) { throw 'Odinstalace smazala data!' }
'Instalace, spuštění, aktualizace i odinstalace v pořádku, data zůstala.'
