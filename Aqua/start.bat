@echo off
title AquaFlow — Water Planning Prototype
echo Starting AquaFlow server at http://localhost:8000 ...
start "" http://localhost:8000
python -m backend.server 8000
pause
