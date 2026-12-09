@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "INTERACTIVE=0"
if "%~1"=="" set "INTERACTIVE=1"
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" goto archok
if /i "%PROCESSOR_ARCHITEW6432%"=="AMD64" goto archok
echo 当前一键版支持 64 位英特尔或 AMD 的 Windows 10 / 11。
goto fail
:archok
set "SSHOME=%LOCALAPPDATA%\SubtitleStudio"
if defined SUBTITLE_STUDIO_HOME set "SSHOME=%SUBTITLE_STUDIO_HOME%"
set "SSPACK=launcher\python\win-x64.tar.gz"
set "SSBASE=%SSHOME%\py-win-x64-952f83b16f7e"
set "SSEXE=%SSBASE%\python\python.exe"
if exist "%SSEXE%" if exist "%SSBASE%\.extracted" goto run
echo 正在校验并解压随包 Python，首次使用约需几秒钟…
if not exist "%SSPACK%" goto missing
"%SystemRoot%\System32\certutil.exe" -hashfile "%SSPACK%" SHA256 | "%SystemRoot%\System32\findstr.exe" /i /c:"952f83b16f7e8023bac5e1c48dba9e4c1b9a14d63341eb5433c05869093acb97" >nul
if errorlevel 1 goto missing
if not exist "%SSHOME%" mkdir "%SSHOME%"
set "SSTMP=%SSHOME%\extract-%RANDOM%-%RANDOM%"
mkdir "%SSTMP%" || goto fail
"%SystemRoot%\System32\tar.exe" -xzf "%SSPACK%" -C "%SSTMP%" || goto unpack
if not exist "%SSTMP%\python\python.exe" goto unpack
type nul > "%SSTMP%\.extracted"
if exist "%SSBASE%" if not exist "%SSBASE%\.extracted" move "%SSBASE%" "%SSTMP%.previous" >nul
if exist "%SSBASE%" if not exist "%SSEXE%" move "%SSBASE%" "%SSTMP%.previous" >nul
if not exist "%SSBASE%" move "%SSTMP%" "%SSBASE%" >nul
:run
"%SSEXE%" -I -X utf8 -u launcher\app.py win-x64 "%SSHOME%" %*
if errorlevel 1 goto fail
popd
exit /b 0
:missing
echo 缺少运行文件或校验失败。请完整解压发布页的 subtitle-studio.zip，源码包不含 Python。
goto fail
:unpack
echo 解压失败。请检查磁盘空间、系统自带的 tar.exe 和当前账户目录的写入权限。
:fail
echo 操作未完成。请查看上方原因，修复后再次双击。
if "%INTERACTIVE%"=="1" pause
popd
exit /b 1
