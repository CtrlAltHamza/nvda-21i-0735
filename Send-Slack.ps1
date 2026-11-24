param([Parameter(Mandatory)][string]$Message)
$ErrorActionPreference = 'Stop'
$uri = $env:SLACK_WEBHOOK_URL -as [uri]
if (!$uri -or $uri.Scheme -ne 'https' -or $uri.Host -notin @('hooks.slack.com','hooks.slack-gov.com')) {
    throw 'Set SLACK_WEBHOOK_URL to the incoming webhook for your Slack channel.'
}
try {
    Invoke-RestMethod -Uri $uri -Method Post -ContentType 'application/json' -Body (@{text=$Message} | ConvertTo-Json) -ErrorAction Stop
} catch {
    throw 'Slack delivery failed. Check the local webhook configuration and channel access.'
}
