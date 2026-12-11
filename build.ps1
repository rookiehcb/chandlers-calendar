param(
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Compiler,
    [ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version = '1.0.0',
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'dist'),
    [switch]$TestBuild
)

$ErrorActionPreference = 'Stop'
$Python = (Resolve-Path -LiteralPath $Python).Path
$Compiler = (Resolve-Path -LiteralPath $Compiler).Path
$OutputDirectory = (New-Item -ItemType Directory -Path $OutputDirectory -Force).FullName
$architecture = & $Python -c "import platform; print(platform.machine().upper())"
if ($LASTEXITCODE -ne 0 -or $architecture -ne 'AMD64') {
    throw 'Build with a 64-bit x86 Windows Python environment.'
}

$name = if ($TestBuild) { 'ChandlersCalendarSetupTest' } else { 'ChandlersCalendar' }
$product = if ($TestBuild) { "Chandler's Calendar (Setup Test)" } else { "Chandler's Calendar" }
$buildRoot = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ('chandler-build-' + [Guid]::NewGuid().ToString('N')))).FullName
$versionTuple = ($Version.Split('.') + '0') -join ', '
$versionFile = Join-Path $buildRoot 'version.txt'
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($versionTuple), prodvers=($versionTuple),
    mask=0x3f, flags=0, OS=0x40004, fileType=0x1, subtype=0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('FileDescription', "$product"),
      StringStruct('FileVersion', '$Version'),
      StringStruct('OriginalFilename', '$name.exe'),
      StringStruct('ProductName', "$product"),
      StringStruct('ProductVersion', '$Version')
    ])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -LiteralPath $versionFile -Encoding utf8

$bundleRoot = Join-Path $buildRoot 'bundle'
$previousCache = $env:PYINSTALLER_CONFIG_DIR
try {
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $buildRoot 'cache'
    & $Python -m PyInstaller --noconfirm --clean --onedir --windowed --name $name --version-file $versionFile `
        --distpath $bundleRoot --workpath (Join-Path $buildRoot 'work') --specpath $buildRoot `
        --copy-metadata PySide6-Essentials --copy-metadata shiboken6 --copy-metadata lunar-python `
        (Join-Path $PSScriptRoot 'main.py')
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE. Build files: $buildRoot" }
} finally {
    $env:PYINSTALLER_CONFIG_DIR = $previousCache
}

$payload = Join-Path $bundleRoot $name
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'LICENSE') -Destination $payload
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'THIRD-PARTY-NOTICES.md') -Destination $payload
foreach ($license in @('LGPL-3.0-only.txt', 'GPL-3.0-only.txt')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot "licenses\$license") -Destination $payload
}
$pythonHome = & $Python -c "import sys; print(sys.base_prefix)"
foreach ($licenseName in @('LICENSE_PYTHON.txt', 'LICENSE.txt')) {
    $licensePath = Join-Path $pythonHome $licenseName
    if (Test-Path -LiteralPath $licensePath -PathType Leaf) {
        Copy-Item -LiteralPath $licensePath -Destination (Join-Path $payload 'LICENSE-Python.txt')
        break
    }
}

$arguments = @("/DAppVersion=$Version", "/DPayload=$payload", "/O$OutputDirectory")
if ($TestBuild) { $arguments += '/DTestBuild' }
& $Compiler @arguments (Join-Path $PSScriptRoot 'installer.iss')
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE." }
Get-Item -LiteralPath (Join-Path $OutputDirectory "$name-Setup-$Version-x64.exe")
$resolvedBuild = (Resolve-Path -LiteralPath $buildRoot).Path
$resolvedTemp = (Resolve-Path -LiteralPath ([IO.Path]::GetTempPath())).Path.TrimEnd('\')
if ([IO.Path]::GetDirectoryName($resolvedBuild) -eq $resolvedTemp -and
    [IO.Path]::GetFileName($resolvedBuild).StartsWith('chandler-build-')) {
    Remove-Item -LiteralPath $resolvedBuild -Recurse -Force
}
