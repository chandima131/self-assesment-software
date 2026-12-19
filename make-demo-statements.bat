@echo off
rem Creates 13 made-up monthly Monzo-style PDFs (tax year 2025-26) in demo-statements\
cd /d "%~dp0backend"
call .venv\Scripts\activate.bat
python -m scripts.make_demo_statements ..\demo-statements
