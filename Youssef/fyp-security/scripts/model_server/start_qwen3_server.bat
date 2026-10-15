@echo off
cd /d "%~dp0\..\.."
conda run --no-capture-output -n fyp-ai python scripts/model_server/manage_server.py start
