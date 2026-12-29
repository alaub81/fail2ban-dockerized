# Repository Standard v1: audit and migration plan

Audit date: 2026-12-29. Reviewed checkout: `87ea19b` on `main`.
Baseline: the owner's Repository Standard v1, including its December updates,
and the November cross-repository audit stored outside this repository.
Profile: one public Linux infrastructure image, `linux/amd64` and `linux/arm64`.
This is the historical pre-migration assessment. The migration is implemented in
the working tree; see development.md, migration.md and validation.md for the
current design, operational changes and validation results.

## Failed scheduled rebuild

[Run 52476257047, job 162339700350](https://github.com/alaub81/fail2ban-dockerized/actions/runs/52476257047/job/162339700350)
rebuilt `v1.0.3` (`f908e53`) using the historical root build context.
Context resolution and the amd64 build succeeded. The failing step was
**Trivy Image (gate)**, with exit code 1:

```text
Total: 6 (HIGH: 6, CRITICAL: 0)
```

The report lists three vulnerability IDs for each of `libmariadb3` and
`mariadb-common`: `CVE-2026-101679`, `CVE-2026-101775`, and `CVE-2026-101796`.
It reports installed version `1:11.8.9+ds-0+deb13u1` and fixed version
`1:11.8.10+ds-0+deb13u1`. These are scanner findings, not an independent
assessment of exploitability in this container.

Both SARIF uploads succeeded. The final multiarch build/push was skipped;
this job did not publish its rebuilt image.

The workflow gates on `HIGH,CRITICAL`, contrary to Standard v1. Changing the
policy to block only fixable CRITICAL findings removes this particular failure
condition, but does not remediate the reported packages. The package-install
layer was cached. A scheduled refresh must force package installation to run
again; `pull: true` alone does not ensure that. Rescan the refreshed image to
verify remediation rather than assuming the reported fix is available.

Historical source checkout also matters: edits to today's Dockerfile will not
change the Dockerfile at `v1.0.3`. Legacy context and refresh behavior need tests.
The log's OCI revision label identifies workflow commit `87ea19b`, although the
source checkout is `f908e53`; metadata must identify the actual built source.

## Gap matrix

P1 covers release integrity, the failing gate, and incorrect runtime promises.
P2 covers required checks, automation, and operational documentation.

| Area | Current evidence | Required change |
| --- | --- | --- |
| Build layout | Image inputs already live in `resources/fail2ban/`; legacy context fallback exists | Preserve the layout; test the fallback and tighten context exclusions for secrets and unrelated files |
| Trivy policy — P1 | CI and both release paths block HIGH and CRITICAL; separate scans generate SARIF and gate results | One complete JSON scan per target/platform; derive full SARIF, advisory HIGH output, and a fixable-CRITICAL gate; fail on technical errors |
| Scan evidence — P1 | SARIF uploads exist, but no explicit complete JSON/SARIF report artifacts | Retain complete reports for seven days even after gate failure; distinguish target and architecture; test filtering and exceptions |
| Release authorization — P1 | Neither release path verifies successful CI of its exact source commit | Verify the newest trusted default-branch push CI run and attempt for that commit; bounded waiting, API failures and timeouts must block |
| Published image identity — P1 | Scan an amd64 prebuild, then rebuild and push amd64/arm64 | Test and scan every published platform; publish those exact checked images/digests without rebuilding after the gate |
| Release selection — P1 | Broad `v*.*.*` matching and configurable count; empty/invalid selections are not robustly handled | Strict numeric stable SemVer selection; schedule selects only the newest stable release; manual older releases supported; empty selections produce no build |
| Alias safety — P1 | Historical rebuilds always write major/minor aliases; concurrency groups differ between release events/refs | Global publication serialization; only eligible newest versions advance each major/minor/latest alias; verify complete manifests |
| Refresh — P1 | Weekly rebuild exists but cached apt installation can be reused | Explicit package cache invalidation for scheduled/manual refresh, including historical Dockerfiles |
| SMTP secrets — P1 | README, SECURITY and env example advertise `MSMTP_PASSWORD_FILE`; entrypoint reads only `MSMTP_PASSWORD` | Implement file-secret loading with documented precedence, readable/nonempty file checks, protected output permissions and no secret logging |
| Health — P1 | `Jail list:` text is accepted even if empty; external SMTP failure makes container unhealthy | Verify actual Fail2ban readiness and the documented jail policy; separate optional SMTP diagnostics from core readiness; test startup and failures |
| Runtime configuration — P2 | Host networking/capabilities and state volume exist; hardening exceptions are not fully explained | Preserve required firewall access; document privilege and journal access; evaluate dropped capabilities/read-only root with explicit writable paths and container tests |
| Local checks — P2 | No `tests/` or shared local/CI check entrypoints; CI omits advertised Actionlint | Add root-independent `tests/linter-check.sh` and `tests/test-check.sh`, centrally pinned tools and clear missing-tool failures; wire editor tasks to them |
| Static validation — P2 | Docker/Shell/YAML checks exist; no comprehensive JSON, text, docs/link or effective Compose checks | Add applicable checks, duplicate-key validation, local link/example checks and resolved production/development Compose parity |
| Runtime tests — P2 | Inline amd64 file-backend ban test; fixed sleeps; image rebuilt in another job | Extract reusable isolated fixtures and bounded readiness polling; reuse the built image for smoke/ban/scan; cover ban/unban, config, secrets, health, persistence and both platforms |
| CI planning — P2 | Every change follows the same build path; no stable aggregate status | Tested conservative change planner with docs-only and full fallback paths; `CI required` must reject failures and unplanned skips |
| Workflow hygiene — P2 | Broad workflow-level permissions; no job timeouts; CI lacks concurrency | Least privilege per job, explicit timeouts, cancel obsolete CI runs, pin critical external actions to reviewed SHAs |
| Security automation — P2 | No dedicated security workflow or history secret scan | Scheduled scans of published images on both architectures, PR commit secret scanning and monthly full-history scanning |
| Release notes — P2 | No automatic GitHub Release/notes job | Generate English commit-based notes after complete publication with real digests, versioned links and migration guidance; preserve existing releases/notes and newest-version status |
| Dependency bots — P2 | Renovate and Dependabot both own regular updates; broad Renovate automerge; no three-day age/three-PR limit | Renovate owns regular updates with precise grouping/allowlist; Dependabot owns security updates; prevent duplicate vulnerability PRs; validate config/extraction |
| GitHub settings — P2 | API reports public, default branch `main`, `allow_auto_merge: false` | Verify Renovate installation/repository access, Dependabot alerts/security updates, Actions/package permissions and effective bot merge behavior |
| Compose migration — P2 | `docker-compose.yml` and `docker-compose.dev.yml`; `fail2ban.env` is public configuration | Move to `compose.yml` / `compose.dev.yml` with migration instructions; preserve existing env names or document explicit migration; do not silently change volume identity |
| Documentation — P2 | README has placeholders and no complete development/operations guide; English and German comments mixed | English README in standard order, concrete service commands/success checks, separate local build, optional mail and file-backend examples, configuration, updates, backup/restore and development docs |
| Templates/funding — P2 | Issue templates refer to portwatcher; no PR template; lowercase funding filename; no README funding section | Correct project names, add useful PR template, rename to `.github/FUNDING.yml`, retain `buy_me_a_coffee: alaub81`, add README support link |

Branch protection, mandatory PRs, required GitHub checks and force-push/delete
restrictions remain deferred by the owner's standard. The `CI required` result
and release commit verification are still required within the workflows.
No Supercronic dependency exists here, so its special update rule does not apply.

## Functional details to preserve and correct

- Preserve host journald, file-log backend support, SSH bans through host
  iptables/nftables, persistent Fail2ban state, optional mail notifications,
  wait-before-start, custom jails and incremental ban times.
- The quick start copies only `10-sshd.local.example`; the separate
  `00-defaults.local.example` is not activated. Reconcile image defaults and
  examples explicitly, including IPv6 behavior. Do not silently overwrite an
  operator's jail settings or ignore list.
- Supply complete working bind-mount preparation, a mail-disabled minimal
  setup and an opt-in SMTP/secret example. The current image defaults to a mail
  action with placeholder SMTP credentials. Verify the advertised mail logging
  behavior; the entrypoint currently renders no explicit msmtp logfile setting.
- Move test fixtures outside runtime `data/`, and protect any additional local
  override files, secret files, state and backups with appropriate ignore rules.
- Update SECURITY's example version tags to match actual image tags without
  `v`; remove claims about unimplemented checks and unsupported private issues.
- Explain Linux host/firewall requirements for amd64/arm64. A Docker Desktop
  build does not establish protection of a macOS host's SSH service.

## Implementation sequence and acceptance

Deliver as one coordinated migration, using reviewable commits:

1. Establish shared checks and behavior fixtures. Correct secret loading,
   readiness and startup configuration, preserving existing user settings.
2. Introduce the shared scan/report policy and test it with synthetic reports:
   HIGH, fixed/unfixed CRITICAL, exceptions and technical failures.
3. Implement CI planning, one build per required platform, reusable smoke/ban
   tests, report artifacts and the fail-closed `CI required` result.
4. Replace release planning/publication with exact-commit CI authorization,
   strict stable-tag/alias handling, legacy-source support, true package
   refresh and publication of the checked digests. Test with fake APIs/clocks.
5. Add release-note generation, scheduled image/history security checks, and
   validated bot configuration. Review external GitHub settings separately.
6. Migrate Compose names, English documentation, templates and funding together.
   Validate README content preservation, local links, example commands and
   effective runtime parity of both Compose configurations.

Use the already migrated Syslogserver planning/scan/release helpers and SMA
release-note generator as patterns. Adapt only the required single-image
behavior and retain Fail2ban-specific host firewall tests.

Completion requires local lint/offline checks, container checks on both target
architectures, docs-only/full/unknown-diff CI cases, historical tag and empty
selection cases, failing gate evidence retention, and a controlled release-path
validation proving digest identity and alias safety. Package remediation needs
a fresh scan, independent of correcting the HIGH gate policy.

## Validation performed during this audit

| Check | Result |
| --- | --- |
| ShellCheck 0.11.0, both runtime scripts | Passed |
| Hadolint 2.15.1, current Dockerfile and repository config | Passed |
| Yamllint 1.38.0, strict repository scan | Passed |
| Actionlint 1.7.12, both workflows | Failed: release.yml line 109 block has SC2034 (`extra` unused) and SC2129 (group output redirections) |
| GitHub run/job logs and repository metadata | Read successfully; no remote changes made |
| Docker daemon | Socket access denied in the current environment; no local image build or runtime test performed |

Static checks do not establish runtime correctness. Renovate installation,
Dependabot security settings, registry permissions and Sponsor visibility remain
unverified. Implementation changes, workflow reruns and publication were not
performed as part of this assessment.
