@echo off
chcp 936 > nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

REM ============================================================
REM  启动器.cmd —— 开发模式启动
REM  有 exe 就用 exe, 没有就用带 PyQt5 的 python 跑源码。
REM
REM  为什么需要这个: 原来的 ComfyUI启动器-CLI.cmd 只找
REM  ComfyUI启动器.exe, 但当前目录是源码形态(没打包成 exe),
REM  于是它打印 exe not found 然后 exit /b 1, 双击一闪就没了。
REM
REM  这个脚本全都找不到时停住等回车, 不让窗口消失, 报错能被看见。
REM  本文件必须存成 GBK(936), 否则 cmd.exe 会按 ANSI 解析中文注释而报错。
REM ============================================================

set "EXE="
if exist "%~dp0ComfyUI启动器.exe" set "EXE=%~dp0ComfyUI启动器.exe"
if not defined EXE if exist "%~dp0dist\ComfyUI启动器.exe" set "EXE=%~dp0dist\ComfyUI启动器.exe"

if defined EXE goto RUN_EXE

REM ---------- 没有 exe: 找带 PyQt5 的 python ----------
set "PY="
call :TRY_PY "D:\Program Files (x86)\Python315\python.exe"
call :TRY_PY "D:\Program Files (x86)\Python313\python.exe"
call :TRY_PY "D:\Program Files (x86)\Python312\python.exe"
call :TRY_PY "python.exe"

if defined PY goto RUN_SRC

echo [启动器] 找不到带 PyQt5 的 Python。
echo.
echo   当前目录: %~dp0
echo   目录里没有 ComfyUI启动器.exe, 只能以源码方式运行,
echo   但没找到装了 PyQt5 的 python。
echo.
echo   办法一: 打包成 exe 后双击 ComfyUI启动器.exe
echo           python build.py
echo   办法二: 给某个 python 装上 PyQt5
echo           python -m pip install PyQt5
echo.
pause
endlocal & exit /b 1

:RUN_EXE
echo [启动器] exe 模式: %EXE%
"%EXE%" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo.
    echo [启动器] 退出码 %RC%
    pause
)
endlocal & exit /b %RC%

:RUN_SRC
echo [启动器] 源码模式: %PY%
"%PY%" -s "%~dp0__main__.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo.
    echo [启动器] 退出码 %RC%
    pause
)
endlocal & exit /b %RC%

:TRY_PY
if defined PY goto :eof
if not exist "%~1" goto :eof
"%~1" -c "import PyQt5" >nul 2>&1
if errorlevel 1 goto :eof
set "PY=%~1"
goto :eof