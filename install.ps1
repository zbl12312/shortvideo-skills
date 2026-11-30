# Windows 安装入口：找到 Python 3.9 以上的版本，交给 install.py。
# 最简单的用法：双击同一个文件夹里的 install.cmd。
# 在 PowerShell 里用：powershell -ExecutionPolicy Bypass -File .\install.ps1 [参数]，参数见 -h
# 注意：这个文件要保存成「UTF-8 带 BOM」，否则 Windows PowerShell 5 会把中文读成乱码。
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$installer = Join-Path $here 'install.py'
# py -3 是 Python 官方安装包带的启动器，会挑最新的 3.x；python 可能是微软商店的占位程序，试一下能不能用
$candidates = @(@('py', '-3'), @('python'), @('python3'))
foreach ($c in $candidates) {
    $exe = $c[0]
    $pre = @($c | Select-Object -Skip 1)
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    & $exe @pre -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        & $exe @pre $installer @args
        exit $LASTEXITCODE
    }
}
Write-Host ''
Write-Host '没有找到 Python 3.9 以上的版本。' -ForegroundColor Red
Write-Host '  方法 1：在 PowerShell 里运行 winget install Python.Python.3.12'
Write-Host '  方法 2：到 https://www.python.org/downloads/ 下载安装，安装时勾选「Add python.exe to PATH」'
Write-Host '  装好后关掉这个窗口，重新打开再运行。'
exit 1
