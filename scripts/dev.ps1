[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet("help", "fast", "tiers", "typecheck", "lint", "format", "status", "index", "baseline", "soak-report", "preflight", "test")]
    [string]$Command = "help",
    [Parameter(Position = 1, ValueFromRemainingArguments = $true)]
    [string[]]$Rest
)

# Local developer shortcuts. Always uses `uv run --no-sync` (never rebuilds the
# environment, never runs a full suite by default). Run from any directory.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Invoke-Python {
    param([string]$Label, [string[]]$Arguments)
    Write-Host "== $Label =="
    & uv run --no-sync python @Arguments
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

function Show-Help {
    @"
scripts/dev.ps1 - OmniOperator local commands (uv run --no-sync python ...)

  fast          scripts/ci_fast.py（25 步/171 项，约 95 秒）
  tiers         scripts/test_tiers.py --check
  typecheck     pyright --project pyrightconfig.strict.json
  lint          ruff check agent/src/omni
  format        ruff format agent/src/omni agent/tests agent/scripts agent/hatch_build.py
  status        task_status.py（再生 STATUS.md）
  index         project_index.py（再生 docs/v/index）
  baseline      type_coverage/code_health/architecture_audit/doc_metrics/status/index 再生
  test <args>   pytest -q -n 0 <args>（专项；如 test agent/tests/v2/core/test_v2_execution.py）
  soak-report <output-dir>    v2_soak.py report --output <dir>
  preflight <args>            candidate_preflight.py <args>（发布候选哈希/门核对）

Never use this script to start a full pytest run while another full run is
active; full runs follow TESTING.md (max 4 workers, integration/release only).
"@ | Write-Host
}

switch ($Command) {
    "help" { Show-Help }
    "fast" { Invoke-Python "fast lane" @("scripts/ci_fast.py") }
    "tiers" { Invoke-Python "test tiers" @("scripts/test_tiers.py", "--check") }
    "typecheck" { Invoke-Python "strict pyright" @("-m", "pyright", "--project", "pyrightconfig.strict.json") }
    "lint" { Invoke-Python "ruff" @("-m", "ruff", "check", "agent/src/omni") }
    "format" { Invoke-Python "ruff format" @("-m", "ruff", "format", "agent/src/omni", "agent/tests", "agent/scripts", "agent/hatch_build.py") }
    "status" { Invoke-Python "task status" @("scripts/task_status.py") }
    "index" { Invoke-Python "project index" @("scripts/project_index.py") }
    "baseline" {
        Invoke-Python "type coverage" @("scripts/type_coverage.py", "--write")
        Invoke-Python "code health" @("scripts/code_health.py")
        Invoke-Python "architecture" @("scripts/architecture_audit.py", "--write")
        Invoke-Python "doc metrics" @("scripts/doc_metrics.py")
        Invoke-Python "task status" @("scripts/task_status.py")
        Invoke-Python "project index" @("scripts/project_index.py")
    }
    "soak-report" {
        if (-not $Rest -or $Rest.Count -lt 1) {
            Write-Error "usage: scripts/dev.ps1 soak-report <output-dir>"
            exit 2
        }
        Invoke-Python "24h soak report" @("scripts/v2_soak.py", "report", "--output", $Rest[0])
    }
    "preflight" {
        $arguments = @("scripts/candidate_preflight.py") + $Rest
        Invoke-Python "candidate preflight" $arguments
    }
    "test" {
        if (-not $Rest -or $Rest.Count -lt 1) {
            Write-Error "usage: scripts/dev.ps1 test <pytest args>; e.g. test agent/tests/v2/core/test_v2_execution.py"
            exit 2
        }
        $arguments = @("-m", "pytest", "-q", "-n", "0") + $Rest
        Invoke-Python "scoped tests" $arguments
    }
}
