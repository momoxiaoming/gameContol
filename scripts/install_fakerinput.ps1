#Requires -Version 5.1
#Requires -RunAsAdministrator

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$PackagePath
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$expectedHash = "4C0AEFB7340051A91D606776243298B5CD1143EF5508BBAE6800C474F9ED0840"

if (-not (Test-Path -LiteralPath $PackagePath -PathType Leaf)) {
    throw "未找到内置 FakerInput 安装包：$PackagePath"
}

$actualHash = (Get-FileHash -LiteralPath $PackagePath -Algorithm SHA256).Hash
if ($actualHash -ne $expectedHash) {
    throw "内置 FakerInput 安装包 SHA-256 校验失败"
}

$signature = Get-AuthenticodeSignature -LiteralPath $PackagePath
if ($signature.Status -ne "Valid") {
    throw "FakerInput 安装包签名校验失败：$($signature.Status)"
}

$process = Start-Process -FilePath "msiexec.exe" -ArgumentList @("/i", "`"$PackagePath`"") -Wait -PassThru
if ($process.ExitCode -eq 3010) {
    Write-Output "RESTART_REQUIRED"
    exit 0
}
if ($process.ExitCode -ne 0) {
    throw "FakerInput 安装程序退出码：$($process.ExitCode)"
}

Write-Output "INSTALL_COMPLETED"
