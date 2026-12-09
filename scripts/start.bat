@echo off
rem Uruchamia Label Studio i czeka, az odpowie.
rem
rem   scripts\start.bat [public] [sam ^| sam-gpu]
rem
rem   public   Caddy z HTTPS (hosting na domenie)
rem   sam      model SAM do wspomaganego obrysowywania, na CPU
rem   sam-gpu  model SAM na karcie NVIDIA
setlocal EnableDelayedExpansion
cd /d "%~dp0.."

if not exist .env (
  echo Brak pliku .env - skopiuj .env.example do .env i uzupelnij hasla.
  exit /b 1
)

set "FILES=-f docker-compose.yml"
set "PROFILES="
set "SAM="
:args
if "%~1"=="" goto run
if /i "%~1"=="public" (
  set "PROFILES=--profile public"
) else if /i "%~1"=="sam" (
  set "SAM=cpu"
) else if /i "%~1"=="sam-gpu" (
  set "SAM=gpu"
) else (
  echo Nieznany argument: %~1 ^(dozwolone: public, sam, sam-gpu^)
  exit /b 1
)
shift
goto args

:run
if defined SAM set "FILES=!FILES! -f compose.sam.yml"
if "!SAM!"=="gpu" set "FILES=!FILES! -f compose.sam-gpu.yml"

rem Bez SAM usun ewentualny kontener SAM z poprzedniego uruchomienia.
docker compose !FILES! !PROFILES! up -d --build --remove-orphans
if errorlevel 1 exit /b 1

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$port = (Select-String -Path .env -Pattern '^LABEL_STUDIO_PORT=(.*)$').Matches.Groups[1].Value; if (-not $port) { $port = '8080' };" ^
  "$url = \"http://127.0.0.1:$port/health\"; Write-Host \"Czekam na Label Studio ($url)...\";" ^
  "for ($i = 0; $i -lt 90; $i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 $url | Out-Null; exit 0 } catch { Start-Sleep -Seconds 2 } };" ^
  "Write-Host 'Label Studio nie odpowiedzialo w 3 minuty. Logi: docker compose logs label-studio'; exit 1"
if errorlevel 1 exit /b 1

if defined SAM (
  echo Czekam na model SAM...
  for /l %%i in (1,1,150) do (
    for /f "delims=" %%c in ('docker compose !FILES! ps -q sam') do (
      for /f "delims=" %%s in ('docker inspect -f "{{.State.Health.Status}}" %%c') do (
        if "%%s"=="healthy" goto samok
      )
    )
    ping -n 3 127.0.0.1 >nul
  )
  echo SAM nie wstal w 5 minut. Logi: docker compose -f docker-compose.yml -f compose.sam.yml logs sam
  exit /b 1
)
goto done

:samok
echo SAM gotowy: w projekcie Settings -^> Model -^> Connect Model, URL http://sam:9090

:done
for /f "tokens=1,* delims==" %%a in ('findstr /b "LABEL_STUDIO_HOST=" .env') do set "HOSTURL=%%b"
if not defined HOSTURL set "HOSTURL=http://localhost:8080"
echo Gotowe: !HOSTURL!
exit /b 0
