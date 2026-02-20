$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location (Join-Path $root "..\..")

if (-not $env:HF_API_KEY) {
  $savedUserKey = [Environment]::GetEnvironmentVariable("HF_API_KEY", "User")
  if ($savedUserKey) {
    $env:HF_API_KEY = $savedUserKey
  }
}

if (-not $env:HF_API_KEY) {
  $inputKey = Read-Host "HF_API_KEY is missing. Paste Hugging Face token now (saved for next runs)"
  if (-not $inputKey) {
    Write-Error "API key is required."
    exit 1
  }
  [Environment]::SetEnvironmentVariable("HF_API_KEY", $inputKey, "User")
  $env:HF_API_KEY = $inputKey
}

if (-not (Test-Path "pro1\\ai_chatbot\\.env")) {
  Copy-Item "pro1\\ai_chatbot\\.env.example" "pro1\\ai_chatbot\\.env"
}

& .\env1\Scripts\uvicorn.exe pro1.ai_chatbot.main:app --reload
