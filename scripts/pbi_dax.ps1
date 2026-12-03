<#
Run DAX queries (or a TMSL command) against the Analysis Services engine of an OPEN Power BI Desktop file.
Uses the ADOMD client that ships with Power BI Desktop (Microsoft Store version).

  powershell -File scripts/pbi_dax.ps1 -Port 61585 -QueryFile queries.json -OutFile results.json
  powershell -File scripts/pbi_dax.ps1 -Port 61585 -Command '{"refresh":{"type":"full","objects":[{"database":"<db>"}]}}'
  powershell -File scripts/pbi_dax.ps1 -CommandFile refresh.json   # same, read from a file (safe to call from scripts:
                                                                  # PowerShell 5.1 strips quotes from JSON arguments)

queries.json = { "name": "EVALUATE ...", ... }. Port: omit to auto-detect the msmdsrv listening port.
#>
param(
    [int]$Port = 0,
    [string]$QueryFile = "",
    [string]$OutFile = "",
    [string]$Command = "",
    [string]$CommandFile = ""
)
$ErrorActionPreference = "Stop"
if ($CommandFile) { $Command = Get-Content $CommandFile -Raw }
$pbi = (Get-AppxPackage Microsoft.MicrosoftPowerBIDesktop).InstallLocation
if (-not $pbi) { throw "Power BI Desktop (Store) not found" }
# LoadFrom (not Add-Type): Add-Type eagerly resolves every type and fails on optional dependencies.
$bin = Join-Path $pbi "bin"
[AppDomain]::CurrentDomain.add_AssemblyResolve({
    param($s, $e)
    $f = Join-Path $bin (($e.Name -split ",")[0] + ".dll")
    if (Test-Path $f) { return [Reflection.Assembly]::LoadFrom($f) } else { return $null }
})
$asm = [Reflection.Assembly]::LoadFrom((Join-Path $bin "Microsoft.PowerBI.AdomdClient.dll"))

if ($Port -eq 0) {
    $proc = Get-Process msmdsrv -ErrorAction Stop | Sort-Object StartTime -Descending | Select-Object -First 1
    $line = netstat -ano | Select-String "LISTENING" | Select-String " $($proc.Id)$" | Select-Object -First 1
    $Port = [int](($line.ToString() -split "\s+")[2] -split ":")[-1]
}
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=localhost:$Port")
$conn.Open()
$db = $conn.Database
try {
    if ($Command) {
        $cmd = $conn.CreateCommand()
        $cmd.CommandText = $Command.Replace("<db>", $db)
        [void]$cmd.ExecuteNonQuery()
        Write-Output "OK command executed on database $db"
        return
    }
    $queries = Get-Content $QueryFile -Raw | ConvertFrom-Json
    $results = [ordered]@{ "_database" = $db; "_port" = $Port }
    foreach ($q in $queries.PSObject.Properties) {
        $cmd = $conn.CreateCommand()
        $cmd.CommandText = $q.Value
        try {
            $reader = $cmd.ExecuteReader()
            $rows = @()
            while ($reader.Read()) {
                $row = [ordered]@{}
                for ($i = 0; $i -lt $reader.FieldCount; $i++) {
                    $v = $reader.GetValue($i)
                    if ($v -is [DBNull]) { $v = $null }
                    $row[$reader.GetName($i)] = $v
                }
                $rows += [pscustomobject]$row
            }
            $reader.Close()
            $results[$q.Name] = @{ "ok" = $true; "rows" = $rows }
        } catch {
            $results[$q.Name] = @{ "ok" = $false; "error" = $_.Exception.Message }
        }
    }
    $json = $results | ConvertTo-Json -Depth 6
    if ($OutFile) { [IO.File]::WriteAllText($OutFile, $json, (New-Object Text.UTF8Encoding $false)) } else { $json }
} finally {
    $conn.Close()
}
