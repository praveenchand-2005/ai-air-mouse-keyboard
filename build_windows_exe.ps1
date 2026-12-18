# One-Click Windows .exe Builder for AI Air Mouse & Keyboard
# Produces dist\AI-Air-Mouse.exe (no terminal window, includes server + live agent + MCP)
$ErrorActionPreference = "Stop"

pip install -q -r requirements.txt pyinstaller

pyinstaller `
  --noconfirm `
  --clean `
  --onefile `
  --windowed `
  --name "AI-Air-Mouse" `
  --add-data "air_hid_server.py;." `
  --add-data "air_live_agent.py;." `
  --add-data "air_hid_mcp.py;." `
  air_gui.py

Write-Host ""
Write-Host "Built standalone app: dist\AI-Air-Mouse.exe" -ForegroundColor Green
