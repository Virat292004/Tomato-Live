# Use a separate Compose project and volumes for browser tests.
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
$previous = $env:TEST_BASE_URL
$project = @('compose','-p','tomato-check','-f','docker-compose.yml','-f','compose.test.yml','--profile','frontend')
try {
    docker @project build api frontend
    if ($LASTEXITCODE) { throw 'Build failed' }
    docker @project up -d --wait --wait-timeout 180
    if ($LASTEXITCODE) { throw 'Test stack failed to start' }
    $env:TEST_BASE_URL = 'http://127.0.0.1:15173'
    npm --prefix frontend test
    if ($LASTEXITCODE) { throw 'Browser tests failed' }
} finally {
    $env:TEST_BASE_URL = $previous
    docker @project stop
    Pop-Location
}
