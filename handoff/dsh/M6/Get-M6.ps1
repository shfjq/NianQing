#requires -Version 5.1
<#
.SYNOPSIS
Downloads and independently extracts the fixed M6.2 zero-network native-route diagnostic delivery. Makes no model calls.
.DESCRIPTION
ExpectedSumsSha256 must come from the final trusted handoff instruction, independently
of the downloaded SHA256SUMS. A checksum file from the same server alone is not a
trust anchor. The bootstrap script must also be verified before this script runs.
No retry, overwrite, deletion, API configuration, or automatic test execution occurs.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('\A[0-9a-fA-F]{40}\z')]
    [string]$Commit,

    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$Destination,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('\A[0-9a-fA-F]{64}\z')]
    [string]$ExpectedSumsSha256
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Commit = $Commit.ToLowerInvariant()
$ExpectedSumsSha256 = $ExpectedSumsSha256.ToLowerInvariant()
$sourceCommit = '2e43e30458592e55880ef39363fe63f6a5726b37'
$parentDeliveryCommit = '227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc'
$previousDiagnosticDeliveryCommit = 'c8701e30e900bea7dd5d1fd01c98135f5bc675ee'
$legacySourceCommit = '64e8cf41a62b9e7d15931202a3f9f8830fe9365d'
$candidateSourceCommit = '2d4bd579491f1cea2e05b1236fbc06c501d44d40'
$packageRoot = 'nianqing-m62-native-zero-dsh-20261204'
$expectedFiles = @(
    'README.md', 'manifest.json', 'package.zip', 'Get-M6.ps1',
    'WINDOWS-LIMITATIONS.md', 'TEST-REPORT.md', 'INVESTIGATION.md',
    'OFFLINE-REPORT.md', 'CONTINUATION.md')
$maxEntries = 5000
$maxExpandedBytes = [long](150 * 1024 * 1024)
$startedUtc = [DateTime]::UtcNow.ToString('o')
$stage = 'VALIDATE_DESTINATION'
$createdDestination = $false
$fullDestination = $null
$fileHashes = [ordered]@{}
$verifiedFiles = @()
$archiveEntries = $null
$archiveUncompressedBytes = $null
$status = 'FAILED_NO_RETRY'
$errorCode = $null
$utf8 = New-Object System.Text.UTF8Encoding($false, $true)

function Assert-NoReparseAncestors {
    param([string]$Path)
    $cursor = [System.IO.Path]::GetFullPath($Path)
    while (-not [string]::IsNullOrEmpty($cursor)) {
        if (Test-Path -LiteralPath $cursor) {
            $item = Get-Item -LiteralPath $cursor -Force
            if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'UNSAFE_REPARSE_POINT'
            }
        }
        $parent = [System.IO.Path]::GetDirectoryName($cursor)
        if ($parent -eq $cursor) { break }
        $cursor = $parent
    }
}

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Receive-FixedFile {
    param([string]$Name, [long]$MaximumBytes)
    if (($Name -cne 'SHA256SUMS') -and ($expectedFiles -cnotcontains $Name)) {
        throw 'UNEXPECTED_DOWNLOAD_NAME'
    }
    $uri = [Uri]('https://raw.githubusercontent.com/shfjq/NianQing/' +
        $Commit + '/handoff/dsh/M6/' + $Name)
    if (($uri.Scheme -cne 'https') -or
        ($uri.DnsSafeHost -cne 'raw.githubusercontent.com') -or
        (-not $uri.IsDefaultPort) -or ($uri.UserInfo.Length -ne 0) -or
        ($uri.Query.Length -ne 0) -or ($uri.Fragment.Length -ne 0)) {
        throw 'UNSAFE_DOWNLOAD_URI'
    }
    $request = [System.Net.HttpWebRequest]::Create($uri)
    $request.Method = 'GET'
    $request.AllowAutoRedirect = $false
    $request.Timeout = 30000
    $request.ReadWriteTimeout = 30000
    $request.UseDefaultCredentials = $false
    $request.PreAuthenticate = $false
    $request.KeepAlive = $false
    $request.AutomaticDecompression = [System.Net.DecompressionMethods]::None
    $request.UserAgent = 'NianQing-M62-DSH-Native-Zero-Delivery/1'
    $response = $null
    $inputStream = $null
    $outputStream = $null
    try {
        # One HTTP attempt only. Redirects and non-200 responses are refusals.
        $response = [System.Net.HttpWebResponse]$request.GetResponse()
        if (([int]$response.StatusCode -ne 200) -or
            ($response.ResponseUri.AbsoluteUri -cne $uri.AbsoluteUri) -or
            ($response.ContentLength -gt $MaximumBytes)) {
            throw 'HTTP_RESPONSE_REFUSED'
        }
        $inputStream = $response.GetResponseStream()
        $outputStream = [System.IO.File]::Open(
            (Join-Path $fullDestination $Name),
            [System.IO.FileMode]::CreateNew,
            [System.IO.FileAccess]::Write,
            [System.IO.FileShare]::None)
        $buffer = New-Object byte[] 65536
        $received = [long]0
        while (($read = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            if ($read -gt ($MaximumBytes - $received)) { throw 'DOWNLOAD_TOO_LARGE' }
            $outputStream.Write($buffer, 0, $read)
            $received += $read
        }
        if (($received -eq 0) -or
            (($response.ContentLength -ge 0) -and
             ($received -ne $response.ContentLength))) {
            throw 'INCOMPLETE_DOWNLOAD'
        }
        $outputStream.Flush($true)
    }
    finally {
        if ($null -ne $outputStream) { $outputStream.Dispose() }
        if ($null -ne $inputStream) { $inputStream.Dispose() }
        if ($null -ne $response) { $response.Dispose() }
        $request.Abort()
    }
}

function Assert-ObjectShape {
    param($Value, [string[]]$Names)
    if ($null -eq $Value -or
        -not ($Value -is [System.Management.Automation.PSCustomObject])) {
        throw 'MANIFEST_OBJECT_REQUIRED'
    }
    $properties = @($Value.PSObject.Properties)
    if ($properties.Count -ne $Names.Count) { throw 'MANIFEST_KEYS_REFUSED' }
    foreach ($property in $properties) {
        if ($Names -cnotcontains $property.Name) { throw 'MANIFEST_KEYS_REFUSED' }
    }
}

function Assert-StringValue {
    param($Value, [string]$Expected)
    if (-not ($Value -is [string]) -or $Value -cne $Expected) {
        throw 'MANIFEST_STRING_REFUSED'
    }
}

function Assert-IntegerValue {
    param($Value, [long]$Expected)
    if ((-not ($Value -is [int]) -and -not ($Value -is [long])) -or
        $Value -ne $Expected) {
        throw 'MANIFEST_INTEGER_REFUSED'
    }
}

function Assert-BooleanValue {
    param($Value, [bool]$Expected)
    if (-not ($Value -is [bool]) -or $Value -ne $Expected) {
        throw 'MANIFEST_BOOLEAN_REFUSED'
    }
}

function Assert-DeliveryManifest {
    $text = $utf8.GetString([System.IO.File]::ReadAllBytes(
        (Join-Path $fullDestination 'manifest.json')))
    # This fixed schema needs no JSON escapes. Reject them to make duplicate-key
    # detection independent of ConvertFrom-Json's duplicate/case handling in 5.1.
    if ($text.Contains('\') -or
        $text.StartsWith([string][char]0xFEFF, [StringComparison]::Ordinal)) {
        throw 'MANIFEST_ENCODING_REFUSED'
    }
    $keys = New-Object 'System.Collections.Generic.HashSet[string]' (
        [System.StringComparer]::OrdinalIgnoreCase)
    foreach ($match in [regex]::Matches($text, '"(?<key>[^"\\]*)"\s*:')) {
        if (-not $keys.Add($match.Groups['key'].Value)) {
            throw 'MANIFEST_DUPLICATE_KEY'
        }
    }
    # Exclude comments and other non-JSON extensions some runtimes may accept.
    $nonStrings = [regex]::Replace($text, '"[^"\\]*"', '""')
    if ($nonStrings -notmatch '\A[\x20\t\r\n{}\[\],:0-9truefalsenull.\-+Ee"]*\z') {
        throw 'MANIFEST_JSON_REFUSED'
    }
    $manifest = ConvertFrom-Json -InputObject $text
    Assert-ObjectShape $manifest @(
        'task', 'sourceCommit', 'packageSha256', 'packageRoot', 'model',
        'requestLimit', 'maxOutputTokens', 'format', 'files', 'requirements',
        'budget', 'security', 'status', 'persistence', 'parentDeliveryCommit', 'continuation',
        'previousDiagnosticDeliveryCommit', 'diagnostic')
    Assert-StringValue $manifest.task 'M6.2'
    Assert-StringValue $manifest.sourceCommit $sourceCommit
    Assert-StringValue $manifest.parentDeliveryCommit $parentDeliveryCommit
    Assert-StringValue $manifest.previousDiagnosticDeliveryCommit $previousDiagnosticDeliveryCommit
    Assert-ObjectShape $manifest.diagnostic @(
        'legacySourceCommit', 'candidateSourceCommit', 'astrbotVersion', 'realContext',
        'nativeProvider', 'fakeCredentialOnly', 'httpTransportHardStop',
        'noProductionConfigRead', 'dnsAndSocketBlocked', 'currentRequestLimit')
    Assert-StringValue $manifest.diagnostic.legacySourceCommit $legacySourceCommit
    Assert-StringValue $manifest.diagnostic.candidateSourceCommit $candidateSourceCommit
    Assert-StringValue $manifest.diagnostic.astrbotVersion '4.29.4'
    foreach ($name in @('realContext', 'nativeProvider', 'fakeCredentialOnly',
            'httpTransportHardStop', 'noProductionConfigRead', 'dnsAndSocketBlocked')) {
        Assert-BooleanValue $manifest.diagnostic.$name $true
    }
    Assert-IntegerValue $manifest.diagnostic.currentRequestLimit 0
    if (-not ($manifest.packageSha256 -is [string]) -or
        $manifest.packageSha256 -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'MANIFEST_PACKAGE_HASH_REFUSED'
    }
    Assert-StringValue $manifest.packageSha256 $sums['package.zip']
    Assert-StringValue $manifest.packageRoot $packageRoot
    Assert-StringValue $manifest.model 'deepseek-flash'
    Assert-IntegerValue $manifest.requestLimit 0
    Assert-IntegerValue $manifest.maxOutputTokens 400
    Assert-StringValue $manifest.format 'nianqing-dsh-handoff/4'
    Assert-StringValue $manifest.status 'ZERO_NETWORK_NATIVE_ROUTE_DIAGNOSTIC_ONLY'
    $manifestFiles = @(
        'README.md', 'manifest.json', 'SHA256SUMS', 'package.zip', 'Get-M6.ps1',
        'WINDOWS-LIMITATIONS.md', 'TEST-REPORT.md', 'INVESTIGATION.md',
        'OFFLINE-REPORT.md', 'CONTINUATION.md')
    if (-not ($manifest.files -is [array]) -or
        $manifest.files.Count -ne $manifestFiles.Count) { throw 'MANIFEST_FILES_REFUSED' }
    for ($i = 0; $i -lt $manifestFiles.Count; $i++) {
        Assert-StringValue $manifest.files[$i] $manifestFiles[$i]
    }
    Assert-ObjectShape $manifest.requirements @(
        'os', 'python', 'astrbot', 'executionOwner', 'providerId', 'isolated', 'zeroCallPreflight')
    Assert-StringValue $manifest.requirements.os 'Windows'
    Assert-StringValue $manifest.requirements.python '3.12'
    Assert-StringValue $manifest.requirements.astrbot '4.29.4'
    Assert-StringValue $manifest.requirements.executionOwner 'DSH'
    Assert-StringValue $manifest.requirements.providerId 'nianqing-deepseek-flash'
    Assert-BooleanValue $manifest.requirements.isolated $true
    Assert-BooleanValue $manifest.requirements.zeroCallPreflight $true
    Assert-ObjectShape $manifest.budget @(
        'originalCap', 'parentSpent', 'remaining', 'replies', 'extractions',
        'realRequestsInThisPackage', 'outputTokensPerRequest', 'automaticRetry', 'probeRequests')
    Assert-IntegerValue $manifest.budget.originalCap 37
    Assert-IntegerValue $manifest.budget.parentSpent 9
    Assert-IntegerValue $manifest.budget.remaining 28
    Assert-IntegerValue $manifest.budget.replies 15
    Assert-IntegerValue $manifest.budget.extractions 13
    Assert-IntegerValue $manifest.budget.realRequestsInThisPackage 0
    Assert-IntegerValue $manifest.budget.outputTokensPerRequest 400
    Assert-BooleanValue $manifest.budget.automaticRetry $false
    Assert-IntegerValue $manifest.budget.probeRequests 0
    Assert-ObjectShape $manifest.continuation @(
        'originalException', 'sourceFixQualified', 'paidEnabled', 'parentCalls', 'maxRemaining')
    Assert-StringValue $manifest.continuation.originalException 'UNKNOWN'
    Assert-BooleanValue $manifest.continuation.sourceFixQualified $false
    Assert-BooleanValue $manifest.continuation.paidEnabled $false
    Assert-IntegerValue $manifest.continuation.parentCalls 9
    Assert-IntegerValue $manifest.continuation.maxRemaining 28
    Assert-ObjectShape $manifest.persistence @(
        'profile', 'productionProfile', 'scope', 'windowsDirectorySync',
        'productionWindowsWritesAllowed', 'hardwarePowerLossVerified')
    Assert-StringValue $manifest.persistence.profile 'synthetic-windows-file-sync-v1'
    Assert-StringValue $manifest.persistence.productionProfile 'production-strict-v1'
    Assert-StringValue $manifest.persistence.scope 'fresh-isolated-M6-databases-only'
    Assert-BooleanValue $manifest.persistence.windowsDirectorySync $false
    Assert-BooleanValue $manifest.persistence.productionWindowsWritesAllowed $false
    Assert-BooleanValue $manifest.persistence.hardwarePowerLossVerified $false
    Assert-ObjectShape $manifest.security @(
        'noSecrets', 'noPrivateUserData', 'noProductionDatabase', 'noProductionChanges',
        'noRealQQ', 'noRealModelCalls')
    foreach ($name in @('noSecrets', 'noPrivateUserData', 'noProductionDatabase',
            'noProductionChanges', 'noRealQQ', 'noRealModelCalls')) {
        Assert-BooleanValue $manifest.security.$name $true
    }
}

function Expand-ValidatedPackage {
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archiveStream = $null
    $archive = $null
    try {
        $archiveStream = [System.IO.File]::OpenRead((Join-Path $fullDestination 'package.zip'))
        $archive = New-Object System.IO.Compression.ZipArchive(
            $archiveStream, [System.IO.Compression.ZipArchiveMode]::Read, $false)
        if ($archive.Entries.Count -eq 0 -or $archive.Entries.Count -gt $maxEntries) {
            throw 'ZIP_ENTRY_COUNT_REFUSED'
        }
        $seen = New-Object 'System.Collections.Generic.HashSet[string]' (
            [System.StringComparer]::OrdinalIgnoreCase)
        $files = New-Object 'System.Collections.Generic.HashSet[string]' (
            [System.StringComparer]::OrdinalIgnoreCase)
        $directories = New-Object 'System.Collections.Generic.HashSet[string]' (
            [System.StringComparer]::OrdinalIgnoreCase)
        $total = [long]0
        foreach ($entry in $archive.Entries) {
            $name = $entry.FullName
            if ([string]::IsNullOrEmpty($name) -or $name.Length -gt 1024 -or
                $name.Contains('\') -or $name.Contains('//') -or
                $name.StartsWith('/') -or $name -match '[\x00-\x1f\x7f<>:"|?*]' -or
                (-not $name.StartsWith($packageRoot + '/', [StringComparison]::Ordinal))) {
                throw 'ZIP_PATH_REFUSED'
            }
            $isDirectory = $name.EndsWith('/')
            $relativeName = $name.TrimEnd([char]'/')
            $parts = $relativeName.Split([char]'/')
            if ($parts.Length -gt 64) { throw 'ZIP_PATH_DEPTH_REFUSED' }
            foreach ($part in $parts) {
                if ([string]::IsNullOrEmpty($part) -or $part.Length -gt 255 -or
                    $part -eq '.' -or $part -eq '..' -or
                    $part.EndsWith('.') -or $part.EndsWith(' ') -or
                    $part -match '^(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)') {
                    throw 'ZIP_WINDOWS_PATH_REFUSED'
                }
            }
            if (-not $seen.Add($relativeName)) { throw 'ZIP_DUPLICATE_PATH' }
            $attributes = ([long]$entry.ExternalAttributes) -band [long]4294967295
            $unixType = ($attributes -shr 16) -band 61440
            if (($attributes -band 1024) -ne 0 -or
                ($unixType -ne 0 -and $unixType -ne 32768 -and $unixType -ne 16384) -or
                ($isDirectory -and $unixType -eq 32768) -or
                (-not $isDirectory -and $unixType -eq 16384)) {
                throw 'ZIP_LINK_OR_SPECIAL_FILE_REFUSED'
            }
            if ($entry.Length -lt 0 -or $entry.Length -gt ($maxExpandedBytes - $total) -or
                ($isDirectory -and $entry.Length -ne 0)) { throw 'ZIP_SIZE_REFUSED' }
            $total += $entry.Length
            if ($isDirectory) {
                [void]$directories.Add($relativeName)
            }
            else {
                [void]$files.Add($relativeName)
            }
            for ($i = 1; $i -lt $parts.Length; $i++) {
                [void]$directories.Add(($parts[0..($i - 1)] -join '/'))
            }
        }
        foreach ($directory in $directories) {
            if ($files.Contains($directory)) { throw 'ZIP_FILE_DIRECTORY_CONFLICT' }
        }
        foreach ($forbidden in @('authorization.json', 'm6-minimum-authorized.json')) {
            if ($files.Contains($packageRoot + '/' + $forbidden) -or
                $directories.Contains($packageRoot + '/' + $forbidden)) {
                throw 'ZIP_OLD_ROOT_GRANT_REFUSED'
            }
        }
        foreach ($launcher in @('dsh_once.py', 'source/experiments/memory_m6/dsh_once.py')) {
            if ($files.Contains($packageRoot + '/' + $launcher) -or
                $directories.Contains($packageRoot + '/' + $launcher)) {
                throw 'ZIP_OLD_CURRENT_LAUNCHER_REFUSED'
            }
        }
        foreach ($required in @(
                'README.md', 'WINDOWS-LIMITATIONS.md', 'TEST-REPORT.md', 'INVESTIGATION.md',
                'OFFLINE-REPORT.md', 'CONTINUATION.md', 'plan.json', 'source/main.py',
                'source/nianqing/chat_diagnostics.py', 'source/nianqing/persistence.py',
                'source/experiments/memory_m6/continuation.py',
                'source/experiments/memory_m6/parent_snapshot.py',
                'source/experiments/memory_m6/offline_replay.py',
                'source/experiments/memory_m6/transport_diagnosis.py',
                'source/experiments/memory_m6/real_chain.py',
                'source/experiments/memory_m6/network_barrier.py',
                'source/experiments/memory_m6/native_route.py',
                'source/experiments/memory_m6/candidate-source2d.zip',
                'source/experiments/memory_m6/candidate-source-map.json',
                'source/experiments/memory_m6/legacy-source64.zip',
                'source/experiments/memory_m6/legacy-source-map.json')) {
            if (-not $files.Contains($packageRoot + '/' + $required)) {
                throw 'ZIP_REQUIRED_FILE_MISSING'
            }
        }
        $script:archiveEntries = $archive.Entries.Count
        $script:archiveUncompressedBytes = $total
        $extracted = Join-Path $fullDestination 'extracted'
        if (Test-Path -LiteralPath $extracted) { throw 'EXTRACTION_DESTINATION_EXISTS' }
        [void](New-Item -Path $extracted -ItemType Directory)
        Assert-NoReparseAncestors $extracted
        $extractionPrefix = [System.IO.Path]::GetFullPath($extracted) +
            [System.IO.Path]::DirectorySeparatorChar
        $buffer = New-Object byte[] 65536
        foreach ($entry in $archive.Entries) {
            $relative = $entry.FullName.Replace([char]'/', [System.IO.Path]::DirectorySeparatorChar)
            $target = [System.IO.Path]::GetFullPath((Join-Path $extracted $relative))
            if (-not $target.StartsWith($extractionPrefix, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'ZIP_EXTRACTION_ESCAPE'
            }
            if ($entry.FullName.EndsWith('/')) {
                [void][System.IO.Directory]::CreateDirectory($target)
                Assert-NoReparseAncestors $target
                continue
            }
            $parent = [System.IO.Path]::GetDirectoryName($target)
            [void][System.IO.Directory]::CreateDirectory($parent)
            Assert-NoReparseAncestors $parent
            $entryStream = $null
            $fileStream = $null
            try {
                $entryStream = $entry.Open()
                $fileStream = [System.IO.File]::Open($target, [System.IO.FileMode]::CreateNew,
                    [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
                $written = [long]0
                while (($read = $entryStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                    if ($read -gt ($entry.Length - $written)) { throw 'ZIP_LENGTH_MISMATCH' }
                    $fileStream.Write($buffer, 0, $read)
                    $written += $read
                }
                if ($written -ne $entry.Length) { throw 'ZIP_LENGTH_MISMATCH' }
                $fileStream.Flush($true)
            }
            finally {
                if ($null -ne $fileStream) { $fileStream.Dispose() }
                if ($null -ne $entryStream) { $entryStream.Dispose() }
            }
        }
    }
    finally {
        if ($null -ne $archive) { $archive.Dispose() }
        if ($null -ne $archiveStream) { $archiveStream.Dispose() }
    }
}

try {
    if (-not [System.IO.Path]::IsPathRooted($Destination) -or
        $Destination -match '^[A-Za-z]:[^\\/]' -or
        ([System.IO.Path]::DirectorySeparatorChar -eq [char]'\' -and
         $Destination.StartsWith('\') -and -not $Destination.StartsWith('\\'))) {
        throw 'ABSOLUTE_DESTINATION_REQUIRED'
    }
    $fullDestination = [System.IO.Path]::GetFullPath($Destination)
    if (Test-Path -LiteralPath $fullDestination) { throw 'DESTINATION_ALREADY_EXISTS' }
    Assert-NoReparseAncestors $fullDestination
    [void](New-Item -Path $fullDestination -ItemType Directory)
    $createdDestination = $true
    Assert-NoReparseAncestors $fullDestination
    # Require TLS 1.2; never bypass certificate validation or use plaintext fallback.
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
    $stage = 'DOWNLOAD_PINNED_SUMS'
    Receive-FixedFile 'SHA256SUMS' 16384
    $sumsPath = Join-Path $fullDestination 'SHA256SUMS'
    $sumsHash = Get-Sha256 $sumsPath
    $fileHashes['SHA256SUMS'] = $sumsHash
    if ($sumsHash -cne $ExpectedSumsSha256) { throw 'SUMS_TRUST_ANCHOR_MISMATCH' }
    $verifiedFiles += 'SHA256SUMS'
    $stage = 'PARSE_PINNED_SUMS'
    $sumsText = $utf8.GetString([System.IO.File]::ReadAllBytes($sumsPath))
    $lines = $sumsText.Split([char]"`n")
    if ($lines[$lines.Length - 1] -eq '') { $lines = $lines[0..($lines.Length - 2)] }
    if ($lines.Count -ne $expectedFiles.Count) { throw 'SUMS_FILE_COUNT_REFUSED' }
    $sums = New-Object 'System.Collections.Generic.Dictionary[string,string]' (
        [System.StringComparer]::Ordinal)
    foreach ($line in $lines) {
        # GNU text/binary marker; only exact, flat allowlisted names are accepted.
        $match = [regex]::Match($line, '\A(?<hash>[0-9a-fA-F]{64}) [ *](?<name>README\.md|manifest\.json|package\.zip|Get-M6\.ps1|WINDOWS-LIMITATIONS\.md|TEST-REPORT\.md|INVESTIGATION\.md|OFFLINE-REPORT\.md|CONTINUATION\.md)\r?\z')
        if (-not $match.Success) { throw 'SUMS_LINE_REFUSED' }
        $name = $match.Groups['name'].Value
        if ($sums.ContainsKey($name)) { throw 'SUMS_DUPLICATE_NAME' }
        $sums.Add($name, $match.Groups['hash'].Value.ToLowerInvariant())
    }
    if (-not $sums.ContainsKey('package.zip')) { throw 'SUMS_PACKAGE_PIN_REFUSED' }
    foreach ($name in $expectedFiles) {
        $stage = 'DOWNLOAD_AND_VERIFY_' + $name
        $limit = [long](2 * 1024 * 1024)
        if ($name -ceq 'manifest.json') { $limit = 65536 }
        if ($name -ceq 'Get-M6.ps1') { $limit = 262144 }
        if ($name -ceq 'package.zip') { $limit = 32 * 1024 * 1024 }
        Receive-FixedFile $name $limit
        $hash = Get-Sha256 (Join-Path $fullDestination $name)
        $fileHashes[$name] = $hash
        if ($hash -cne $sums[$name]) { throw 'DOWNLOADED_FILE_HASH_MISMATCH' }
        $verifiedFiles += $name
    }
    $stage = 'VALIDATE_MANIFEST'
    Assert-DeliveryManifest
    $stage = 'VALIDATE_AND_EXTRACT_ZIP'
    Expand-ValidatedPackage
    $stage = 'COMPLETE'
    $status = 'VERIFIED_EXTRACTED_NOT_RUN'
}
catch {
    # Do not serialize exception messages, response bodies, headers, or environment.
    $errorCode = 'M6_DELIVERY_FAILED'
}
finally {
    if ($createdDestination) {
        $receipt = [ordered]@{
            format = 'nianqing-m62-delivery-receipt/1'
            status = $status
            stage = $stage
            errorCode = $errorCode
            deliveryCommit = $Commit
            sourceCommit = $sourceCommit
            parentDeliveryCommit = $parentDeliveryCommit
            previousDiagnosticDeliveryCommit = $previousDiagnosticDeliveryCommit
            legacySourceCommit = $legacySourceCommit
            candidateSourceCommit = $candidateSourceCommit
            diagnosticContractValidated = ($stage -ceq 'COMPLETE')
            requestLimit = 0
            expectedSumsSha256 = $ExpectedSumsSha256
            fileHashes = $fileHashes
            verifiedFiles = $verifiedFiles
            zipEntryCount = $archiveEntries
            zipUncompressedBytes = $archiveUncompressedBytes
            startedUtc = $startedUtc
            finishedUtc = [DateTime]::UtcNow.ToString('o')
            realModelCalls = 0
            executionStatus = 'PENDING_DSH_ZERO_NETWORK_NATIVE_DIAGNOSTIC'
        }
        $receiptStream = $null
        try {
            $receiptBytes = $utf8.GetBytes(($receipt | ConvertTo-Json -Depth 6) + "`n")
            $receiptStream = [System.IO.File]::Open(
                (Join-Path $fullDestination 'delivery-receipt.json'),
                [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write,
                [System.IO.FileShare]::None)
            $receiptStream.Write($receiptBytes, 0, $receiptBytes.Length)
            $receiptStream.Flush($true)
        }
        catch {
            $errorCode = 'M6_RECEIPT_WRITE_FAILED'
        }
        finally {
            if ($null -ne $receiptStream) { $receiptStream.Dispose() }
        }
    }
}

if ($null -ne $errorCode) {
    [Console]::Error.WriteLine($errorCode + ' at ' + $stage +
        '. Preserve all existing evidence; do not retry automatically.')
    exit 1
}
$bundle = Join-Path (Join-Path $fullDestination 'extracted') $packageRoot
Write-Output ('Source: ' + (Join-Path $bundle 'source'))
Write-Output ('README: ' + (Join-Path $fullDestination 'README.md'))
Write-Output ('Next: Read README.md and OFFLINE-REPORT.md. DSH runs only the documented zero-network native-route diagnosis and then stops; paid continuation remains disabled.')
