#Requires -Version 5.1
#Requires -RunAsAdministrator

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$PackagePath,
    [string]$WorkDirectory = (Join-Path $env:LOCALAPPDATA "GameControl\packages\Interception\v1.0.1"),
    [string]$DriverDirectory = (Join-Path $env:LOCALAPPDATA "GameControl\drivers\Interception\v1.0.1\x64")
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$expectedHash = "AD038963D6413055765128B0B931F6E765147C9916DBA79E65D872B261F9AF10"

if (-not (Test-Path -LiteralPath $PackagePath -PathType Leaf)) {
    throw "未找到内置 Interception 安装包：$PackagePath"
}

$actualHash = (Get-FileHash -LiteralPath $PackagePath -Algorithm SHA256).Hash
if ($actualHash -ne $expectedHash) {
    throw "内置 Interception 安装包 SHA-256 校验失败"
}

New-Item -ItemType Directory -Path $WorkDirectory -Force | Out-Null
Expand-Archive -LiteralPath $PackagePath -DestinationPath $WorkDirectory -Force

$installer = Get-ChildItem -LiteralPath $WorkDirectory -Recurse -File -Filter "install-interception.exe" |
    Select-Object -First 1
if ($null -eq $installer) {
    throw "官方 Interception 发布包中未找到 install-interception.exe"
}

$process = Start-Process -FilePath $installer.FullName -ArgumentList "/install" -Wait -PassThru
if ($process.ExitCode -eq 3010) {
    Write-Output "RESTART_REQUIRED"
} elseif ($process.ExitCode -ne 0) {
    throw "Interception 安装程序退出码：$($process.ExitCode)"
}

$dll = Get-ChildItem -LiteralPath $WorkDirectory -Recurse -File -Filter "interception.dll" |
    Where-Object { $_.FullName -match "(?i)\\(x64|amd64)\\" } |
    Select-Object -First 1
if ($null -eq $dll) {
    throw "官方 Interception 发布包中未找到 x64 interception.dll"
}

New-Item -ItemType Directory -Path $DriverDirectory -Force | Out-Null
Copy-Item -LiteralPath $dll.FullName -Destination (Join-Path $DriverDirectory "interception.dll") -Force
Write-Output "INSTALL_COMPLETED"
