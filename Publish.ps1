param([Parameter(Mandatory)][string]$Repository)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
gh auth status --hostname github.com
if ($LASTEXITCODE) { throw 'Sign in using gh auth login --hostname github.com --web --git-protocol https.' }
git rev-parse --verify HEAD
if ($LASTEXITCODE) { throw 'Create your first commit before publishing.' }
$remote = git remote get-url origin 2>$null
if ($LASTEXITCODE -eq 0) {
    throw "An origin already exists ($remote). Use git push -u origin HEAD to push to it."
}
gh repo create $Repository --private --source . --remote origin --push
if ($LASTEXITCODE) { throw 'Repository creation or first push failed. Check gh repo view and git remote -v before retrying.' }
