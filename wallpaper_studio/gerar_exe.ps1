# Gera WallpaperStudio.exe (PyInstaller --onefile --windowed) com a versao de APP_VERSAO nas propriedades.
# Recusa gerar se o numero de versao ja foi usado (regra do CLAUDE.md). Rode so depois do Tester passar.
$ErrorActionPreference = "Stop"
$pasta = $PSScriptRoot
$py = "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"
$ico = Join-Path $pasta "wallpaper_engine_macos_bigsur_icon_189566.ico"
$main = Join-Path $pasta "main.py"
$m = Select-String -Path $main -Pattern '^APP_VERSAO\s*=\s*"(\d+)\.(\d+)\.(\d+)"' | Select-Object -First 1
if (-not $m) { throw "APP_VERSAO nao encontrada em main.py" }
$v = $m.Matches[0].Groups[1].Value, $m.Matches[0].Groups[2].Value, $m.Matches[0].Groups[3].Value
$versao = $v -join "."
$hist = Join-Path $pasta "testes\logs\HISTORICO_VERSOES.md"
if ((Test-Path $hist) -and (Select-String -Path $hist -SimpleMatch "## v$versao " -Quiet)) {
    throw "A versao $versao ja foi gerada (HISTORICO_VERSOES.md). Aumente APP_VERSAO."
}
$tmp = Join-Path $env:TEMP "wallpaper_studio_build"
New-Item -ItemType Directory -Force $tmp | Out-Null
$ver = Join-Path $tmp "version_info.txt"
$t = "($($v[0]), $($v[1]), $($v[2]), 0)"
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=$t, prodvers=$t, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041604B0', [
      StringStruct('CompanyName', 'Gian'),
      StringStruct('FileDescription', 'Wallpaper Studio'),
      StringStruct('FileVersion', '$versao'),
      StringStruct('InternalName', 'WallpaperStudio'),
      StringStruct('OriginalFilename', 'WallpaperStudio.exe'),
      StringStruct('ProductName', 'Wallpaper Studio'),
      StringStruct('ProductVersion', '$versao')])]),
    VarFileInfo([VarStruct('Translation', [1046, 1200])])
  ]
)
"@ | Set-Content -Encoding UTF8 $ver
& $py -m PyInstaller --noconfirm --onefile --windowed --name WallpaperStudio --icon $ico `
    --add-data "$ico;." --version-file $ver --distpath (Join-Path $tmp "dist") --workpath (Join-Path $tmp "build") `
    --specpath $tmp $main
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou" }
$novo = Join-Path $tmp "dist\WallpaperStudio.exe"
$destino = Join-Path $pasta "WallpaperStudio.exe"
try {
    Copy-Item $novo $destino -Force -ErrorAction Stop
    Write-Host "OK: WallpaperStudio.exe versao $versao"
} catch {
    # exe em uso (app aberto): nao mata o processo; deixa o novo ao lado para trocar depois
    $alt = Join-Path $pasta "WallpaperStudio_$versao.exe"
    Copy-Item $novo $alt -Force
    Write-Host "AVISO: WallpaperStudio.exe esta em uso. Novo gerado como $alt - feche o app e renomeie."
}
