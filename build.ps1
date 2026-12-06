$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

$configPath = Join-Path $projectRoot "config\settings.json"
$appConfig = Get-Content $configPath -Raw | ConvertFrom-Json
$appVersion = $appConfig.version
if ($appVersion -notmatch '^\d+(\.\d+){1,3}$') {
    throw "Set a numeric app version in config\settings.json (for example 1.0.0)."
}

$isccCommand = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($isccCommand) {
    $isccPath = $isccCommand.Source
} else {
    $isccCandidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        (Join-Path ([Environment]::GetFolderPath("ProgramFilesX86")) "Inno Setup 6\ISCC.exe"),
        (Join-Path ([Environment]::GetFolderPath("ProgramFiles")) "Inno Setup 6\ISCC.exe")
    )
    $isccPath = $isccCandidates | Where-Object { Test-Path $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $isccPath) {
    throw "Inno Setup 6 is required. Install it, then rerun this script."
}

$logoRelativePath = $appConfig.branding.logo_path
if (-not $logoRelativePath -or [System.IO.Path]::IsPathRooted($logoRelativePath)) {
    throw "branding.logo_path in config\settings.json must be a project-relative path."
}

$logoPath = [System.IO.Path]::GetFullPath(
    (Join-Path $projectRoot $logoRelativePath)
)
$projectRootPrefix = [System.IO.Path]::GetFullPath($projectRoot).TrimEnd(
    [System.IO.Path]::DirectorySeparatorChar
) + [System.IO.Path]::DirectorySeparatorChar
if (-not $logoPath.StartsWith(
        $projectRootPrefix,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
    throw "The configured logo must be inside the project directory."
}
if (-not (Test-Path $logoPath -PathType Leaf)) {
    throw "The configured logo was not found: $logoPath"
}

$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCommand) {
    throw "Python was not found on PATH. Install Python 3 and run this script again."
}

$buildEnvironment = Join-Path $projectRoot ".build-venv"
$buildPython = Join-Path $buildEnvironment "Scripts\python.exe"
$configData = "$(Join-Path $projectRoot 'config\settings.json');config"
$logoDestination = Split-Path -Parent $logoRelativePath
if (-not $logoDestination) {
    $logoDestination = "."
}
$logoData = "$logoPath;$logoDestination"
$templateData = "$(Join-Path $projectRoot 'assets\templates');assets\templates"
$distDirectory = Join-Path $projectRoot "dist"
$workDirectory = Join-Path $projectRoot "build\pyinstaller"
$specDirectory = Join-Path $projectRoot "build"
$iconPath = Join-Path $specDirectory "FlutterToolkit.ico"
$innoScript = Join-Path $projectRoot "installer\windows\FlutterToolkit.iss"

if (-not (Test-Path $buildPython)) {
    & $pythonCommand.Source -m venv $buildEnvironment
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create the build environment."
    }
}

& $buildPython -m pip install -r (Join-Path $projectRoot "requirements-build.txt")
if ($LASTEXITCODE -ne 0) {
    throw "Could not install the build dependencies."
}

& $buildPython (Join-Path $projectRoot "build_icon.py") $iconPath
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $iconPath -PathType Leaf)) {
    throw "Could not create the Flutter Toolkit application icon."
}

& $buildPython -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name FlutterToolkit `
    --icon $iconPath `
    --add-data $configData `
    --add-data $logoData `
    --add-data $templateData `
    --distpath $distDirectory `
    --workpath $workDirectory `
    --specpath $specDirectory `
    (Join-Path $projectRoot "main.py")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed to build Flutter Toolkit."
}

$outputPath = Join-Path $projectRoot "dist\FlutterToolkit\FlutterToolkit.exe"
if (-not (Test-Path $outputPath)) {
    throw "The build finished without producing $outputPath."
}

& $isccPath "/DAppVersion=$appVersion" "/DAppIconPath=$iconPath" $innoScript
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup failed to create the installer."
}

$installerPath = Join-Path $distDirectory "FlutterToolkit-Setup-$appVersion.exe"
if (-not (Test-Path $installerPath)) {
    throw "Inno Setup finished without producing $installerPath."
}

Write-Host "Application build: $outputPath"
Write-Host "Installer build:   $installerPath"
