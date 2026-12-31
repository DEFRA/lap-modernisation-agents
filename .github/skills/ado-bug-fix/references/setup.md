# One-time setup

Do these steps yourself, in your own terminal. Never paste the PAT into Copilot Chat.

## 1. Build the tool

```powershell
cd <lap-modernisation-agents>\.github\skills\ado-bug-fix\tool
dotnet build AdoBugFix.slnx -c Release
dotnet test AdoBugFix.slnx -c Release
```

## 2. Azure DevOps PAT

1. In Azure DevOps (`https://dev.azure.com/defragovuk`), open **User settings → Personal access
   tokens → New Token**.
2. Organisation `defragovuk`; scope **Work Items: Read & write** only; the shortest expiry your team
   accepts.
3. Copy `tool\AdoBugFix\appsettings.Local.example.json` to `tool\AdoBugFix\appsettings.Local.json`
   (git-ignored) and replace `__ADO_PAT__` with the token. Set `Target:RepositoryPath` to your
   `apha-cdc-apps` clone.

   Alternative: set the `ADO_BUGFIX_PAT` user environment variable instead of the file.
4. Check: `dotnet tool\AdoBugFix\bin\Release\net10.0\AdoBugFix.dll check` shows
   `PAT : present (appsettings.Local.json)` and `ADO access : PAT accepted`.

If a PAT is ever exposed (pasted into chat, committed, shared), revoke it in Azure DevOps straight
away and follow the [Defra credential exposure process](https://defra.github.io/software-development-standards/processes/credential_exposure/).

## 3. GitHub CLI (optional, for the draft PR)

Without it, the agent saves a pre-filled link to `.ado-bug-fix\<branch>\pr-create-url.txt`; you
choose **Create draft pull request** in the browser and the agent records the PR with `find-pr`.
With it, the agent opens the draft PR itself:

```powershell
winget install --id GitHub.cli
# open a new terminal so gh is on PATH
gh auth login     # GitHub.com, HTTPS, log in with a web browser
gh auth status
```

Your GitHub account needs write access to `DEFRA/apha-cdc-apps` (to push the branch and open the PR).

## 4. Git identity in the target repository

Commits use your identity. `git -C <apha-cdc-apps> config user.name` and `user.email` must be your
own; the tool refuses AI or bot identities.

## 5. Copilot trust and hooks

- Trust every folder in the workspace (agent-scoped hooks run only when all folders are trusted).
- Hooks must not be disabled (`chat.useHooks` not set to `false` in User settings).
- Open the workspace with `lap-modernisation-agents` as the first folder: the hook command path is
  relative to the repository root.
- The agent's Step 0 runs `Write-Output ado-bug-fix-hook-selftest`. A denial with the reason
  "ado-bug-fix hook is active (self-test)" proves the hook runs. To test by hand:

  ```powershell
  '{"toolName":"run_in_terminal","toolArgs":{"command":"git push origin x"}}' |
    powershell -NoProfile -ExecutionPolicy Bypass -File .github\skills\ado-bug-fix\hooks\pre-tool-use.ps1
  ```

  Expected output: a JSON object with `"permissionDecision":"ask"`.

  A single call of the built tool by its full path (for example
  `dotnet "<…>\AdoBugFix.dll" check`) gets `"permissionDecision":"allow"`: the agents run their steps
  without approval prompts and stop only for their escalation rules. Other terminal commands they run
  (`git status`, `git diff`, `git add`, `dotnet build`) follow your VS Code terminal auto-approve
  settings (`chat.tools.terminal.autoApprove`).

## 6. Run it

In Copilot Chat, select the **ado-bug-fix-orchestrator** agent and send, for example:

```text
bugIds=797083,796952 featureBranch=bugfix/set101
```
