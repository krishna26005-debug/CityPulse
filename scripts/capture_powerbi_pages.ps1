<#
Capture every Power BI report page without interacting with the desktop (no clicks, no keystrokes).
For each page: close Power BI, set that page as the report's active page, reopen the project, refresh the model
through the local Analysis Services endpoint, wait for visuals to render, and capture the window with PrintWindow.
The active page is reset to the first page at the end. Requires Power BI Desktop (Microsoft Store version).
  powershell -File scripts/capture_powerbi_pages.ps1 [-Pages "geography,time"]
#>
param([string[]]$Pages = @("overview", "geography", "time", "forecast", "detail", "method"), [int]$RenderWaitSec = 25)
$ErrorActionPreference = "Stop"
$Pages = @($Pages | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ })  # -File passes "a,b" as one string
$known = @("overview", "geography", "time", "forecast", "detail", "method")
foreach ($name in $Pages) { if ($known -notcontains $name) { throw "Unknown page '$name' (expected one of: $($known -join ', '))" } }

$root = Split-Path -Parent $PSScriptRoot
$pbip = Join-Path $root "powerbi\CityPulse.pbip"
$pagesJson = Join-Path $root "powerbi\CityPulse.Report\definition\pages\pages.json"
$exe = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\PBIDesktopStore.exe"
$files = @{ overview = "1_executive_overview"; geography = "2_geographic_activity"; time = "3_time_trip_patterns";
            forecast = "4_forecast_performance"; detail = "5_monthly_table"; method = "6_scenario_methodology" }
$probe = Join-Path $env:TEMP "citypulse_pbi_probe.json"
'{"t": "EVALUATE ROW(\"trips\", [Total Trips])"}' | Set-Content -Encoding utf8 $probe
$refreshFile = Join-Path $env:TEMP "citypulse_pbi_refresh.json"
'{"refresh":{"type":"full","objects":[{"database":"<db>"}]}}' | Set-Content -Encoding ascii $refreshFile

function Set-ActivePage([string]$name) {
  $j = Get-Content -Raw $pagesJson | ConvertFrom-Json
  $j.activePageName = $name
  [IO.File]::WriteAllText($pagesJson, ($j | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false)))  # no BOM
}

function Invoke-Dax([string[]]$a) {
  # Child process with file arguments only (PowerShell 5.1 strips quotes from JSON passed on a command line).
  $ErrorActionPreference = "Continue"
  try { (& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "pbi_dax.ps1") @a 2>&1 | Out-String) }
  catch { "error: $_" }
}

try {
  foreach ($pg in $Pages) {
    Get-Process PBIDesktop -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Seconds 8
    Set-ActivePage $pg
    Start-Process -FilePath $exe -ArgumentList "`"$pbip`""
    $ready = $false
    for ($i = 0; $i -lt 90 -and -not $ready; $i++) {
      Start-Sleep -Seconds 5
      $ready = (Invoke-Dax @("-QueryFile", $probe)) -match '"ok":\s+true'
    }
    if (-not $ready) { throw "Model did not come up for page $pg" }
    $loaded = $false
    for ($k = 0; $k -lt 6 -and -not $loaded; $k++) {   # the first refresh can fail while the model is still opening
      Start-Sleep -Seconds 15
      Invoke-Dax @("-CommandFile", $refreshFile) | Out-Null
      $loaded = (Invoke-Dax @("-QueryFile", $probe)) -match '65455099'
    }
    if (-not $loaded) { throw "Refresh did not load full data for page $pg" }
    Start-Sleep -Seconds $RenderWaitSec
    $file = Join-Path $root ("docs\screenshots\powerbi_" + $files[$pg] + ".png")
    & (Join-Path $PSScriptRoot "capture_window.ps1") -OutFile $file
  }
}
finally {
  Set-ActivePage "overview"
}
Write-Output "done"
