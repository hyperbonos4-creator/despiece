# Genera/reemplaza Desktop\despiece.zip sin cachés ni entornos.
# Entradas ZIP con separador POSIX "/" (portable en Linux/macOS/Windows).
$ErrorActionPreference = "Stop"

$src = Resolve-Path (Join-Path $PSScriptRoot "..")
$dst = Join-Path ([Environment]::GetFolderPath("Desktop")) "despiece.zip"
$stage = Join-Path ([System.IO.Path]::GetTempPath()) ("despiece_zip_" + [guid]::NewGuid().ToString("N"))

$topExclude = @(
    ".venv", ".git", "output", ".pytest_cache", ".mypy_cache", "dist",
    ".ruff_cache", ".idea", ".vscode", ".cursor", "node_modules", "design-system"
)

function Should-Skip([System.IO.FileSystemInfo] $item, [string] $root) {
    $rel = $item.FullName.Substring($root.Length).TrimStart("\", "/")
    $parts = $rel -split "[\\/]"
    foreach ($p in $parts) {
        if ($topExclude -contains $p) { return $true }
        if ($p -eq "__pycache__") { return $true }
        if ($p -like "*.egg-info") { return $true }
    }
    if (-not $item.PSIsContainer) {
        if ($item.Extension -in @(".pyc", ".pyo")) { return $true }
        if ($item.Name -eq "Thumbs.db") { return $true }
    }
    return $false
}

try {
    New-Item -ItemType Directory -Path $stage | Out-Null
    $rootPath = $src.Path

    Get-ChildItem -Path $rootPath -Recurse -Force | ForEach-Object {
        if (Should-Skip $_ $rootPath) { return }
        $rel = $_.FullName.Substring($rootPath.Length).TrimStart("\", "/")
        $target = Join-Path $stage $rel
        if ($_.PSIsContainer) {
            if (-not (Test-Path $target)) {
                New-Item -ItemType Directory -Path $target | Out-Null
            }
        } else {
            $parent = Split-Path $target -Parent
            if (-not (Test-Path $parent)) {
                New-Item -ItemType Directory -Path $parent -Force | Out-Null
            }
            Copy-Item -LiteralPath $_.FullName -Destination $target -Force
        }
    }

    if (Test-Path $dst) { Remove-Item $dst -Force }

    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem

    $zip = [System.IO.Compression.ZipFile]::Open($dst, [System.IO.Compression.ZipArchiveMode]::Create)
    try {
        Get-ChildItem -Path $stage -Recurse -File -Force | ForEach-Object {
            $rel = $_.FullName.Substring($stage.Length).TrimStart("\", "/")
            $entryName = ($rel -replace "\\", "/")
            [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                $zip,
                $_.FullName,
                $entryName,
                [System.IO.Compression.CompressionLevel]::Optimal
            )
        }
    } finally {
        $zip.Dispose()
    }

    $pycInZip = 0
    $backslashEntries = 0
    $zipRead = [System.IO.Compression.ZipFile]::OpenRead($dst)
    try {
        foreach ($e in $zipRead.Entries) {
            if ($e.FullName -match "__pycache__|\.pyc$") { $pycInZip++ }
            if ($e.FullName.Contains("\")) { $backslashEntries++ }
        }
        $entryCount = $zipRead.Entries.Count
    } finally {
        $zipRead.Dispose()
    }
    if ($pycInZip -gt 0) {
        throw "ZIP contiene $pycInZip entradas .pyc/__pycache__; abortando."
    }
    if ($backslashEntries -gt 0) {
        throw "ZIP contiene $backslashEntries rutas con '\'; use solo '/'."
    }

    Get-Item $dst | Format-List FullName, Length, LastWriteTime
    Write-Host "OK: $dst ($entryCount entradas, rutas POSIX, sin .pyc)"
}
finally {
    if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
}
