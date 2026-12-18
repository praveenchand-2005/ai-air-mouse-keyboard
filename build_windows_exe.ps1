# One-Click Windows .exe Builder for AI Air Mouse & Keyboard (v2.0.0 — Windows UI Automation)
# Produces dist\AI-Air-Mouse.exe (no terminal window, zero screenshots)
$ErrorActionPreference = "Stop"

pip install -q -r requirements.txt pystray pyinstaller

pyinstaller `
  --noconfirm `
  --clean `
  --onefile `
  --windowed `
  --name "AI-Air-Mouse" `
  --hidden-import uvicorn.logging `
  --hidden-import uvicorn.loops.auto `
  --hidden-import uvicorn.protocols.http.auto `
  --hidden-import uvicorn.lifespan.on `
  --hidden-import pynput.keyboard._win32 `
  --hidden-import pynput.mouse._win32 `
  --hidden-import pystray._win32 `
  --hidden-import uiautomation `
  --hidden-import comtypes `
  --hidden-import comtypes.client `
  --hidden-import comtypes.stream `
  --add-data "air_uia.py;." `
  --add-data "air_hid_server.py;." `
  --add-data "air_live_agent.py;." `
  --add-data "air_hid_mcp.py;." `
  air_gui.py

Write-Host ""
Write-Host "Built standalone app: dist\AI-Air-Mouse.exe" -ForegroundColor Green
