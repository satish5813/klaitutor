$Root = Split-Path -Parent $PSScriptRoot
Start-Process -NoNewWindow -FilePath python -ArgumentList "runner.py","--port","8200" -WorkingDirectory "$Root/apps/runner"
Start-Process -NoNewWindow -FilePath uv -ArgumentList "run","uvicorn","app.main:app","--reload","--port","8100" -WorkingDirectory "$Root/apps/api"
Set-Location "$Root/apps/web"; npm run dev
