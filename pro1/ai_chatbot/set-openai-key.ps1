param(
  [Parameter(Mandatory = $false)]
  [string]$ApiKey
)

if (-not $ApiKey) {
  $ApiKey = Read-Host "Enter your Hugging Face token"
}

if (-not $ApiKey) {
  Write-Error "API key was empty."
  exit 1
}

if (-not $ApiKey.StartsWith("hf_")) {
  Write-Warning "Token usually starts with 'hf_'. Double-check it."
}

[Environment]::SetEnvironmentVariable("HF_API_KEY", $ApiKey, "User")

Write-Host "Saved HF_API_KEY at User scope."
Write-Host "Open a new terminal (or restart current shell) before running the app."
