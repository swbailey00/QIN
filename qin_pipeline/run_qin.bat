@echo off
setlocal enabledelayedexpansion

:: ===================================================================
::  QIN Pipeline V2 Launcher -- The Qyr Interstellar Network
::  9-Scene Entropy Stream daily broadcast generator
::
::  Scene Structure:
::    INTRO -> GLOBAL -> US_NEWS -> LOCAL_OZARKS -> US_POLITICS
::          -> WAR_SPORTS -> SPONSOR -> FLUFF -> OUTRO
::
::  SETUP: Edit the PATHS section below once to match your machine.
::         Everything else is controlled through the menu.
:: ===================================================================

title QIN Pipeline V2 -- Entropy Stream

:: ====================================================================
::  PATHS -- Edit these to match your local installation.
::           These rarely change; set them once and forget.
:: ====================================================================

set "OLLAMA_URL=http://localhost:11434"
set "COMFYUI_URL=http://127.0.0.1:8188"

set "CHATTERBOX_PATH=E:\AI\ChatterboxReader"
set "CHATTERBOX_READER_PATH=E:\AI\chatterboxreader"
set "VOICE_REF=C:\Users\rescu\OneDrive\Documents\Sound recordings\my_narrator.wav"
set "SADTALKER_DIR=E:\AI\sadtalker\SadTalker"
set "TTS_MODEL=tts_models/en/ljspeech/tacotron2-DDC"

:: Resolve script directory (strip trailing backslash)
set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

:: Opening sequence lives alongside this .bat file
set "OPENING_SEQUENCE=%SCRIPT_DIR%\Cinematic_Sci_Fi_News_Opening_Sequence.mp4"

:: ====================================================================
::  DEFAULT TOGGLE VALUES
::  These are the starting states shown in the Configure menu.
::  Presets override them; Configure & Run lets you adjust them live.
:: ====================================================================

set "OLLAMA_MODEL=llama3.1"
set "ITEMS_PER_CATEGORY=3"

set "SKIP_EDITOR=0"

set "USE_COMFYUI=1"
set "USE_REFINER=1"
set "SUBJECT_PLATES_ONLY=0"
set "GRAPHIC_PLATES_ONLY=1"
set "RESIZE_VISUALS=1"

set "USE_COQUI_TTS=0"

set "CHATTERBOX_TTS=1"

set "USE_SADTALKER=1"
set "USE_ASSEMBLE=1"

set "VERBOSE=0"

:: ====================================================================
::  MAIN MENU
:: ====================================================================

:MAIN_MENU
cls
echo.
echo  ============================================================
echo    QYR INTERSTELLAR NETWORK  --  ENTROPY STREAM V2
echo    9-Scene Daily Broadcast Generator
echo  ============================================================
echo.
echo    PRESET PROFILES
echo    ----------------------------------------------------------
echo    [1]  Full Pipeline     ComfyUI + TTS + SadTalker + Assemble
echo    [2]  Quick Video       TTS + SadTalker + Assemble  (skip ComfyUI)
echo    [3]  Script + Images   ComfyUI only  (no audio / no video)
echo    [4]  Script + TTS      ChatterboxTTS only  (no images / no video)
echo    [5]  Script Only       LLM text output  (fastest)
echo    ----------------------------------------------------------
echo    [6]  Configure ^& Run   Toggle individual options
echo    ----------------------------------------------------------
echo    [Q]  Quit
echo.
set /p "CHOICE=   Select: "

if /i "!CHOICE!"=="1" goto :PRESET_FULL
if /i "!CHOICE!"=="2" goto :PRESET_QUICK_VIDEO
if /i "!CHOICE!"=="3" goto :PRESET_SCRIPT_IMAGES
if /i "!CHOICE!"=="4" goto :PRESET_SCRIPT_TTS
if /i "!CHOICE!"=="5" goto :PRESET_SCRIPT_ONLY
if /i "!CHOICE!"=="6" goto :CONFIGURE_MENU
if /i "!CHOICE!"=="q" goto :end
goto :MAIN_MENU

:: ====================================================================
::  PRESET LABELS
::  Each preset sets only the toggles it controls, leaving the others
::  at their defaults, then falls through to :PREFLIGHT.
:: ====================================================================

:PRESET_FULL
set "USE_COMFYUI=1"
set "CHATTERBOX_TTS=1"
set "USE_SADTALKER=1"
set "USE_ASSEMBLE=1"
goto :PREFLIGHT

:PRESET_QUICK_VIDEO
set "USE_COMFYUI=0"
set "CHATTERBOX_TTS=1"
set "USE_SADTALKER=1"
set "USE_ASSEMBLE=1"
goto :PREFLIGHT

:PRESET_SCRIPT_IMAGES
set "USE_COMFYUI=1"
set "CHATTERBOX_TTS=0"
set "USE_SADTALKER=0"
set "USE_ASSEMBLE=0"
goto :PREFLIGHT

:PRESET_SCRIPT_TTS
set "USE_COMFYUI=0"
set "CHATTERBOX_TTS=1"
set "USE_SADTALKER=0"
set "USE_ASSEMBLE=0"
goto :PREFLIGHT

:PRESET_SCRIPT_ONLY
set "USE_COMFYUI=0"
set "CHATTERBOX_TTS=0"
set "USE_SADTALKER=0"
set "USE_ASSEMBLE=0"
goto :PREFLIGHT

:: ====================================================================
::  CONFIGURE MENU
::  Shows every toggle with its current ON/OFF state.
::  Press the number to flip it.  R to run.  B to go back.
:: ====================================================================

:CONFIGURE_MENU
cls

:: Build display strings for every toggle
call :YESNO %SKIP_EDITOR%          EDITOR_D
call :YESNO %USE_COMFYUI%          COMFYUI_D
call :YESNO %USE_REFINER%          REFINER_D
call :YESNO %GRAPHIC_PLATES_ONLY%  GP_D
call :YESNO %SUBJECT_PLATES_ONLY%  SP_D
call :YESNO %RESIZE_VISUALS%       RESIZE_D
call :YESNO %CHATTERBOX_TTS%       CBXTTS_D
call :YESNO %USE_COQUI_TTS%        COQUI_D
call :YESNO %USE_SADTALKER%        SADTALK_D
call :YESNO %USE_ASSEMBLE%         ASSEMBLE_D
call :YESNO %VERBOSE%              VERBOSE_D

echo.
echo  ============================================================
echo    CONFIGURE PIPELINE OPTIONS
echo    Toggle a number, M/N for model/items, R to run, B to go back
echo  ============================================================
echo.
echo    SCRIPT
echo    [0]  Skip Editor           . . . . . [!EDITOR_D!]
echo.
echo    IMAGES
echo    [1]  ComfyUI Images        . . . . . [!COMFYUI_D!]
echo    [2]  SDXL + Refiner        . . . . . [!REFINER_D!]
echo    [3]  Graphic Plates Only   . . . . . [!GP_D!]
echo    [4]  Subject Plates Only   . . . . . [!SP_D!]
echo    [5]  Confirm 1344x768      . . . . . [!RESIZE_D!]
echo.
echo    AUDIO
echo    [6]  ChatterboxTTS         . . . . . [!CBXTTS_D!]
echo    [7]  Coqui TTS (fallback)  . . . . . [!COQUI_D!]
echo.
echo    VIDEO
echo    [8]  SadTalker             . . . . . [!SADTALK_D!]
echo    [9]  Assemble Final MP4    . . . . . [!ASSEMBLE_D!]
echo.
echo    GENERAL
echo    [M]  LLM Model:            %OLLAMA_MODEL%
echo    [N]  Items per Category:   %ITEMS_PER_CATEGORY%
echo    [V]  Verbose Logging       . . . . . [!VERBOSE_D!]
echo.
echo    [R]  Run with these settings
echo    [B]  Back to main menu
echo.
set /p "CHOICE=   Select: "

if /i "!CHOICE!"=="0" ( call :TOGGLE SKIP_EDITOR          & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="1" ( call :TOGGLE USE_COMFYUI          & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="2" ( call :TOGGLE USE_REFINER          & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="3" ( call :TOGGLE GRAPHIC_PLATES_ONLY  & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="4" ( call :TOGGLE SUBJECT_PLATES_ONLY  & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="5" ( call :TOGGLE RESIZE_VISUALS       & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="6" ( call :TOGGLE CHATTERBOX_TTS       & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="7" ( call :TOGGLE USE_COQUI_TTS        & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="8" ( call :TOGGLE USE_SADTALKER        & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="9" ( call :TOGGLE USE_ASSEMBLE         & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="m" ( call :SET_MODEL                   & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="n" ( call :SET_ITEMS                   & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="v" ( call :TOGGLE VERBOSE              & goto :CONFIGURE_MENU )
if /i "!CHOICE!"=="r" goto :PREFLIGHT
if /i "!CHOICE!"=="b" goto :MAIN_MENU
goto :CONFIGURE_MENU

:: ====================================================================
::  SUBROUTINES
:: ====================================================================

:: :TOGGLE varname -- flips a 0/1 variable in-place
:TOGGLE
if "!%~1!"=="1" (
    set "%~1=0"
) else (
    set "%~1=1"
)
exit /b 0

:: :YESNO value resultvar -- sets resultvar to "ON " or "OFF"
:YESNO
if "%~1"=="1" (
    set "%~2=ON "
) else (
    set "%~2=OFF"
)
exit /b 0

:: :SET_MODEL -- prompt for a new Ollama model name
:SET_MODEL
echo.
set /p "OLLAMA_MODEL=   LLM model name [current: %OLLAMA_MODEL%]: "
exit /b 0

:: :SET_ITEMS -- prompt for items per category
:SET_ITEMS
echo.
set /p "ITEMS_PER_CATEGORY=   Items per category [current: %ITEMS_PER_CATEGORY%]: "
exit /b 0

:: ====================================================================
::  PRE-FLIGHT CHECKS
:: ====================================================================

:PREFLIGHT
cls
echo.
echo  ============================================================
echo    QYR INTERSTELLAR NETWORK  --  ENTROPY STREAM V2
echo    9-Scene Pipeline Launcher
echo  ============================================================
echo.

:: --- Python ---
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo  [ERROR] Python not found on PATH.
    echo          Install Python 3.10+ and ensure it is on your PATH.
    goto :fail
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do set "PY_VER=%%v"

:: --- Print configuration summary ---
echo   Python:           %PY_VER%
echo   LLM Model:        %OLLAMA_MODEL%
echo   Ollama:           %OLLAMA_URL%
echo   Items/Category:   %ITEMS_PER_CATEGORY%
echo.
if "%USE_COMFYUI%"=="1" (
    echo   ComfyUI:          %COMFYUI_URL%
    if "%USE_REFINER%"=="1" (
        echo   Workflow:         SDXL + Refiner ^(two-stage^)
    ) else (
        echo   Workflow:         Simple SDXL
    )
    if "%GRAPHIC_PLATES_ONLY%"=="1" echo   Plates:           Graphic plates only
    if "%SUBJECT_PLATES_ONLY%"=="1" echo   Plates:           Subject plates only
    if "%RESIZE_VISUALS%"=="1"      echo   Resize:           1344x768 confirm/scale step
) else (
    echo   ComfyUI:          Disabled
)
if "%CHATTERBOX_TTS%"=="1" (
    echo   ChatterboxTTS:    Enabled
) else (
    echo   ChatterboxTTS:    Disabled
)
if "%USE_COQUI_TTS%"=="1" (
    echo   Coqui TTS:        Enabled ^(fallback audio^)
) else (
    echo   Coqui TTS:        Disabled
)
if "%USE_SADTALKER%"=="1" (
    echo   SadTalker:        Enabled
) else (
    echo   SadTalker:        Disabled
)
if "%USE_ASSEMBLE%"=="1" (
    echo   Assembly:         Enabled  [%OPENING_SEQUENCE%]
) else (
    echo   Assembly:         Disabled
)
if "%VERBOSE%"=="1" echo   Logging:          VERBOSE
echo.
echo   Scenes: INTRO, GLOBAL, US_NEWS, LOCAL_OZARKS, US_POLITICS,
echo           WAR_SPORTS, SPONSOR, FLUFF, OUTRO
echo.

:: --- Ollama ---
curl -s -o nul -w "" "%OLLAMA_URL%" >nul 2>&1
if %errorlevel% neq 0 (
    echo  [WARNING] Ollama not reachable at %OLLAMA_URL%.
    echo            Make sure Ollama is running before the translation step.
    echo.
)

:: --- ComfyUI ---
if "%USE_COMFYUI%"=="1" (
    curl -s -o nul -w "" "%COMFYUI_URL%/system_stats" >nul 2>&1
    if %errorlevel% neq 0 (
        echo  [WARNING] ComfyUI not reachable at %COMFYUI_URL%.
        echo            Make sure ComfyUI is running for image generation.
        echo.
    ) else (
        echo  [OK] ComfyUI is running at %COMFYUI_URL%
        echo.
    )
)

:: --- ChatterboxReader ---
if not exist "%CHATTERBOX_PATH%" (
    echo  [WARNING] ChatterboxReader not found at %CHATTERBOX_PATH%.
    echo            Scripts will still be generated but not copied there.
    echo.
)

:: --- Voice reference ---
if "%CHATTERBOX_TTS%"=="1" (
    if not exist "%VOICE_REF%" (
        echo  [WARNING] Voice reference not found: %VOICE_REF%
        echo            TTS will use default voice ^(no cloning^).
        echo.
    ) else (
        echo  [OK] Voice reference found.
        echo.
    )
)

:: --- SadTalker ---
if "%USE_SADTALKER%"=="1" (
    if not exist "%SADTALKER_DIR%\venv\Scripts\python.exe" (
        echo  [WARNING] SadTalker venv not found at %SADTALKER_DIR%\venv\
        echo            SadTalker step will be skipped at runtime.
        echo.
    ) else (
        echo  [OK] SadTalker venv: %SADTALKER_DIR%\venv\
    )
    if not exist "%SADTALKER_DIR%\src\Anchor72.png" (
        echo  [WARNING] Anchor72.png not found at %SADTALKER_DIR%\src\
        echo.
    )
)

:: --- Opening sequence ---
if "%USE_ASSEMBLE%"=="1" (
    if not exist "%OPENING_SEQUENCE%" (
        echo  [WARNING] Opening sequence not found: %OPENING_SEQUENCE%
        echo            Assembly will be skipped at runtime.
        echo.
    ) else (
        echo  [OK] Opening sequence found.
        echo.
    )
)

:: --- Core dependencies ---
python -c "import feedparser, requests" >nul 2>&1
if %errorlevel% neq 0 (
    echo  [INFO] Installing missing dependencies...
    pip install -r "%SCRIPT_DIR%\requirements.txt"
    if %errorlevel% neq 0 (
        echo  [ERROR] Dependency installation failed.
        goto :fail
    )
    echo.
)

:: ====================================================================
::  BUILD COMMAND FLAGS
:: ====================================================================

set "FLAGS=--model %OLLAMA_MODEL%"
set "FLAGS=!FLAGS! --ollama-url %OLLAMA_URL%"
set "FLAGS=!FLAGS! --items-per-category %ITEMS_PER_CATEGORY%"
set "FLAGS=!FLAGS! --chatterbox-path %CHATTERBOX_PATH%"

if "%SKIP_EDITOR%"=="1"    set "FLAGS=!FLAGS! --skip-editor"

if "%USE_COMFYUI%"=="1" (
    set "FLAGS=!FLAGS! --comfyui --comfyui-url %COMFYUI_URL%"
    if "%USE_REFINER%"=="0"          set "FLAGS=!FLAGS! --no-refiner"
    if "%SUBJECT_PLATES_ONLY%"=="1"  set "FLAGS=!FLAGS! --subject-plates-only"
    if "%GRAPHIC_PLATES_ONLY%"=="1"  set "FLAGS=!FLAGS! --graphic-plates-only"
)

if "%RESIZE_VISUALS%"=="1"  set "FLAGS=!FLAGS! --resize-visuals"

if "%USE_COQUI_TTS%"=="1"   set "FLAGS=!FLAGS! --coqui-tts --tts-model %TTS_MODEL%"

if "%CHATTERBOX_TTS%"=="1" (
    set "FLAGS=!FLAGS! --chatterbox-tts"
    set "FLAGS=!FLAGS! --chatterbox-reader-path %CHATTERBOX_READER_PATH%"
    set "FLAGS=!FLAGS! --voice-ref "%VOICE_REF%""
)

if "%USE_SADTALKER%"=="1" (
    set "FLAGS=!FLAGS! --sadtalker --sadtalker-dir %SADTALKER_DIR%"
)

:: Assembly runs automatically when sadtalker is on; suppress it if off
if "%USE_ASSEMBLE%"=="0"    set "FLAGS=!FLAGS! --no-assemble"

:: Always pass the opening sequence path so the assembler knows where it is
set "FLAGS=!FLAGS! --opening-sequence "%OPENING_SEQUENCE%""

if "%VERBOSE%"=="1"         set "FLAGS=!FLAGS! -v"

:: ====================================================================
::  LAUNCH
:: ====================================================================

echo  ============================================================
echo    Launching 9-scene pipeline...
echo  ============================================================
echo.
echo    Command: python main.py !FLAGS!
echo.

python "%SCRIPT_DIR%\main.py" !FLAGS!

set "EXIT_CODE=%errorlevel%"

echo.
if %EXIT_CODE% equ 0 (
    echo  ============================================================
    echo    Pipeline finished successfully.
    echo  ============================================================
    echo.
    echo    OUTPUT STRUCTURE:
    echo    outputs\[date]\
    echo      +-- broadcast_script.json
    echo      +-- broadcast_final.mp4         ^<-- assembled broadcast
    echo      +-- scenes\
    echo          +-- INTRO\
    echo          +-- GLOBAL\
    echo          +-- US_NEWS\
    echo          +-- LOCAL_OZARKS\
    echo          +-- US_POLITICS\
    echo          +-- WAR_SPORTS\
    echo          +-- SPONSOR\
    echo          +-- FLUFF\
    echo          +-- OUTRO\
    echo      +-- sadtalker\
    echo          +-- [SCENE]\[SCENE]_anchor.mp4  x9
    echo          +-- final\                   ^<-- flat copies for Kdenlive
    echo      +-- combined\
    echo          +-- full_broadcast_dialogue.txt
    echo.
    echo    NEXT STEPS:
    if "%USE_ASSEMBLE%"=="1" (
        echo    1. Final broadcast: outputs\[date]\broadcast_final.mp4
    ) else (
        echo    1. Run with SadTalker + Assembly for a finished broadcast MP4
    )
    echo    2. Open ChatterboxReader: %CHATTERBOX_PATH%\run.bat
    echo    3. Load per-scene dialogues from scenes\[SCENE]\ folders
    if "%USE_COMFYUI%"=="1" (
        echo    4. Per-scene images ready in: outputs\[date]\scenes\[SCENE]\
    )
    echo.
) else (
    echo  ============================================================
    echo    Pipeline exited with code %EXIT_CODE%.
    echo  ============================================================
)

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
