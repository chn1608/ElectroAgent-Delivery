param([int]$Port = 8765,[string]$Workspace,[switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $eaArgs = @('-m','electroagent','--port',$Port)
    if ($Workspace) { $eaArgs += @('--workspace',$Workspace) }
    if (-not $NoBrowser) { Start-Process "http://127.0.0.1:$Port" }
    & python @eaArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
