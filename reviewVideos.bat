@echo off
title ZenWarriorSounds review page
cd /d "%~dp0"
python "_tools\reviewUI\server.py" %*
if errorlevel 1 pause
