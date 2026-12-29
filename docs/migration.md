# Migration to Repository Standard v1

These changes need a new release built from the migrated source. Rebuilding an
old tag keeps its old runtime code. Never move an existing Git tag to retrofit it.

## Existing installations

1. Record your current image digest and Compose project name. Back up the env,
   jail/global overrides and stopped state volume as described in
   [operation](operation.md#backup-and-restore).
2. Replace `docker-compose.yml` with `compose.yml` and
   `docker-compose.dev.yml` with `compose.dev.yml`. Update scripts, editor tasks
   and deployment commands together. The old filenames are removed so there is
   one canonical definition. Keep the same working directory/project name (or
   explicit `-p` value) and `data_fail2ban` volume. Do not use `down -v`.
3. Keep `fail2ban.env`, existing `*.local` files and all variable prefixes.
   Compare the new example rather than copying over existing configuration.
   Existing `jail.d/*.local` actions and SSH ports remain authoritative.
4. **Mail default changed:** add `F2B_MAIL_ENABLED=on` to retain the managed mail
   action, or deliberately use ban-only mode (`off`). Configure a real recipient
   and relay. Existing explicit custom mail actions still send mail and require
   SMTP settings. File secrets now work; remove `MSMTP_PASSWORD` when setting
   `MSMTP_PASSWORD_FILE`. A secret file must contain one nonempty password line.
5. The entrypoint manages `/etc/fail2ban/jail.local` and msmtp configuration.
   Put operator overrides under the existing `fail2ban.d` / `jail.d` mounts;
   do not bind-mount those generated files. Missing SMTP settings no
   longer silently fall back to placeholder credentials when mail is configured.
6. Health requires at least one enabled jail. Set `F2B_REQUIRED_JAILS` to an
   optional space-separated list of your required jail names (the env example
   uses `sshd`). SMTP outages no longer fail firewall health. Allow startup
   delay plus readiness time when adjusting the health start period.
7. `00-defaults.local.example` is optional and is never activated by the quick
   start. Preserve your chosen IPv6 policy; new installations follow upstream
   `auto` instead of adopting the old example's explicit `allowipv6 = no`.
8. Recreate with the chosen Compose file and optional mail override. Verify
   daemon ping, jail health, logs and a controlled ban/unban. The restart policy
   is now `unless-stopped`; `no-new-privileges` is enabled.

The image name, registry, persistent mount point and Docker volume key remain
unchanged. Deployment owners must preserve the Compose project name to keep the
same effective named volume.

## CI and release changes

HIGH findings remain fully visible and are advisory. Only fixable CRITICAL
findings block the vulnerability gate. This policy change does not itself fix
packages; refreshes invalidate apt installation and scan the resulting images.

Release automation requires successful default-branch push CI for the exact
source commit. Historical tags without that evidence fail closed, even when
legacy build paths are recognized. Publish a new properly tested release; there
is no implicit historical-CI bypass. Rebuilds do not upgrade old runtime sources.

Scheduled refreshes select one numerically newest stable SemVer tag. Manual
refreshes may select an older stable tag or a bounded recent-tag count; their
major/minor/latest aliases are protected against downgrade. Branch protection
and mandatory PR/required-check settings remain deferred by the owner.
