param(
    [switch]$Force
)

$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot ".env"

if ((Test-Path -LiteralPath $envPath) -and -not $Force) {
    Write-Output "Existing .env preserved. Use -Force only to rotate local secrets."
    exit 0
}

function New-LyraSecret {
    $bytes = [byte[]]::new(48)
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($bytes)
    }
    finally {
        $generator.Dispose()
    }
    return [Convert]::ToBase64String($bytes).
        TrimEnd('=').
        Replace('+', '-').
        Replace('/', '_')
}

$bootstrapToken = New-LyraSecret
$keyHashSecret = New-LyraSecret

$configuration = @(
    "LYRA_ENVIRONMENT=development"
    "LYRA_HOST=127.0.0.1"
    "LYRA_PORT=8000"
    "LYRA_DATABASE_PATH=./data/lyra.db"
    "LYRA_BOOTSTRAP_ADMIN_TOKEN=$bootstrapToken"
    "LYRA_KEY_HASH_SECRET=$keyHashSecret"
    "LYRA_DEFAULT_PROVIDER=echo"
    "LYRA_OPENAI_COMPATIBLE_BASE_URL="
    "LYRA_OPENAI_COMPATIBLE_API_KEY="
    "LYRA_OPENAI_COMPATIBLE_MODEL="
    "LYRA_RATE_LIMIT_PER_MINUTE=60"
    "LYRA_MAX_KNOWLEDGE_RESULTS=5"
    'LYRA_ALLOWED_ORIGINS=["http://localhost:3000","http://127.0.0.1:3000"]'
)

Set-Content -LiteralPath $envPath -Value $configuration -Encoding utf8
Write-Output "Created $envPath with unique local secrets."
