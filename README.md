# Fail2ban Dockerized

Protect a Linux host's SSH service with Fail2ban running in Docker. The container
reads the host's systemd journal and manages host firewall bans through
iptables/nftables. Optional SMTP notifications use msmtp and file-based secrets.

## Features

- Debian 13 slim with Fail2ban and the systemd journal backend.
- Host SSH protection, custom jails and an alternative file-log backend.
- Persistent ban database and incremental ban times.
- Ban-only operation without an SMTP dependency; optional ban emails with log excerpts.
- Readiness checks for the daemon and enabled jails, independently of SMTP.
- Linux `amd64` and `arm64` images, including 64-bit ARM servers and Raspberry Pis.

## Requirements and compatibility

Use a Linux host with Docker Engine, Docker Compose v2+, systemd journald and
iptables/nftables support. The operator needs Docker access. Host journal paths
and `/etc/machine-id` must be available to the container.

Host networking and `NET_ADMIN`/`NET_RAW` let Fail2ban manage the host firewall.
The container runs as root for firewall, journal and runtime configuration access;
never add `privileged: true`. It keeps a writable root filesystem to render
`/etc/fail2ban/jail.local`, `/etc/msmtprc` and runtime files. Further hardening
requires testing those writable paths and your jail actions. See
[architecture and security decisions](docs/development.md#platforms-and-runtime-permissions).

Docker Desktop can build/test the Linux images in its VM; it does not protect a
macOS or Windows host's SSH service. 32-bit ARM is not supported. SMTP is optional.

## Quick start

These instructions use an image published from this revision or a later release.
Until such a release is published, use the local-build instructions below.
For existing installations, first read the [migration guide](docs/migration.md).

Clone the repository and prepare **new installation** configuration. The directories
supply read-only overrides; the named volume stores the persistent ban database.
The env filename remains `fail2ban.env` for compatibility.

```bash
git clone https://github.com/alaub81/fail2ban-dockerized.git
cd fail2ban-dockerized
mkdir -p data/fail2ban/fail2ban.d data/fail2ban/jail.d
cp fail2ban.env.example fail2ban.env
chmod 600 fail2ban.env
cp data/fail2ban/jail.d/10-sshd.local.example data/fail2ban/jail.d/10-sshd.local
```

Edit `10-sshd.local` before starting: set `port` to the host SSH port (for example
`2222`) and add trusted management addresses with `ignoreip` if needed. The
example enables aggressive SSH matching with three retries. Review the optional
`00-defaults.local.example` before copying it to `00-defaults.local`; it is not
automatically enabled. IPv6 follows the upstream `auto` default.

The env example enables no mail and requires the `sshd` jail for readiness.
Start and verify the service:

```bash
docker compose -f compose.yml pull
docker compose -f compose.yml up -d
docker compose -f compose.yml ps
docker compose -f compose.yml logs --tail=100 fail2ban
docker compose -f compose.yml exec fail2ban fail2ban-client ping
docker compose -f compose.yml exec fail2ban fail2ban-client status sshd
```

Expect `Server replied: pong`, a running `sshd` jail and `healthy` in Compose
status after startup. Zero enabled jails is unhealthy. Verify your distribution's
journal matches the SSH filter; [troubleshooting](docs/operation.md#troubleshooting)
explains how to inspect journal access and firewall actions.

## Build and run locally

From the checkout, prepare the same env and jail files as in Quick start. The
standalone development Compose file has the same runtime configuration and uses
`resources/fail2ban/` as its build context:

```bash
docker compose -f compose.dev.yml build --pull
docker compose -f compose.dev.yml up -d
docker compose -f compose.dev.yml ps
docker compose -f compose.dev.yml exec fail2ban fail2ban-client ping
docker compose -f compose.dev.yml exec fail2ban fail2ban-client status sshd
```

Expect the same health and jail results. To build without Compose:

```bash
docker build --pull -t fail2ban-journald:latest resources/fail2ban
```

Use the development Compose file to run that tag with the required mounts and
capabilities. Keep the same Compose project name when switching build/run paths
so the existing `data_fail2ban` volume is reused.

## Key features and advanced use

### Optional SMTP notifications

Mail is disabled by default. To enable it, edit `fail2ban.env`:

```dotenv
F2B_MAIL_ENABLED=on
F2B_DESTEMAIL=alerts@example.com
MSMTP_HOST=smtp.example.com
MSMTP_PORT=587
MSMTP_MAILDOMAIN=example.com
MSMTP_FROM=fail2ban@example.com
MSMTP_USER=fail2ban@example.com
MSMTP_AUTH=on
MSMTP_TLS=on
MSMTP_STARTTLS=on
MSMTP_PASSWORD_FILE=/run/secrets/msmtp_password
```

These domains are placeholders. Obtain **one relay password** from your SMTP
provider and store it in `secrets/msmtp_password`, owned by your deployment user
and readable by container root. Avoid putting it in shell history:

```bash
mkdir -p secrets
chmod 700 secrets
(umask 077; cat > secrets/msmtp_password)
# Enter the relay password, then a newline and Ctrl-D.
chmod 600 secrets/msmtp_password
docker compose -f compose.yml -f compose.smtp.yml up -d --force-recreate
docker compose -f compose.yml -f compose.smtp.yml exec fail2ban msmtp --serverinfo
docker compose -f compose.yml -f compose.smtp.yml exec fail2ban sh -c 'printf "Subject: Fail2ban test\n\nRelay test\n" | sendmail root'
```

Check delivery at the configured recipient; relay information alone does not
prove mail delivery. Port 587 uses STARTTLS. For implicit TLS on port 465 set
`MSMTP_STARTTLS=off` and keep `MSMTP_TLS=on`. A plain env password is a supported
fallback, but configuring both password sources is rejected. Missing, empty or
multiline secret files fail startup without logging their contents. A single
terminal newline is accepted. Mail failure does not mark a working firewall
unhealthy. The managed default action becomes `action_mwl`; jail-specific
`action` overrides still take precedence.

To disable mail, set `F2B_MAIL_ENABLED=off`, clear `MSMTP_HOST` and recreate the
service without the SMTP override. Remove custom mail actions if you added them.
For local builds combine `compose.dev.yml` with `compose.smtp.yml` instead.

### File-log backend and custom jails

Put custom filters on a read-only mount to `/etc/fail2ban/filter.d/<name>.conf`.
Put jail settings in `data/fail2ban/jail.d/*.local`. For example, to protect SSH
from an existing log file, use this jail override:

```ini
[sshd]
enabled = true
backend = polling
logpath = /var/log/host-auth.log
port = ssh
```

Create a `compose.logs.yml` override using your host's actual log path:

```yaml
services:
  fail2ban:
    volumes:
      - /var/log/auth.log:/var/log/host-auth.log:ro
```

The host file must exist. On distributions using `/var/log/secure`, adapt the
source path. Start with `docker compose -f compose.yml -f compose.logs.yml up -d`
and verify `fail2ban-client status sshd` and the logs. Account for log rotation;
a read-only directory mount may suit rotated files better than a single-file
mount. Docker-forwarded traffic may require a separate `DOCKER-USER` jail action;
the default SSH jail targets the host `INPUT` chain.

### Manual ban and unban

The documentation-only address below is safe for a controlled rule check:

```bash
docker compose -f compose.yml exec fail2ban fail2ban-client set sshd banip 203.0.113.77
docker compose -f compose.yml exec fail2ban iptables -L f2b-sshd -n --line-numbers
docker compose -f compose.yml exec fail2ban fail2ban-client set sshd unbanip 203.0.113.77
```

Expect the address in the chain after banning and absent after unbanning. Never
test with your current management address.

## Configuration and operation

- `fail2ban.env`: startup delay, required jails, optional SMTP and timezone.
- `data/fail2ban/fail2ban.d/*.local`: global log level/target overrides.
- `data/fail2ban/jail.d/*.local`: operator-owned jails and higher-priority defaults.
- `data_fail2ban`: persistent database at `/var/lib/fail2ban`.
- Host journal/machine ID mounts: read-only; container logs use the host journald
  logging driver with tag `fail2ban-DC`.

Stop with `docker compose -f compose.yml down`; leave off `-v` to retain state.
For updates, back up configuration and the stopped database volume, then pull
and recreate. Existing env/jail files must be kept rather than recopied from
examples. Published image version tags omit `v`, for example `:1.0.3`.

See the [configuration reference, update and backup/restore guide](docs/operation.md),
[migration notes](docs/migration.md) and [release process](docs/development.md#releases).

## Development and checks

Use Python 3.10+ and Docker Compose. The first run downloads pinned tools into
ignored repository-local environments; subsequent offline tests use synthetic
data and never contact SMTP or change the host firewall.

```bash
./tests/linter-check.sh
./tests/test-check.sh
./tests/dependency-check.sh
./tools/secret-check.sh --full
# Linux container checks use their own network namespace, never host networking:
python3 tests/container_check.py fail2ban-journald:latest --platform linux/arm64
```

Choose the platform matching the locally built image. CI checks both promised
architectures. See [development, scan policy and release validation](docs/development.md).

## Help and security

Include the image version/digest, architecture, Docker/Compose versions, jail
configuration and anonymized logs when opening an issue. Omit credentials,
private journal contents and real IP addresses. See [troubleshooting](docs/operation.md#troubleshooting)
and [SECURITY.md](SECURITY.md) for private vulnerability reporting.

## Support this project

If this project helps you, you can [buy me a coffee](https://www.buymeacoffee.com/alaub81).

## License and credits

[MIT License](LICENSE). Built on Debian, Fail2ban, systemd, netfilter and msmtp;
this independent container packaging is not an official release of those projects.
See Git history and GitHub Releases for changes.
