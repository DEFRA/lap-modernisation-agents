# preToolUse hook for the ado-bug-fix-orchestrator agent (declared in the agent's frontmatter).
# Reads the tool-call event JSON on stdin and writes exactly one decision JSON object on stdout.
# A failing preToolUse hook denies every tool call, so this script never throws and always exits 0.
# The policy itself lives in the AdoBugFix tool (HookPolicy.cs, unit-tested); the rules below are only
# a fallback for the moment before the tool is built.
$ErrorActionPreference = 'Continue'

try {
    $payload = [Console]::In.ReadToEnd()
}
catch {
    $payload = ''
}

$dll = Join-Path $PSScriptRoot '..\tool\AdoBugFix\bin\Release\net10.0\AdoBugFix.dll'
if ((Test-Path -LiteralPath $dll) -and (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    $OutputEncoding = New-Object System.Text.UTF8Encoding $false
    $decision = $payload | & dotnet $dll hook pre-tool-use 2>$null
    if ($LASTEXITCODE -eq 0 -and $decision) {
        [Console]::Out.Write(($decision -join ''))
        exit 0
    }
}

if ($payload -match 'appsettings\.Local\.json|ADO_BUGFIX_PAT|ado-bug-fix-hook-selftest') {
    [Console]::Out.Write('{"permissionDecision":"deny","permissionDecisionReason":"ado-bug-fix (fallback rules): credential access or hook self-test. Build the AdoBugFix tool for the full policy."}')
}
elseif ($payload -match 'git\s+push|gh\s+(pr|api)\b|--confirmed-by|reset\s+--hard|--force') {
    [Console]::Out.Write('{"permissionDecision":"ask","permissionDecisionReason":"ado-bug-fix (fallback rules): the AdoBugFix tool is not built, so this change outside this machine or history rewrite cannot be checked. Approve only if you expected it."}')
}
else {
    [Console]::Out.Write('{}')
}

exit 0
