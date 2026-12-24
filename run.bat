@echo off
setlocal
set "PY=C:\Users\kkos-leo\AppData\Local\Programs\Python\Python312\python.exe"
if exist "%PY%" (
  "%PY%" "%~dp0main.py" %*
) else (
  python "%~dp0main.py" %*
)
endlocal
