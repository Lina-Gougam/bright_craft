@echo off
start "SATIM alerts - keep open" /min powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0satim-popup.ps1"