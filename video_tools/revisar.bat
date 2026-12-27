@echo off
cd /d "%~dp0.."
start "" http://localhost:5070
env\Scripts\python.exe video_tools\review_app.py
pause
