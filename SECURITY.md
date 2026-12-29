# Security policy

## Supported versions

`main` is the active development branch. The newest stable container release
receives scheduled package refreshes, subject to successful exact-commit CI and
security gates. Older releases are best effort and may lack the CI evidence
required for a refresh. Image version tags omit `v` (for example `:1.0.3`);
Git release tags include it. Pin manifest digests for immutable deployments.

## Report a vulnerability

Use a [private GitHub security advisory](https://github.com/alaub81/fail2ban-dockerized/security/advisories/new).
If private reporting is unavailable, contact the maintainer privately through the
contact information on their GitHub profile. Do not put credentials or
unpublished vulnerability details in public issues.

Include the affected commit/tag/digest, architecture, description and impact,
reproduction steps, anonymized configuration/logs and any proposed mitigation.
Disclosure and response timing depend on maintainer availability and upstream
fixes; coordinate privately before publishing details.

## Runtime and credentials

Host networking and `NET_ADMIN`/`NET_RAW` deliberately permit host firewall
management. Run only trusted images and jail actions. Root and a writable root
filesystem are documented exceptions for journal/firewall access, managed config
and runtime files. Operator config, machine ID and journal mounts are read-only;
state persists at `/var/lib/fail2ban`. No privileged mode is needed.

Prefer `MSMTP_PASSWORD_FILE` over an environment password. Use only one password
source and protect the host secret file, local env and backups. Never share
unredacted configuration, SMTP protocol debugging or host journal contents.

## Checks and reporting policy

Local and CI checks cover shell/Docker/YAML/JSON/Python/workflow validation,
documentation and offline behavior. Container tests use disposable network
namespaces. Gitleaks scans changed commits in CI and full history monthly.
Weekly security scans inspect published amd64/arm64 images. Package refreshes
reexecute package installation rather than relying solely on a base-image pull.

Trivy retains complete JSON/SARIF, reports all HIGH findings as advisory and
blocks fixable CRITICAL findings. Technical scan errors block. Reviewed scoped
exceptions require a reason, owner and expiry, affect only the gate and remain
visible in full reports. Reports are kept for seven days, including after a gate
failure. Upstream findings are tracked separately from changes to the gate policy.

See [development and release controls](docs/development.md) and
[migration instructions](docs/migration.md). An old-tag rebuild does not acquire
new runtime source changes.
