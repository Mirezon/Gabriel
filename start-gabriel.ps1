param([Parameter(ValueFromRemainingArguments = $true)][string[]]$BotArgs)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path $python)) {
    $python = Join-Path $PSScriptRoot '..\gabriel-env\Scripts\python.exe'
}
if (!(Test-Path $python)) { throw 'Create .venv and install requirements.txt first.' }
$data = Join-Path $PSScriptRoot '..\gabriel-data'
if ((Test-Path $data -PathType Container) -and !($BotArgs -match '^--data-root($|=)')) {
    & $python -m gabriel --data-root $data @BotArgs
} else {
    & $python -m gabriel @BotArgs
}
exit $LASTEXITCODE
