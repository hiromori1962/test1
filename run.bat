@echo off
rem 開発用の起動（初回は build_windows.bat か pip install -e . を実行）
call .venv\Scripts\activate 2>nul
python -m sekisan %*
