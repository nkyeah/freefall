# Build just the preview, next to the files of a Windows v0.3.0 installation or a portable copy.
param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $Destination).Path
foreach ($part in @('bin\freefall-windows.exe','brain\python\python.exe')) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $part) -PathType Leaf)) { throw "Missing $part" }
}
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$logo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\..\assets\freefall-logo-light.png')).Path
$refs = @('WPF\WindowsBase','WPF\PresentationFramework','WPF\PresentationCore','System.Xaml','System.Web.Extensions')
$flags = foreach ($ref in $refs) { "/reference:$framework\$ref.dll" }
& "$framework\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 @flags `
    "/resource:$PSScriptRoot\Preview.xaml,Preview.xaml" "/resource:$logo,Logo.png" `
    "/out:$root\FreefallPreview.exe" "$PSScriptRoot\Preview.cs"
if ($LASTEXITCODE -ne 0) { throw 'C# compilation failed.' }
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'preview.py') -Destination $root -Force
