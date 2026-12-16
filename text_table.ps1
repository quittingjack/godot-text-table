# Convenience PowerShell wrapper for Godot Text Table CLI tools.
# Works in both Windows PowerShell 5.1 and PowerShell 7+.
param(
    [ValidateSet('export', 'check', 'apply', 'validate', 'sync-dialogue', 'status')][string]$Action = 'validate',
    [string]$Workbook = (Join-Path $PSScriptRoot 'tools\text_table\text_table.xlsx'),
    [string]$Config = (Join-Path $PSScriptRoot 'localization\text_table.json'),
    [string]$Python,
    [switch]$Overwrite,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'

$textPython = $Python
if (-not $textPython) { $textPython = $env:TEXT_TABLE_PYTHON }
if (-not $textPython) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) { $cmd = Get-Command python3 -ErrorAction SilentlyContinue }
    if ($cmd) { $textPython = $cmd.Source }
}
if (-not $textPython) {
    throw 'Python 3 not found on PATH. Pass -Python <path> or set $env:TEXT_TABLE_PYTHON.'
}

if ($Action -eq 'status') {
    & $textPython (Join-Path $PSScriptRoot 'tools\text_table\locale_tool.py') 'status' '--list' '--config' $Config
    exit $LASTEXITCODE
}

$script = Join-Path $PSScriptRoot 'tools\text_table\workbook.py'
$arguments = @($script, $Action, '--config', $Config)
if ($Action -in @('export', 'check', 'apply')) {
    $arguments += @('--workbook', $Workbook)
}
if ($Action -eq 'export' -and $Overwrite) { $arguments += '--overwrite' }
if ($Action -eq 'export' -and $Force) { $arguments += '--force' }

& $textPython @arguments
exit $LASTEXITCODE
