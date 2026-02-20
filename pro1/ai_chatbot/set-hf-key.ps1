param(
  [Parameter(Mandatory = $false)]
  [string]$ApiKey
)

& "$PSScriptRoot\set-openai-key.ps1" -ApiKey $ApiKey
