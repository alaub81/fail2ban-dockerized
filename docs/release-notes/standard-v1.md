### Breaking configuration changes

- Mail is now opt-in: set `F2B_MAIL_ENABLED=on` to retain the managed mail action.
  Existing explicit jail mail actions still require real SMTP configuration.
- `MSMTP_PASSWORD_FILE` is implemented. Set exactly one password source; missing,
  empty and multiline secrets now fail startup.
- Rename deployment commands from `docker-compose.yml` / `docker-compose.dev.yml`
  to `compose.yml` / `compose.dev.yml`. Preserve the Compose project name and
  existing `data_fail2ban` volume; do not overwrite local env or jail files.
- Readiness now requires enabled jails and optionally `F2B_REQUIRED_JAILS`.
  SMTP availability is checked separately from firewall health.
- HIGH vulnerabilities are advisory; only fixable CRITICAL findings block.
  Package refreshes reexecute apt installation and both image platforms are checked.

Back up configuration, secrets and the stopped ban database before updating.
Review this release's migration and operation guides linked below.
