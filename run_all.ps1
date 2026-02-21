# PowerShell script to start all Vignan CRM services locally

Write-Host "=============================================" -ForegroundColor Cyan
Write-Host "   VIGNAN CRM LOCAL SERVICE ORCHESTRATOR     " -ForegroundColor Cyan
Write-Host "=============================================" -ForegroundColor Cyan

# 1. Database Check
Write-Host "`n[1/5] Checking PostgreSQL..." -ForegroundColor Yellow
$pgProcess = Get-Process -Name postgres -ErrorAction SilentlyContinue
if (-not $pgProcess) {
    Write-Host "⚠️  PostgreSQL is NOT running. Backend will fail to start." -ForegroundColor Red
    Write-Host "   Please ensure PostgreSQL is installed and service is started on port 5432." -ForegroundColor Gray
} else {
    Write-Host "✅ PostgreSQL is running." -ForegroundColor Green
}

# 2. Backend (FastAPI)
Write-Host "`n[2/5] Starting Backend (Port 8000)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList "-NoExit", "-Title Backend", "-Command", "cd v:\vignan\vignan\vignanbackend\app; python -m uvicorn main:app --host localhost --port 8000"

# 3. Landing Page (Port 5173)
Write-Host "[3/5] Starting Landing Page (Port 5173)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList "-NoExit", "-Title Landing", "-Command", "cd v:\vignan\vignan\vignanlanding; npm run dev"

# 4. Admin Panel (Port 5174)
Write-Host "[4/5] Starting Admin Panel (Port 5174)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList "-NoExit", "-Title Admin", "-Command", "cd v:\vignan\vignan\vignan-admin-landing; npm run dev"

# 5. Student App (Port 5175)
Write-Host "[5/5] Starting Student App (Port 5175)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList "-NoExit", "-Title Student", "-Command", "cd v:\vignan\vignan\vignan-student-frontend; npm run dev"

Write-Host "`n🚀 All services initiated!" -ForegroundColor Green
Write-Host "---------------------------------------------"
Write-Host "Landing Page:   http://localhost:5173"
Write-Host "Admin Panel:    http://localhost:5174"
Write-Host "Student App:    http://localhost:5175"
Write-Host "Backend API:    http://localhost:8000"
Write-Host "API Docs:       http://localhost:8000/docs"
Write-Host "---------------------------------------------"
Write-Host "Keep the logs windows open to monitor activity."
