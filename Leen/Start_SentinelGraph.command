#!/bin/zsh
cd -- "${0:A:h}"
export PYTHONDONTWRITEBYTECODE=1
exec python3 frontend/server.py --port 8765
