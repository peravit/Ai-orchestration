@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Create the Python environment first. See README.md.
  exit /b 1
)
".venv\Scripts\python.exe" launcher\icon.py
if errorlevel 1 exit /b 1
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /codepage:65001 /optimize+ /reference:System.Management.dll /win32icon:launcher\runner.ico /out:WorkflowRunner.exe launcher\Launcher.cs
if errorlevel 1 exit /b 1
if /i "%~1"=="--no-shortcut" exit /b 0
cscript.exe //nologo launcher\shortcut.js
