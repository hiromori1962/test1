@echo off
rem Windows 用の実行ファイル（dist\Sekisan\Sekisan.exe）を作成する
python -m venv .venv
call .venv\Scripts\activate
pip install -e .[dev]
pyinstaller --noconfirm --windowed --name Sekisan --paths src src\sekisan\__main__.py
echo.
echo 完了: dist\Sekisan\Sekisan.exe
pause
