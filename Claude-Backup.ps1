$ErrorActionPreference = 'Stop'
$claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
if (-not (Test-Path $claude)) {
    throw 'Claude Code is missing. See https://code.claude.com/docs/en/setup'
}

$enteredKey = $false
if (-not $env:ANTHROPIC_API_KEY) {
    $secret = Read-Host 'Paste your Anthropic API key (input hidden)' -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    try {
        $env:ANTHROPIC_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
    $enteredKey = $true
}

try {
    & $claude @args
} finally {
    if ($enteredKey) {
        Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
    }
}
