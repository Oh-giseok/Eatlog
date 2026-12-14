@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
if exist "apps\api\.venv\Scripts\python.exe" (
    "apps\api\.venv\Scripts\python.exe" "scripts\register_demo_stores.py"
    if not errorlevel 1 goto done
    goto failed
)
where uv >nul 2>nul
if errorlevel 1 goto no_runtime
echo 개발용 Python 환경을 준비합니다.
uv sync --project apps/api --locked
if errorlevel 1 goto failed
uv run --project apps/api --no-sync python scripts/register_demo_stores.py
if errorlevel 1 goto failed
goto done

:no_runtime
echo Python 개발 환경이 없습니다. 프로젝트 README에 따라 uv를 설치해 주세요.
:failed
echo 실행이 중단되었습니다. 위의 오류를 확인해 주세요.
echo 아무 키나 눌러 창을 닫아 주세요.
pause >nul
exit /b 1

:done
echo 실행이 끝났습니다.
echo 아무 키나 눌러 창을 닫아 주세요.
pause >nul
exit /b 0
