@echo off
setlocal
cd /d "%~dp0"
python -m pip install -r requirements.txt
set GRADIO_ANALYTICS_ENABLED=False
if not defined PORT set PORT=7860
python app.py
endlocal
