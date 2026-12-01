param([int]$Port = 8501)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

if ($env:YOUJU_PYTHON) {
    $pythonCommand = $env:YOUJU_PYTHON
    if (-not (Test-Path -LiteralPath $pythonCommand)) {
        throw 'YOUJU_PYTHON does not point to a Python executable.'
    }
} else {
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython)) {
        $pythonCandidates = @()
        $pythonCommandInfo = Get-Command python -ErrorAction SilentlyContinue
        if ($pythonCommandInfo -and $pythonCommandInfo.Source -notlike '*\WindowsApps\*') {
            $pythonCandidates += $pythonCommandInfo.Source
        }
        $localPythonRoot = Join-Path $env:LOCALAPPDATA 'Programs\Python'
        if (Test-Path -LiteralPath $localPythonRoot) {
            $pythonCandidates += @(Get-ChildItem -LiteralPath $localPythonRoot -Directory |
                Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'python.exe' } |
                Where-Object { Test-Path -LiteralPath $_ })
        }
        $basePython = $null
        foreach ($candidate in $pythonCandidates) {
            & $candidate -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { $basePython = $candidate; break }
        }
        if ($basePython) {
            & $basePython -m venv (Join-Path $PSScriptRoot '.venv')
        } elseif (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3 -m venv (Join-Path $PSScriptRoot '.venv')
        } else {
            throw 'Install Python 3.10+ from python.org, then run this launcher again.'
        }
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPython)) {
            throw 'Could not create the virtual environment. Install Python 3.10+ and try again.'
        }
        & $venvPython -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check your network and rerun start.ps1.' }
    }
    $pythonCommand = $venvPython
}

& $pythonCommand -c 'import streamlit, pypdf' 2>$null
if ($LASTEXITCODE -ne 0) {
    & $pythonCommand -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check your network and try again.' }
}
Write-Host "Youju Editorial Check: http://127.0.0.1:$Port" -ForegroundColor Cyan
Write-Host 'Keep this terminal open. Press Ctrl+C to stop.'
& $pythonCommand -m streamlit run (Join-Path $PSScriptRoot 'app.py') --server.address=127.0.0.1 --server.port=$Port
