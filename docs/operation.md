# Configuration and operation

## Variables and managed configuration

`fail2ban.env` is local and ignored by Git. It is not Compose's interpolation
`.env` file. Never commit relay credentials or state. Examples use placeholders.

| Variable | Default | Meaning |
| --- | --- | --- |
| `F2B_WAIT_BEFORE_START` | `0` | Integer delay, 0..3600 seconds |
| `F2B_REQUIRED_JAILS` | empty | Space-separated jails checked in addition to at least one enabled jail; example sets `sshd` |
| `F2B_MAIL_ENABLED` | `off` | Managed `action_` versus `action_mwl`; jail-specific actions take precedence |
| `F2B_DESTEMAIL` | empty | Recipient for msmtp root/default aliases; required for configured mail |
| `MSMTP_HOST` | empty | Relay host; empty means no SMTP config unless mail is enabled |
| `MSMTP_PORT` | `587` | Relay port, 1..65535 |
| `MSMTP_AUTH` | `on` | Relay authentication, `on`/`off` |
| `MSMTP_FROM` / `MSMTP_USER` | empty | Sender; authentication username |
| `MSMTP_MAILDOMAIN` | `localhost` | HELO/EHLO mail domain; example uses `example.com` |
| `MSMTP_PASSWORD_FILE` | empty | Preferred password source; one trailing newline accepted |
| `MSMTP_PASSWORD` | empty | Alternative password source; conflicts with the file option |
| `MSMTP_TLS` / `MSMTP_STARTTLS` | `on` | TLS/STARTTLS switches |
| `TZ` | image/system default | Example uses `Europe/Berlin` |

SMTP authentication requires a user and nonempty password. `MSMTP_AUTH=off` is
for an explicitly trusted relay. Input control characters and invalid switches
are rejected. `/etc/msmtprc` and aliases are written with mode 0600 before any
secret bytes are stored. msmtp logs delivery metadata to stdout; do not enable
protocol debugging on production credentials.

The managed `jail.local` sets journald, one-hour bans, ten-minute findtime, five
retries and incremental bans. The SSH example overrides retries to three.
Use `data/fail2ban/jail.d/*.local` for operator settings, including `ignoreip`,
custom actions and nonstandard ports. Use `data/fail2ban/fail2ban.d/*.local` for
logging changes. Never edit generated config inside a running container.

## Update and rollback

Record the existing digest, copy configuration and back up the stopped database
before updating. Keep an existing explicit `-p` project name in every command.

```bash
docker compose -f compose.yml images
docker compose -f compose.yml pull
docker compose -f compose.yml up -d
docker compose -f compose.yml ps
docker compose -f compose.yml exec fail2ban fail2ban-client status sshd
```

Include `-f compose.smtp.yml` (or your file-log override) consistently when used.
Weekly refreshes update published tags; they never restart your running service.
For reproducible deployments pin `image` to a recorded manifest digest. Roll back
by restoring that digest and compatible configuration; restore the stopped DB
backup if its format or state also needs rollback. Do not remove the volume.

## Backup and restore

Back up `fail2ban.env`, any secret files, Compose overrides and the whole operator
configuration directory using your normal encrypted backup system. Protect those
backups as credentials. The example below captures only the SQLite state.

Stop the service to get a consistent database. Resolve the real volume name
instead of guessing the project prefix. The helper uses the already installed
service image, so no additional backup image is needed:

```bash
mkdir -p backups
chmod 700 backups
container=$(docker compose -f compose.yml ps -q fail2ban)
volume=$(docker inspect "$container" --format '{{range .Mounts}}{{if eq .Destination "/var/lib/fail2ban"}}{{.Name}}{{end}}{{end}}')
image=$(docker inspect "$container" --format '{{.Image}}')
test -n "$volume" && test -n "$image"
docker compose -f compose.yml stop fail2ban
docker run --rm --network none --entrypoint tar -v "$volume:/state:ro" "$image" -C /state -czf - . > backups/fail2ban-state.tgz
chmod 600 backups/fail2ban-state.tgz
docker compose -f compose.yml start fail2ban
```

For restore, stop the service, take a fresh backup of its current state, and
restore into its verified state volume. Do not restore into a running database.
The following overlays the saved state; inspect the archive and restore matching
configuration first. Remove conflicting database/WAL files only as part of your
reviewed restore procedure.

```bash
docker compose -f compose.yml stop fail2ban
docker run --rm -i --network none --entrypoint tar -v "$volume:/state" "$image" -C /state -xzf - < backups/fail2ban-state.tgz
docker compose -f compose.yml start fail2ban
docker compose -f compose.yml exec fail2ban fail2ban-client status
```

Keep the `volume`/`image` values from the verified deployment in the same shell,
or resolve them again before restoring. Recheck jails and restored bans.

## Troubleshooting

```bash
docker compose -f compose.yml logs --tail=200 fail2ban
docker compose -f compose.yml exec fail2ban fail2ban-client -t
docker compose -f compose.yml exec fail2ban fail2ban-client status sshd
docker compose -f compose.yml exec fail2ban journalctl --no-pager -n 20 -u ssh.service
docker compose -f compose.yml exec fail2ban iptables -L -n
```

Journal access is provided by `python3-systemd`; a `journalctl` CLI is not required
by Fail2ban and may be absent from the slim image. If absent, run the journal
command on the **host**, inspect the mounted journal paths/machine ID, and match
your distribution's SSH unit (`ssh.service` or `sshd.service`). Avoid sharing
journal output without redaction. Successful client ping alone does not prove a
jail matches the intended journal or that host traffic reaches the chosen chain.

For mail, use the README's server-info and test-message checks. For an unhealthy
container inspect enabled jails, `F2B_REQUIRED_JAILS` and startup delay. When using
file logs, check backend, paths, read access and log rotation. Check IPv6 firewall
rules separately on hosts that accept IPv6 SSH traffic.
