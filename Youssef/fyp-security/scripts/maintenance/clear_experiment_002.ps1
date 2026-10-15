param(
    [switch]$SharedMemoryOnly,
    [switch]$AllRuntime,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
if ($SharedMemoryOnly -eq $AllRuntime) {
    throw 'Choose exactly one: -SharedMemoryOnly or -AllRuntime.'
}
$repoRoot = (Resolve-Path -LiteralPath (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))).Path
$outputsRoot = Join-Path $repoRoot 'experiments\experiment_002_stateful_multi_agent\outputs'
$memoryRoot = Join-Path $repoRoot 'memory\experiment_002'
$runtimeRoot = Join-Path $repoRoot '.runtime'

function Get-NativePath([string]$LiteralPath) {
    if ($LiteralPath.StartsWith('\\?\')) { return $LiteralPath }
    if ($LiteralPath.StartsWith('\\')) { return '\\?\UNC\' + $LiteralPath.Substring(2) }
    return '\\?\' + $LiteralPath
}

function Assert-SafePath([string]$LiteralPath) {
    if ($LiteralPath.StartsWith('\\?\UNC\')) { $LiteralPath = '\\' + $LiteralPath.Substring(8) }
    elseif ($LiteralPath.StartsWith('\\?\')) { $LiteralPath = $LiteralPath.Substring(4) }
    $absolute = [IO.Path]::GetFullPath($LiteralPath)
    if (-not $absolute.StartsWith($repoRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Cleanup target leaves this repository: $absolute"
    }
    $current = $absolute
    while ($current -and $current -ne $repoRoot) {
        if (Test-Path -LiteralPath (Get-NativePath $current)) {
            $item = Get-Item -LiteralPath (Get-NativePath $current) -Force
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "Cleanup refuses linked/reparse targets: $current"
            }
        }
        $current = Split-Path -Parent $current
    }
    return $absolute
}

$activeUi = @(Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq 'python.exe' -and $_.CommandLine -like '*experiment_002_stateful_multi_agent*ui.py*'
})
if ($activeUi.Count -and -not $DryRun) {
    throw 'Stop Experiment 002 Streamlit with Ctrl+C before cleanup; a running session can recreate state.'
}

$targets = [Collections.Generic.List[string]]::new()
foreach ($suffix in @('', '-wal', '-shm', '-journal')) {
    $target = Join-Path $memoryRoot ('shared_memory.db' + $suffix)
    if (Test-Path -LiteralPath $target) { $targets.Add((Assert-SafePath $target)) }
}
if ($AllRuntime) {
    $conversations = Join-Path $memoryRoot 'conversations'
    if (Test-Path -LiteralPath $conversations) { $targets.Add((Assert-SafePath $conversations)) }
    if (Test-Path -LiteralPath $outputsRoot) {
        foreach ($item in (Get-ChildItem -LiteralPath $outputsRoot -Force)) {
            if ($item.Name -ne '.gitkeep') { $targets.Add((Assert-SafePath $item.FullName)) }
        }
    }
    if (Test-Path -LiteralPath $runtimeRoot) {
        foreach ($item in (Get-ChildItem -LiteralPath $runtimeRoot -Directory -Force)) {
            if ($item.Name -match '^(pytest-(e002|experiment-002)|experiment-002-|t2cw)') {
                $targets.Add((Assert-SafePath $item.FullName))
            }
        }
        $partialBackups = Join-Path $runtimeRoot 'backups'
        if (Test-Path -LiteralPath $partialBackups) {
            foreach ($item in (Get-ChildItem -LiteralPath $partialBackups -Directory -Force)) {
                if ($item.Name -like 'experiment-002-context-web-*') {
                    $targets.Add((Assert-SafePath $item.FullName))
                }
            }
        }
    }
}

$entries = [Collections.Generic.List[object]]::new()
function Add-SafeEntries([string]$LiteralPath) {
    $safe = Assert-SafePath $LiteralPath
    $item = Get-Item -LiteralPath (Get-NativePath $safe) -Force
    $entries.Add([pscustomobject]@{Path=$safe;Directory=$item.PSIsContainer;
        Bytes=$(if ($item.PSIsContainer) {0} else {$item.Length});ModifiedUtc=$item.LastWriteTimeUtc.ToString('o')})
    if ($item.PSIsContainer) {
        foreach ($child in (Get-ChildItem -LiteralPath (Get-NativePath $safe) -Force)) { Add-SafeEntries $child.FullName }
    }
}
foreach ($target in $targets) { Add-SafeEntries $target }
$inventoryRoot = Join-Path $repoRoot 'docs\evidence\experiment-002-context-web'
New-Item -ItemType Directory -Path $inventoryRoot -Force | Out-Null
$inventory = Join-Path $inventoryRoot ('cleanup-' + [guid]::NewGuid().ToString() + '.json')
$manifest = [ordered]@{TimestampUtc=[DateTime]::UtcNow.ToString('o');Mode=$(if ($AllRuntime) {'all_runtime'} else {'shared_memory_only'});
    DryRun=[bool]$DryRun;Roots=$targets.ToArray();Entries=$entries.ToArray();Status='planned'}
$manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $inventory -Encoding utf8
if (-not $DryRun) {
    foreach ($target in $targets) {
        $checked = Assert-SafePath $target
        Remove-Item -LiteralPath (Get-NativePath $checked) -Recurse -Force -ErrorAction Stop
        if (Test-Path -LiteralPath (Get-NativePath $checked)) { throw "Cleanup did not remove $checked" }
    }
    $manifest.Status = 'completed'
    $manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $inventory -Encoding utf8
}
[pscustomobject]@{Status=$manifest.Status;RootCount=$targets.Count;EntryCount=$entries.Count;
    Bytes=($entries | Measure-Object -Property Bytes -Sum).Sum;Inventory=$inventory} | ConvertTo-Json
