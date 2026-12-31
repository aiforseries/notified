# Builds dist\Notified.exe (single file, no Python needed on the target PC; uses Windows' built-in WebView2).
python -m pip install -r requirements.txt pyinstaller
if ($LASTEXITCODE) { exit $LASTEXITCODE }
# The excluded modules are never imported by the app: a picture codec for AVIF (logos are PNG, JPG, GIF, BMP or WEBP), parts
# of lxml, and build tools that come along with webview. Together 10 MB that every start would unpack.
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
  --exclude-module PIL._avif `
  --exclude-module lxml.objectify `
  --exclude-module lxml.html.diff `
  --exclude-module lxml.html._difflib `
  --exclude-module lxml.isoschematron `
  --exclude-module setuptools `
  --exclude-module PyInstaller `
  run_notified.py
