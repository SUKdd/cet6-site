@echo off
cd /d "%~dp0"
start "" http://localhost:8360
node server.js
