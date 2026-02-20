@echo off
setlocal enabledelayedexpansion

:: ===================================================================
::  QIN Pipeline V2 Launcher — The Qyr Interstellar Network
::  7-Scene Entropy Stream daily broadcast generator
::
::  Outputs (per scene):
::    - ChatterboxReader-optimized dialogue text
::    - ComfyUI-generated graphic plates (SDXL+Refiner)
::    - Optional Coqui TTS audio
::
::  Scene Structure:
::    INTRO → GLOBAL → US_NEWS → US_POLITICS → WAR_SPORTS → FLUFF → OUTRO
:: ===================================================================

title QIN Pipeline V2 — Entropy Stream

:: ---- Configuration ------------------------------------------------
:: Edit these values to match your local setup.

set "OLLAMA_MODEL=llama3.1"
set "OLLAMA_URL=http://localhost:11434"
set "ITEMS_PER_CATEGORY=3"

:: ChatterboxReader settings
set "CHATTERBOX_PATH=E:\AI\ChatterboxReader"

:: ComfyUI settings — ENABLED BY DEFAULT (full pipeline)
set "USE_COMFYUI=1"
set "COMFYUI_URL=http://127.0.0.1:8188"

:: Use SDXL+Refiner workflow (1=yes, 0=simple workflow)
set "USE_REFINER=1"

:: Plate generation (only applies if USE_COMFYUI=1)
:: Set to 1 to generate only that type, 0 for both
set "SUBJECT_PLATES_ONLY=0"
set "GRAPHIC_PLATES_ONLY=1"

:: Coqui TTS per-scene audio — set to 1 to enable
set "USE_COQUI_TTS=0"
set "TTS_MODEL=tts_models/en/ljspeech/tacotron2-DDC"

:: ---- Extension settings (Step 4b / 5b / 6b) ---------------------------

:: Resize ComfyUI 1024x1024 images to 1280x720 HD (letterbox) — default ON
set "RESIZE_VISUALS=1"

:: Run ChatterboxReader TTS to generate per-scene WAV files — default OFF
:: Set to 1 when you want audio generated each run
set "CHATTERBOX_TTS=1"

:: ChatterboxReader installation path
set "CHATTERBOX_READER_PATH=E:\AI\chatterboxreader"

:: Reference voice WAV for narrator voice cloning
set "VOICE_REF=C:\Users\rescu\OneDrive\Documents\Sound recordings\my_narrator.wav"

:: Run SadTalker talking-head video per scene — default OFF
:: Requires CHATTERBOX_TTS=1 (needs WAV files from Step 5b)
set "USE_SADTALKER=1"

:: Path to SadTalker installation
set "SADTALKER_DIR=E:\AI\sadtalker\SadTalker"

:: Debug logging — set to 1 to enable
set "VERBOSE=0"

:: ---- Resolve paths ------------------------------------------------

set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

:: ---- Build command flags ------------------------------------------

set "FLAGS=--model %OLLAMA_MODEL% --ollama-url %OLLAMA_URL% --items-per-category %ITEMS_PER_CATEGORY%"
set "FLAGS=!FLAGS! --chatterbox-path %CHATTERBOX_PATH%"

if "%USE_COMFYUI%"=="1" (
    set "FLAGS=!FLAGS! --comfyui --comfyui-url %COMFYUI_URL%"
)
if "%USE_COMFYUI%"=="1" if "%USE_REFINER%"=="0" (
    set "FLAGS=!FLAGS! --no-refiner"
)
if "%USE_COMFYUI%"=="1" if "%SUBJECT_PLATES_ONLY%"=="1" (
    set "FLAGS=!FLAGS! --subject-plates-only"
)
if "%USE_COMFYUI%"=="1" if "%GRAPHIC_PLATES_ONLY%"=="1" (
    set "FLAGS=!FLAGS! --graphic-plates-only"
)

if "%USE_COQUI_TTS%"=="1" (
    set "FLAGS=!FLAGS! --coqui-tts --tts-model %TTS_MODEL%"
)

if "%VERBOSE%"=="1" (
    set "FLAGS=!FLAGS! -v"
)

if "%RESIZE_VISUALS%"=="1" (
    set "FLAGS=!FLAGS! --resize-visuals"
)
if "%CHATTERBOX_TTS%"=="1" (
    set "FLAGS=!FLAGS! --chatterbox-tts --chatterbox-reader-path %CHATTERBOX_READER_PATH%"
    set "FLAGS=!FLAGS! --voice-ref "%VOICE_REF%""
)
if "%USE_SADTALKER%"=="1" (
    set "FLAGS=!FLAGS! --sadtalker --sadtalker-dir %SADTALKER_DIR%"
)

:: ---- Pre-flight checks --------------------------------------------

echo.
echo ============================================================
echo   THE QYR INTERSTELLAR NETWORK
echo   Entropy Stream V2 — 7-Scene Pipeline Launcher
echo ============================================================
echo.

:: Check Python is available
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found on PATH.
    echo         Install Python 3.10+ and ensure it is on your PATH.
    goto :fail
)

:: Print configuration
for /f "tokens=*" %%v in ('python --version 2^>^&1') do set "PY_VER=%%v"
echo   Python:           %PY_VER%
echo   Model:            %OLLAMA_MODEL%
echo   Ollama:           %OLLAMA_URL%
echo   Items/Category:   %ITEMS_PER_CATEGORY%
echo   Chatterbox:       %CHATTERBOX_PATH%
if "%USE_COMFYUI%"=="1" (
    echo   ComfyUI:          %COMFYUI_URL%
    if "%USE_REFINER%"=="1" (
        echo   Workflow:         SDXL + Refiner ^(two-stage^)
    ) else (
        echo   Workflow:         Simple SDXL
    )
) else (
    echo   ComfyUI:          Disabled
)
if "%USE_COQUI_TTS%"=="1" (
    echo   Coqui TTS:        Enabled ^(per-scene audio^)
) else (
    echo   Coqui TTS:        Disabled
)
echo   Workdir:          %SCRIPT_DIR%
echo.
echo   Scenes: INTRO, GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF, OUTRO
echo.

:: Check Ollama is reachable
curl -s -o nul -w "" "%OLLAMA_URL%" >nul 2>&1
if %errorlevel% neq 0 (
    echo [WARNING] Ollama not reachable at %OLLAMA_URL%.
    echo           Make sure Ollama is running before the translation step.
    echo.
)

:: Check ComfyUI if enabled
if "%USE_COMFYUI%"=="1" (
    curl -s -o nul -w "" "%COMFYUI_URL%/system_stats" >nul 2>&1
    if %errorlevel% neq 0 (
        echo [WARNING] ComfyUI not reachable at %COMFYUI_URL%.
        echo           Make sure ComfyUI is running for image generation.
        echo.
    ) else (
        echo [OK] ComfyUI is running at %COMFYUI_URL%
        echo.
    )
)

:: Check ChatterboxReader exists
if not exist "%CHATTERBOX_PATH%" (
    echo [WARNING] ChatterboxReader not found at %CHATTERBOX_PATH%.
    echo           Scripts will still be generated but not copied.
    echo.
)

:: Check ChatterboxTTS voice ref if enabled
if "%CHATTERBOX_TTS%"=="1" (
    if not exist "%VOICE_REF%" (
        echo [WARNING] Voice reference not found: %VOICE_REF%
        echo           TTS will use default voice ^(no cloning^).
        echo.
    ) else (
        echo [OK] Voice reference: %VOICE_REF%
        echo.
    )
)

:: Check SadTalker venv if enabled
if "%USE_SADTALKER%"=="1" (
    if not exist "%SADTALKER_DIR%\venv\Scripts\python.exe" (
        echo [WARNING] SadTalker venv not found at %SADTALKER_DIR%\venv\
        echo           SadTalker step will be skipped at runtime.
        echo.
    ) else (
        echo [OK] SadTalker venv: %SADTALKER_DIR%\venv\
    )
    if not exist "%SADTALKER_DIR%\src\Anchor72.png" (
        echo [WARNING] Anchor72.png not found at %SADTALKER_DIR%\src\
        echo.
    )
)

:: Check core dependencies
python -c "import feedparser, requests" >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Installing missing dependencies...
    pip install -r "%SCRIPT_DIR%\requirements.txt"
    if %errorlevel% neq 0 (
        echo [ERROR] Dependency installation failed.
        goto :fail
    )
    echo.
)

:: ---- Run the pipeline ---------------------------------------------

echo ============================================================
echo   Launching 7-scene pipeline...
echo ============================================================
echo.
echo   Command: python main.py !FLAGS!
echo.

python "%SCRIPT_DIR%\main.py" !FLAGS!

set "EXIT_CODE=%errorlevel%"

echo.
if %EXIT_CODE% equ 0 (
    echo ============================================================
    echo   Pipeline finished successfully.
    echo ============================================================
    echo.
    echo   OUTPUT STRUCTURE:
    echo   outputs\[date]\
    echo     +-- broadcast_script.json
    echo     +-- scenes\
    echo         +-- INTRO\
    echo             +-- INTRO_graphic_plate.png
    echo             +-- INTRO_dialogue.txt
    echo         +-- GLOBAL\
    echo         +-- US_NEWS\
    echo         +-- US_POLITICS\
    echo         +-- WAR_SPORTS\
    echo         +-- FLUFF\
    echo         +-- OUTRO\
    echo     +-- combined\
    echo         +-- full_broadcast_dialogue.txt
    echo.
    echo   NEXT STEPS:
    echo   1. Open ChatterboxReader: %CHATTERBOX_PATH%\run.bat
    echo   2. Load per-scene dialogues from scenes\[SCENE]\ folders
    echo   3. Or load combined: combined\full_broadcast_dialogue.txt
    echo   4. Generate high-quality speech for each segment!
    if "%USE_COMFYUI%"=="1" (
        echo.
        echo   Per-scene images ready in: outputs\[date]\scenes\[SCENE]\
    )
    echo.
) else (
    echo ============================================================
    echo   Pipeline exited with code %EXIT_CODE%.
    echo ============================================================
)

:: ---- Cleanup and exit ---------------------------------------------

:end
echo.
pause
endlocal
exit /b %EXIT_CODE%

:fail
echo.
pause
endlocal
exit /b 1
