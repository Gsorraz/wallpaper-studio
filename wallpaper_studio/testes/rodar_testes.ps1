# Executor de testes do Wallpaper Studio (usado pelo agente Tester).
# Roda: compilacao de main.py (sem gravar .pyc) e testes de logica (teste_logica.py).
# NAO abre janela, NAO mexe no mouse, NAO aplica papel de parede. Grava um registro por execucao em logs\execucoes.jsonl.
#   powershell -File testes\rodar_testes.ps1 -Motivo "o que mudou"
# Codigo de saida: 0 = tudo OK | 2 = PARCIAL (logica OK; interface/Qt real nao testados) | 1 = falha(s)
param(
  [string]$Motivo = "manual"
)
$ErrorActionPreference = "Continue"
$pasta = $PSScriptRoot
$proj = Split-Path $pasta -Parent
$programa = Join-Path $proj "main.py"
$py = "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"
$logs = Join-Path $pasta "logs"; New-Item -ItemType Directory -Force $logs | Out-Null
$saida = Join-Path $logs "ultima_saida.txt"
$env:PYTHONIOENCODING = "utf-8"
$t0 = Get-Date
$linhas = @()

Write-Host "> [1/2] Compilando main.py..."
$cod = & $py -I -c "import sys; compile(open(sys.argv[1], encoding='utf-8').read(), sys.argv[1], 'exec'); print('OK compilacao main.py')" $programa 2>&1
$linhas += $cod
$compilou = ($LASTEXITCODE -eq 0)
if (-not $compilou) { $linhas += "FALHA compilacao main.py" }
Write-Host ("  " + ($cod -join " "))

Write-Host "> [2/2] Testando a logica (sem janela, PySide6 substituido por stubs)..."
$logica = & $py -I (Join-Path $pasta "teste_logica.py") 2>&1
$linhas += $logica
$logica | ForEach-Object { Write-Host ("  " + $_) }

[IO.File]::WriteAllLines($saida, [string[]]$linhas, (New-Object Text.UTF8Encoding($false)))

$ok = @($linhas | Where-Object { $_ -match '^OK\s' }).Count
$falhas = @($linhas | Where-Object { $_ -match '^FALHA' })
$res = @($linhas | Where-Object { $_ -match '^RESULTADO' } | Select-Object -Last 1)
$naoTestado = @($linhas | Where-Object { $_ -match '^NAO-TESTADO' })
$tempo = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
$versao = (Get-FileHash -Algorithm SHA1 -Path $programa).Hash.Substring(0, 8)

if (-not $res) { $resultado = "SEM RESULTADO (o teste nao terminou)" } else { $resultado = $res[0] }
if ($falhas.Count -gt 0 -or -not $compilou -or -not $res) { $veredito = "FALHA"; $codigo = 1 }
else { $veredito = "PARCIAL"; $codigo = 2 }

$registro = [ordered]@{
  data = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
  programa = "main.py"
  versao_sha1 = $versao
  motivo = $Motivo
  veredito = $veredito
  testes_ok = $ok
  falhas = @($falhas | ForEach-Object { $_ })
  resultado = $resultado
  interface = "NAO TESTADA (PySide6 nao instalado; so logica com stubs)"
  nao_testado = @($naoTestado | ForEach-Object { $_ })
  tempo_s = $tempo
}
$json = $registro | ConvertTo-Json -Compress -Depth 4
[IO.File]::AppendAllText((Join-Path $logs "execucoes.jsonl"), $json + "`r`n", (New-Object Text.UTF8Encoding($false)))

Write-Host ""
Write-Host ("VEREDITO: {0} | {1} | versao {2} | {3}s" -f $veredito, $resultado, $versao, $tempo)
exit $codigo
