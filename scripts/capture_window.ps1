<#
Capture a screenshot of one application window (used to record the Power BI Desktop report as actually rendered).
  powershell -File scripts/capture_window.ps1 -ProcessName PBIDesktop -OutFile docs/screenshots/powerbi_overview.png

Uses the Win32 PrintWindow API, which asks the target window to draw itself into a bitmap. It does NOT
bring the window to the front, does NOT send keystrokes, and does NOT copy the screen, so whatever else
is open on the desktop never ends up in the image. The window must not be minimized.
#>
param([string]$ProcessName = "PBIDesktop", [string]$OutFile = "window.png")
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class W32 {
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
[void][W32]::SetProcessDPIAware()
$p = Get-Process $ProcessName -ErrorAction Stop | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
if (-not $p) { throw "No window for $ProcessName" }
$h = $p.MainWindowHandle
if ([W32]::IsIconic($h)) { throw "The $ProcessName window is minimized; restore it (no need to bring it to the front) and retry." }
$r = New-Object W32+RECT
[void][W32]::GetWindowRect($h, [ref]$r)
$w = $r.Right - $r.Left; $ht = $r.Bottom - $r.Top
$bmp = New-Object System.Drawing.Bitmap $w, $ht
$g = [System.Drawing.Graphics]::FromImage($bmp)
$hdc = $g.GetHdc()
$ok = [W32]::PrintWindow($h, $hdc, 2)   # 2 = PW_RENDERFULLCONTENT (includes GPU/WebView content)
$g.ReleaseHdc($hdc)
if (-not $ok) { throw "PrintWindow failed" }
$dir = Split-Path -Parent $OutFile
if ($dir) { New-Item -ItemType Directory -Force $dir | Out-Null }
$bmp.Save($OutFile, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output "Saved $OutFile ($w x $ht)"
