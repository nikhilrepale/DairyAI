$ErrorActionPreference='Stop'
if (-not (Get-Command k6 -ErrorAction SilentlyContinue)) { throw 'Install k6 first: winget install k6 --source winget' }
$envArgs=@('-e','BASE_URL=https://staging.invalid','-e','PRODUCTION_URL=https://production.invalid','-e','STAGING_CONFIRM=I_UNDERSTAND')
Get-ChildItem (Join-Path $PSScriptRoot '..\scenarios') -Filter '*.js' | ForEach-Object {
  Write-Host "Initializing $($_.Name)"
  & k6 inspect --execution-requirements @envArgs $_.FullName
  if ($LASTEXITCODE -ne 0) { throw "k6 initialization failed for $($_.Name)" }
}
Write-Host 'All k6 scenario modules initialized without sending requests.'
