@echo off
set BACKEND=C:\Users\samsung-user\Documents\Claude\Projects\ega dashboard\backend
set FRONTEND=C:\Users\samsung-user\Documents\Claude\Projects\ega dashboard\frontend

start "Backend" cmd /k "cd /d "%BACKEND%" && python -m uvicorn main:app --reload"
timeout /t 2 >nul
start "Frontend" cmd /k "cd /d "%FRONTEND%" && npm run dev"

start http://localhost:5173
