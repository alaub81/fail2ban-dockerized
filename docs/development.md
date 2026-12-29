# Development and release automation

## Local checks

Run `./tests/linter-check.sh`, `./tests/test-check.sh` and
`./tools/secret-check.sh --full` from any directory. Use
`./tests/dependency-check.sh` for the pinned Renovate schema/extraction checks. The scripts locate the repo
root, require Python 3.10+ and report missing required tools. First-time setup
needs internet access; checks and fake-API/report tests then run offline.

`tests/requirements-lint.txt` pins Python lint packages. `lint-tools.json` pins
native tools with per-platform SHA-256 assets; the installer validates downloads
and can reuse exact matching binaries from PATH. On macOS install matching
Hadolint through your package manager because its release has no macOS asset.
No host-wide package installation is performed by the scripts.

Checks cover UTF-8/LF/whitespace, duplicate JSON/YAML keys, Markdown local links,
public env examples, ShellCheck, Hadolint, Yamllint, Actionlint and Ruff. Compose
examples are resolved with disposable env files, never a user's private env.
Tests cover runtime rendering and health, conservative change planning, exact CI
selection/waiting, stable versions/aliases, image identity, notes and scan policy.

Build and run the [README local path](../README.md#build-and-run-locally), then:

```bash
python3 tests/container_check.py fail2ban-journald:latest --platform linux/arm64
```

Choose the image's platform. This isolated test creates temporary containers and
state volumes, checks daemon config/health, triggers an SSH-log ban, verifies
iptables, restarts to verify persistent restoration, unbans and removes its own
resources. It uses `--network none`; the host firewall and real accounts are not
used. CI and release both use native Linux runners for amd64/arm64. Firewall
checks require native netlink support; QEMU user-mode is not a substitute. Neither emulated tests nor a Docker Desktop VM prove host journald
integration on a deployed Linux server; validate that on your target host.

## Change planning and CI required

`tools/change_plan.py` uses the PR base or push-before SHA. Docs-only changes
run lint/documentation and secret checks without application builds. Check-only
changes run offline tests; runtime, automation, context-filter, fixture and
unknown changes require full image checks. Unknown or unavailable diffs are full
checks, never a reason to skip. Renames include old and new paths.

The always-evaluated **CI required** job rejects failed/cancelled jobs, missing
plan outputs and unplanned skips. No branch protection or mandatory check
settings are introduced. Outdated CI on the same ref can be cancelled.

## Vulnerability policy

`tests/scan-images.sh` scans each target/platform once into complete JSON, derives
complete SARIF, prints all HIGH findings as advisory, and gates only fixable
CRITICAL. Gate filtering accepts status `fixed` or an absent/null status with
`FixedVersion`. The full report retains unfixed and excepted findings. Technical
scan/conversion failures are fatal. FS vulnerability scans complement image
scans; Gitleaks handles secrets without publishing secret values in scan reports.

`.trivy-exceptions.json` starts empty. A reviewed exception must contain exact
`id`, `package`, `version`, `target`, plus `reason`, `owner` and ISO `expires`.
Expired exceptions no longer exempt findings. They only affect the gate copy.
Seven-day JSON/SARIF artifacts survive gate failures. SARIF categories distinguish
architecture and target. Fork PRs retain reports without Code Scanning uploads;
if Code Scanning is unavailable, the artifact is the evidence. Upload failures
are advisory; scanner/gate failures remain blocking.

## Releases

Git tags use strict stable `vMAJOR.MINOR.PATCH`; image tags omit `v`. Every
release/refresh first verifies the newest push CI run and attempt for the exact
source commit on the default branch. It waits up to 45 minutes, every 30 seconds,
within a 55-minute planning job. Missing CI is only waited for within that budget.
Completed failures, malformed/API responses and timeout block before image work.
Older tags lacking successful CI are blocked; there is no automatic exemption.

Tag pushes build changed inputs, or reuse an unchanged previous reachable
release by immutable digest. Missing source images cause a build; authentication
or registry errors fail. Both platform images are tested and rescanned using the
current DB, including reused images. Each native worker binds its scan receipt to the exact checked image and pushes
only that platform to a run/attempt/version-specific staging tag. The publication
job requires both native receipts, verifies the immutable remote identities,
then assembles the complete index and advances eligible release aliases. Missing,
duplicate, mismatched or failed platform evidence blocks all release aliases.
Containerd index IDs are used to execute locally; selected platform manifests
are checked and pushed with an explicit platform, preserving their digest. There
is no second build after testing. The normal Docker load/push path preserves the
checked runtime content; BuildKit attestations are not claimed as published
SBOM/provenance. Adding signed SBOM/provenance is a separate publishing extension.

All release invocations share one concurrency group and never cancel a running
publication. Only the newest eligible stable tag gets `latest`; major/minor
aliases cannot be reset by rebuilding older versions. Version tags are mutable
for package refreshes; pin digests when immutability is required.

Every Tuesday at 01:00 UTC, refresh only the numerically newest stable release.
An empty stable-tag set builds nothing. Manual `release_tag` selects a particular
stable tag; without it `num_tags` refreshes 1..20 recent stable versions.
Scheduled selection ignores manual counts. Refresh reexecutes `os-packages`;
that stage upgrades existing Debian packages before installing the application
dependencies, so fixes do not depend solely on a refreshed base-image digest.
Historical Dockerfiles without that stage use a full no-cache build. Context
fallback recognizes `Dockerfile-fail2ban` at the selected source checkout.
OCI revision metadata uses the built commit, not the workflow commit.

After complete publication, commit-based English release notes link the reachable
previous stable version, direct commits, version-specific README, exact image tag
and actual multiarch digest. Existing GitHub releases/drafts/manual notes remain
unchanged. Only the notes jobs receive `contents: write`.

If only notes failed, manually dispatch with `release_tag` and `notes_run_id`.
This downloads the prior trusted release run's complete publication receipts and
retries notes without builds or retagging. Receipts expire after seven days; retain
them externally for a longer recovery period. API failures are never treated as
proof that a release is absent. A scheduled refresh does not create a second
version announcement. Locally preview notes from downloaded receipts:

```bash
python3 tools/create_release_notes.py --tag v1.2.3 \
  --repository alaub81/fail2ban-dockerized --receipts /path/to/receipts \
  --matrix "$(cat /path/to/release-matrix.json)" --output /tmp/release-notes.md
```

Before running, replace `v1.2.3` with the actual existing tag, download that
run's receipts, and save its complete JSON release plan to the indicated matrix
file. Empty or inconsistent matrices are rejected.
Omit `--publish` for a read-only preview. Release fragments in
`docs/release-notes/<tag>.md`, when present at the target tag, provide explicit
breaking-change/migration text alongside the automatic commit list. The standard-v1
fragment is included only by the first release containing it. Links to migration,
operation and build guides are included only when present at that tag.

## Dependency and GitHub configuration

Renovate owns regular updates: Monday before 06:00 Europe/Berlin, three-day
release age, at most three PRs, no unstable versions and manual major updates.
GitHub Ubuntu runners are restricted to the reviewed `24.04` series; Ubuntu 26
runner updates require a deliberate compatibility review, matching the other
repositories. This rule only matches `github-runners` and does not constrain
Ubuntu application/base images.
Only an explicit GitHub Actions allowlist permits minor/patch/pin/digest automerge
after successful tests; platform automerge is disabled so Renovate evaluates CI.
Dependabot version PR limits are zero; its security updates and alerts remain
the intended security-PR owner. Renovate vulnerability PRs are disabled to avoid
duplication. No Supercronic dependency exists here.

External settings must be verified on GitHub: Renovate installation/repository
selection, Dependabot alerts/security updates, Actions/package access and Sponsor
visibility. Automerge was disabled in the initial audit; the selected Renovate
merge path uses normal PR merge permissions rather than GitHub auto-merge.
Branch protection, mandatory PRs, forced required checks and push/delete locks
remain explicitly deferred. The workflow release gate still applies.

## Platforms and runtime permissions

One public image, `ghcr.io/alaub81/fail2ban-dockerized`, supports `linux/amd64` and
`linux/arm64`. Both variants require execution, ban/persistence checks and Trivy
before release. No 32-bit or native Windows/macOS images are promised.

Root, host networking, `NET_ADMIN` and `NET_RAW` are documented runtime exceptions
for host firewall control and journal access. `no-new-privileges` is enabled;
there is no privileged mode. A writable root filesystem supports generated
configuration and runtime files; operator config and journal mounts are read-only,
while `/var/lib/fail2ban` is persistent. No untested capability-drop or read-only
root policy is imposed on arbitrary custom actions.

Reference APIs: [GitHub workflow runs](https://docs.github.com/en/rest/actions/workflow-runs),
[Docker index creation](https://docs.docker.com/reference/cli/docker/buildx/imagetools/create/),
[Trivy conversion](https://trivy.dev/docs/latest/references/configuration/cli/trivy_convert/).
