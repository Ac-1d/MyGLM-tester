param(
    [string]$Task = "",
    [string]$BaseUrl = $env:PHONE_AGENT_BASE_URL,
    [string]$Model = $env:PHONE_AGENT_MODEL,
    [string]$ApiKey = $env:PHONE_AGENT_API_KEY,
    [int]$MaxSteps = $(if ($env:PHONE_AGENT_MAX_STEPS) { [int]$env:PHONE_AGENT_MAX_STEPS } else { 100 }),
    [string]$DeviceId = $(if ($env:PHONE_AGENT_DEVICE_ID) { $env:PHONE_AGENT_DEVICE_ID } else { "192.168.31.204:41467" }),
    [ValidateSet("cn", "en")]
    [string]$Lang = $(if ($env:PHONE_AGENT_LANG) { $env:PHONE_AGENT_LANG } else { "cn" }),
    [switch]$ListDevices,
    [switch]$ListApps
)

if ([string]::IsNullOrWhiteSpace($BaseUrl)) {
    $BaseUrl = "https://open.bigmodel.cn/api/paas/v4"
}

if ([string]::IsNullOrWhiteSpace($Model)) {
    $Model = "autoglm-phone"
}

if ([string]::IsNullOrWhiteSpace($ApiKey)) {
    $ApiKey = "EMPTY"
}

$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Virtual environment not found: $Python"
}

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$ArgsList = @(
    "main.py",
    "--device-type", "hdc",
    "--device-id", $DeviceId
)

if ($ListDevices) {
    $ArgsList += "--list-devices"
} elseif ($ListApps) {
    $ArgsList += "--list-apps"
} else {
    $ArgsList += @(
        "--base-url", $BaseUrl,
        "--model", $Model,
        "--apikey", $ApiKey,
        "--max-steps", $MaxSteps.ToString(),
        "--lang", $Lang
    )
}

if (-not [string]::IsNullOrWhiteSpace($Task)) {
    $ArgsList += $Task
}

& $Python @ArgsList
