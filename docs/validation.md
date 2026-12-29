# Migration validation

Local validation was completed on 2026-12-29 against the migrated working tree,
starting from `87ea19b`, before publication. The migration was subsequently
committed and pushed as `a9fc2402cb511fa5b844e233c4c34641c187e897`. No release tag or
GHCR/GitHub Release was created. The initial [audit](standard-v1-audit.md) is a historical
snapshot; the implemented behavior is documented in [development](development.md)
and [migration](migration.md).

## Results

| Check | Result |
| --- | --- |
| `tests/linter-check.sh` | Passed: text, local Markdown links, public env, JSON, YAML, ShellCheck, Hadolint, Actionlint and Ruff |
| `tests/test-check.sh` | 63 offline tests passed; both standalone Compose configurations and the SMTP override resolve; effective runtime parity passed |
| `tests/dependency-check.sh` | Renovate 45.57.3 strict validation passed; actual regex extraction found all 18 native tool assets and both pinned test images |
| Full-history Gitleaks | Passed: 49 commits, no leaks |
| Working-tree text Gitleaks | Passed: tracked/new nonignored files, no leaks |
| arm64 build and container checks | Passed natively in the Docker Desktop Linux VM |
| amd64 build and container checks | Passed under Docker Desktop emulation |
| Both platform functional tests | Config/start/readiness, file-log-triggered ban, firewall rule, persistent restoration after clearing the input log and restarting, unban, and empty-jail health failure passed |
| Real msmtp file-secret parsing | Passed on both platforms without network access; private permissions and quoting verified |
| Trivy 0.77.0, fresh database | Both image gates passed; full JSON/SARIF retained; zero CRITICAL findings on either platform |
| Local release publication integration | Passed: real checked images pushed to a loopback-only temporary registry; complete two-platform index and every version alias verified |
| Release controls/notes failure cases | Covered by offline fake-API/clock/registry tests; no remote publication performed |
| `git diff --check` | Passed |

The local publication test uses a synthetic release commit/tag inventory, while
Docker execution, Trivy scanning, registry pushes, manifest assembly and alias
verification are real. Its registry container and functional-test containers/
volumes were removed after the checks. Locally built images remain available for
review as `fail2ban-standard-local:amd64` and `fail2ban-standard-local:arm64`.

## Original failure and current findings

Both fresh images contain `libmariadb3` and `mariadb-common` at
`1:11.8.10+ds-0+deb13u1`. None of the three CVE IDs that caused the linked failed
run remains attached to those packages in the fresh reports. This confirms
package remediation in addition to correcting the HIGH gate policy.

Each platform report still contains 96 HIGH findings, alongside lower-severity
and unknown findings. They remain visible and advisory under the owner's
standard. No exception was added; `.trivy-exceptions.json` is empty. Passing the
gate is not a claim that the image has no vulnerabilities. The repository FS
vulnerability scan found no supported dependency targets; Gitleaks and the
other source/configuration checks provide separate coverage.

Local publication index:

```text
sha256:21cfe598bfa84626df3bdb1f245fc618160ba87851ea48fa5ccd4ccfd3fd0810
```

Checked platform manifests:

```text
amd64 sha256:7198d7447803487db5d40f3abdc07672d28d411d4431d7b92a1b8a3598e67759
arm64 sha256:2dfab1dfc8538ada0520791cde416147ee0a27333213288bfecd8195c30228e8
```

Machine-readable local evidence is in ignored `reports/local-publication/`
(complete JSON, SARIF, checked identities and publication receipt), with local
logs under `reports/`. The Trivy cache and tool environments are ignored too.

## GitHub verification after publication

| Check | Result |
| --- | --- |
| [Full migration CI](https://github.com/alaub81/fail2ban-dockerized/actions/runs/52566616933) | All jobs passed: planner, lint, dependency validation, secrets, 63 offline tests, native amd64/arm64 builds and functional scans, and `CI required` |
| [Manual Security run](https://github.com/alaub81/fail2ban-dockerized/actions/runs/52567007524) | Full-history secret scan and published-image scans on both platforms passed |
| Scan evidence | Both CI and both Security artifacts exist with seven-day retention; all SARIF uploads completed successfully; no masked upload errors found |
| Dependabot Alerts | Was disabled; enabled and verified by API |
| Dependabot Security Updates | Was disabled; enabled and verified, not paused |
| Private vulnerability reporting | Was disabled; enabled and verified to match SECURITY.md |
| Secret scanning / push protection | Already enabled; preserved |
| Actions permissions | Enabled, all actions permitted; default token is read-only and PR review approval by Actions is disabled |
| Renovate access | Effective repository access confirmed by the bot updating [Dependency Dashboard #13](https://github.com/alaub81/fail2ban-dockerized/issues/13) after the migration, including the new tools and test-image dependencies |
| Renovate Ubuntu runners | Restricted to reviewed `24.04`, matching the owner's other repositories; real Renovate matching accepts 24.04, rejects 26/26.04, and leaves Ubuntu Docker images unaffected |
| Sponsor configuration | GitHub GraphQL resolves `BUY_ME_A_COFFEE` to the owner's configured funding URL |
| Merge settings | Merge, squash and rebase enabled; GitHub auto-merge remains disabled, consistent with Renovate's selected normal-PR merge path |
| Public GHCR access | Current `latest` manifest is readable and contains both linux/amd64 and linux/arm64 |
| Branch protection / mandatory PR/check settings | Left unchanged; deferred by the owner's standard |

The published `latest` image is still the older release: its Security scans report
102 HIGH findings per architecture, compared with 96 in the newly built migration
images. The new policy correctly keeps those findings advisory. No migration
image has been released implicitly by a push to main.

## Remaining environment checks

The release workflow still needs a deliberately requested version tag or refresh
to prove GHCR writes and GitHub Release creation on GitHub. Those production
writes were not triggered just to test permissions. Package administration API
access needs `read:packages`, absent from the existing local Git credential; the
public pull and scan path is verified. Exact installed-app selection settings
could not be read with this credential, although Renovate's effective repository
access is demonstrated by fresh bot activity. The in-app browser has no signed-in
GitHub session. No additional credential scopes were requested or granted.

Host journald matching, your actual SSH unit/port and IPv6 firewall behavior need
verification on the deployment host. These tests deliberately use a disposable
network namespace and do not alter the developer host firewall or use real SMTP
credentials. See [migration instructions](migration.md) before updating existing
installations, especially mail opt-in, Compose names and persistent volume identity.
