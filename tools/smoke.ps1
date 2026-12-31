# Runs the built exe the way a person would: prints the sources, opens the window, starts it twice, closes it.
# Leaves pictures of the window and the app's log in smoke\. Used by the build; needs a desktop.
param([string]$Exe = "dist/Notified.exe")
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force smoke | Out-Null
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class Win {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
  [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
}
"@
function Wait-Until([int]$Seconds, [scriptblock]$Is) {
  for ($i = 0; $i -lt $Seconds * 2; $i++) { $r = & $Is; if ($r) { return $r }; Start-Sleep -Milliseconds 500 }
}
function Window { Get-Process Notified -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq "Notified" } | Select-Object -First 1 }
function Picture([string]$Name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $bmp.Save((Join-Path (Resolve-Path smoke) "$Name.png"))
}
$log = "$env:LOCALAPPDATA\Notified\notified.log"
try {
  $p = Start-Process $Exe "--list" -Wait -PassThru -RedirectStandardOutput smoke/list.txt
  if ($p.ExitCode -or -not (Select-String -Quiet "sebi_circulars" smoke/list.txt)) { throw "--list printed no sources" }
  "sources listed"

  $p = Start-Process $Exe "--self-test" -Wait -PassThru -RedirectStandardOutput smoke/selftest.txt -RedirectStandardError smoke/selftest-errors.txt
  if ($p.ExitCode -or -not (Select-String -Quiet "self-test passed" smoke/selftest.txt)) { Get-Content smoke/selftest-errors.txt; throw "self-test failed" }
  "self-test passed"

  Start-Process $Exe
  $w = Wait-Until 90 { Window }
  if (-not $w) { throw "no window after 90 seconds" }
  Start-Sleep 12
  Picture "window"
  $rules = Get-ChildItem "$env:LOCALAPPDATA\Notified-runtime\_MEI*\notified\compliance\rules_*.json"
  if ($rules.Count -ne 2) { throw "expected 2 rule files unpacked, found $($rules.Count)" }
  "window opened"

  [Win]::ShowWindow($w.MainWindowHandle, 3) | Out-Null
  Start-Sleep 3
  Picture "maximised"
  $second = Start-Process $Exe -PassThru
  if (-not $second.WaitForExit(60000)) { throw "a second copy kept running" }
  Start-Sleep 2
  if (-not [Win]::IsZoomed($w.MainWindowHandle)) { throw "starting it again shrank the maximised window" }
  "second start showed the first window"

  $w.CloseMainWindow() | Out-Null
  if (-not (Wait-Until 30 { -not (Get-Process Notified -ErrorAction SilentlyContinue) })) { throw "still running 30 seconds after closing" }
  if (Get-ChildItem "$env:LOCALAPPDATA\Notified-runtime\_MEI*" -ErrorAction SilentlyContinue) { throw "unpacked files were left behind" }
  "closed cleanly"
  if (Test-Path $log) { if (Select-String -Quiet -CaseSensitive " (ERROR|CRITICAL) |^Traceback" $log) { throw "errors in the log" } }
} catch {
  Picture "failed"
  throw
} finally {
  if (Test-Path $log) { Copy-Item $log smoke/; Get-Content $log -Tail 60 }
  Get-Process Notified -ErrorAction SilentlyContinue | Stop-Process -Force
}
