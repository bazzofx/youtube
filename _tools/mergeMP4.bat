@echo off
rem ============================================================
rem  ZenWarriorSounds - video build wrapper
rem  Usage:  mergeMP4 [videoN] [options]
rem  Examples:
rem      mergeMP4                  latest videoN, full render (YouTube format)
rem      mergeMP4 video2           render video2, 1920x1080 (default)
rem      mergeMP4 video2 -Instagram
rem            render video2 in 1080x1920 portrait (9:16)
rem      mergeMP4 video2 -Loop
rem            render once, then repeat to at least 1 hour ->
rem            final\1_hour_<title>_<date>_youtube.mp4
rem      mergeMP4 video2 -Minutes 5
rem            preview render of the first 5 minutes (goes to video2\work\)
rem      mergeMP4 video2 -Minutes 5 -Fast -Instagram
rem            quick preview check in Instagram format
rem
rem  target_duration in manifest.txt also triggers the repeat-to-length
rem  behavior (renders once, then concatenates copies - no re-encode).
rem ============================================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\buildVideo.ps1" %*
