# Analisa só as demos escolhidas e guarda tudo numa pasta com a data de hoje.
# Uso (no PowerShell, dentro desta pasta):
#   .\analisar_novas.ps1                      -> só lista as 10 demos mais recentes (data, mapa, wingman ou não)
#   .\analisar_novas.ps1 -Ultimas 3           -> analisa as 3 demos mais recentes
#   .\analisar_novas.ps1 -Demos match730_A.dem,match730_B.dem   -> analisa só essas (nome ou caminho)
#   .\analisar_novas.ps1 -Todas -SteamId <Steam64> -Replays .\Amigo\replays -Destino .\Amigo\relatorios
# O SteamId e a pasta de replays padrão vêm do config.json (copie o config.exemplo.json).
param(
    [string]$SteamId,     # padrão: steamId do config.json
    [string]$Replays,     # padrão: replays do config.json
    [string]$Destino = (Join-Path $PSScriptRoot 'relatorios'),
    [string[]]$Demos,     # nomes ou caminhos das demos a analisar
    [int]$Ultimas = 0,    # analisa as N demos mais recentes
    [switch]$Todas        # analisa todas as demos da pasta
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8   # sem isso os acentos do Python chegam quebrados no resumo.txt
$aqui = $PSScriptRoot
$py   = Join-Path $aqui '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Ambiente Python não encontrado. Siga a instalação do README.md.' }

$arquivoConfig = Join-Path $aqui 'config.json'
if (Test-Path $arquivoConfig) {
    $config = Get-Content $arquivoConfig -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $SteamId) { $SteamId = $config.steamId }
    if (-not $Replays) { $Replays = $config.replays }
}
if (-not $SteamId -or -not $Replays) {
    throw 'Informe -SteamId e -Replays, ou copie config.exemplo.json para config.json e preencha os dois.'
}
if (-not (Test-Path $Replays)) { throw "Pasta de replays não encontrada: $Replays" }
$env:CS2_STEAMID = $SteamId

$escolhas = @([bool]$Demos, ($Ultimas -gt 0), $Todas.IsPresent) | Where-Object { $_ }
if ($escolhas.Count -gt 1) { throw 'Use só uma opção: -Demos, -Ultimas ou -Todas.' }

if ($Demos) {
    $arquivos = foreach ($d in $Demos) {
        $c = if (Test-Path $d) { $d } else { Join-Path $Replays $d }
        if (-not (Test-Path $c)) { throw "Demo não encontrada: $d" }
        (Resolve-Path $c).Path
    }
} elseif ($Ultimas -gt 0) {
    $arquivos = Get-ChildItem $Replays -Filter *.dem | Sort-Object LastWriteTime -Descending |
        Select-Object -First $Ultimas | Sort-Object LastWriteTime, Name | ForEach-Object FullName   # ordem cronológica
} elseif ($Todas) {
    $arquivos = Get-ChildItem $Replays -Filter *.dem | ForEach-Object FullName
} else {
    Write-Host "Demos mais recentes em $Replays (escolha com -Ultimas N ou -Demos nome1,nome2):`n"
    & $py -I -X utf8 (Join-Path $aqui 'scripts\listar_demos.py') $Replays 10
    exit 0
}
$arquivos = @($arquivos)   # garante lista mesmo com uma demo só
if (-not $arquivos) { Write-Host "Nenhuma demo em $Replays"; exit 1 }

$saida = Join-Path $Destino ("analise_" + (Get-Date -Format 'yyyy-MM-dd'))
if (Test-Path $saida) { $saida += '_' + (Get-Date -Format 'HHmm') }   # não sobrescreve a análise anterior do dia
New-Item -ItemType Directory -Force $saida | Out-Null
Write-Host "$(@($arquivos).Count) demo(s). Analisando o jogador $SteamId..."

& $py -I -X utf8 (Join-Path $aqui 'scripts\analisar.py') @arquivos (Join-Path $saida 'analise.json')
if ($LASTEXITCODE) { throw 'Falha em analisar.py' }
& $py -I -X utf8 (Join-Path $aqui 'scripts\mapas.py') @arquivos $saida
if ($LASTEXITCODE) { throw 'Falha em mapas.py' }
& $py -I -X utf8 (Join-Path $aqui 'scripts\resumo.py') (Join-Path $saida 'analise.json') $arquivoConfig | Tee-Object (Join-Path $saida 'resumo.txt')

Write-Host "`nPronto. Abra a pasta: $saida"
