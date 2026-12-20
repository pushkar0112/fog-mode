[CmdletBinding()]
param(
    [ValidateSet("Check","Enable","Disable")]
    [string]$Mode = "Check",
    [ValidatePattern('^[A-Za-z0-9_][A-Za-z0-9_.-]*$')]
    [string]$AwsProfile = "fog-mode"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$base = @("compose","-f","infrastructure/local/docker-compose.yml","--profile","app")
$live = @("compose","-f","infrastructure/local/docker-compose.yml","-f","infrastructure/local/bedrock.yml","--profile","app")
function Restore-FogLocal {
    docker @base up -d --no-deps --force-recreate --wait api
    if ($LASTEXITCODE -ne 0) { throw "Start the normal stack with .\Start-FogMode.cmd" }
    Write-Host "Local companion restored."
}
if ($Mode -eq "Disable") { Restore-FogLocal; return }
if (-not (Get-Command aws -ErrorAction SilentlyContinue)) {
    Write-Host "AWS CLI missing. Local mode still works. See WINDOWS.md."
    return
}
$version = aws --version
if ($version -notmatch "aws-cli/2\.") { throw "Use AWS CLI v2." }
$profiles = @(aws configure list-profiles)
if ($profiles -notcontains $AwsProfile) {
    Write-Host "AWS CLI found. Profile '$AwsProfile' is missing. See WINDOWS.md."
    return
}
aws sts get-caller-identity --profile $AwsProfile --no-cli-pager --output json | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Sign in to the dedicated AWS profile first." }
Write-Host "AWS identity check passed. Model access has not been tested."
if ($Mode -ne "Enable") { return }
if ((Read-Host "Send demo chat and journey details to Bedrock on requests? Charges may apply. Type ENABLE") -cne "ENABLE") { return }
$session = $null
try {
    $session = aws configure export-credentials --profile $AwsProfile --format process
    if ($LASTEXITCODE -ne 0 -or -not (($session -join "") | ConvertFrom-Json).SessionToken) {
        throw "A temporary session is required. Do not use long-lived keys."
    }
    docker @live up -d --no-deps --force-recreate --wait api
    if ($LASTEXITCODE -ne 0) { Restore-FogLocal; throw "Bedrock overlay failed." }
    try {
        $session | docker @live exec -T api python -m app.bedrock_session
        if ($LASTEXITCODE -ne 0) { throw "Session rejected." }
    } catch {
        Restore-FogLocal
        throw
    }
    Write-Host "Bedrock configured. Reload the journey and check the next reply's provider label."
} finally {
    Remove-Variable session -ErrorAction SilentlyContinue
}
