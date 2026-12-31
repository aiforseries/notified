# Builds dist\Notified.exe (single file, no Python needed on the target PC; uses Windows' built-in WebView2).
python -m pip install -r requirements.txt pyinstaller
if ($LASTEXITCODE) { exit $LASTEXITCODE }
# Not unpacked into %TEMP%, which Windows clears while the app waits in the tray. background.clear_unpacked() tidies up.
python -m PyInstaller --noconfirm --onefile --windowed --name Notified `
  --runtime-tmpdir "%LOCALAPPDATA%\Notified-runtime" `
  --icon notified/assets/notified.ico `
  --add-data "notified/tag_rules.json;notified" `
  --add-data "notified/compliance/*.json;notified/compliance" `
  --add-data "notified/assets;notified/assets" `
  --add-data "notified/web;notified/web" `
  --collect-submodules notified `
  --collect-data curl_cffi `
  --collect-data certifi `
  --collect-data fpdf `
  --collect-data docx `
  --add-data "notified/notices.json;notified" `
  --collect-all webview `
  --hidden-import pystray._win32 `
  run_notified.py
