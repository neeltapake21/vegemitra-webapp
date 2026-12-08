# VegMitra Local Startup Script (Backend + Frontend)
# Run from project root: .\start-local.ps1

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting VegMitra FastAPI Backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"

Write-Host "Starting VegMitra Vite Frontend on http://localhost:5173 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev"

Write-Host "VegMitra is launching! Open http://localhost:5173 in your browser." -ForegroundColor Cyan
