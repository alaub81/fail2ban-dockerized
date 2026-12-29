// Exercise the real Renovate regex extractor without credentials or network access.
const fs = require('fs');
const { extractPackageFile } = require('/usr/local/renovate/dist/modules/manager/custom/regex/index.js');
const managers = JSON.parse(fs.readFileSync('/config/renovate.json')).customManagers;
const tools = JSON.parse(fs.readFileSync('/config/lint-tools.json'));
const expected = Object.entries(tools).flatMap(([, specification]) =>
  Object.values(specification.assets).map(asset => ({
    depName: specification.repository, currentValue: asset.version, currentDigest: asset.sha256,
  })));
const result = extractPackageFile(fs.readFileSync('/config/lint-tools.json', 'utf8'), 'lint-tools.json', managers[0]);
if (!result || result.deps.length !== expected.length) throw Error('Incomplete native tool extraction');
for (const item of expected) {
  if (!result.deps.some(dep => Object.entries(item).every(([key, value]) => dep[key] === value))) {
    throw Error('Missing tool version/checksum: ' + JSON.stringify(item));
  }
}
const images = extractPackageFile(fs.readFileSync('/config/test-images.json', 'utf8'), 'test-images.json', managers[1]);
if (!images || images.deps.length !== 2) throw Error('Incomplete test image extraction');
console.log(`Renovate extracted ${expected.length} tool assets and ${images.deps.length} test images`);

// Verify the real package-rule matcher applies the runner limit only to runners.
const { applyPackageRules } = require('/usr/local/renovate/dist/util/package-rules/index.js');
async function checkRunnerPolicy() {
  const packageRules = JSON.parse(fs.readFileSync('/config/renovate.json')).packageRules;
  const input = { manager: 'github-actions', datasource: 'github-runners', depName: 'ubuntu', packageName: 'ubuntu', currentValue: '24.04', packageRules };
  const runner = await applyPackageRules(input, 'test');
  if (!runner.allowedVersions || !runner.allowedVersions.startsWith('/')) throw Error('Missing Ubuntu runner limit');
  const allowed = new RegExp(runner.allowedVersions.slice(1, -1));
  if (!allowed.test('24.04') || allowed.test('26.04') || allowed.test('26')) throw Error('Ubuntu 26 runner update was not blocked');
  const baseImage = await applyPackageRules({ ...input, manager: 'dockerfile', datasource: 'docker' }, 'test');
  if (baseImage.allowedVersions) throw Error('Runner rule must not restrict Ubuntu base images');
  console.log('Renovate runner policy accepts 24.04 and rejects 26/26.04; Docker images unaffected');
}
checkRunnerPolicy().catch(error => { console.error(error.message); process.exit(1); });

// A short tag such as registry:2 also occurs in sha256 and in the digest itself.
// Exercise the real updater to prevent a branch update failure on major bumps.
async function checkDockerReplacement() {
  const assert = require('node:assert/strict');
  const { GlobalConfig } = require('/usr/local/renovate/dist/config/global.js');
  const { doAutoReplace } = require('/usr/local/renovate/dist/workers/repository/update/branch/auto-replace.js');
  const localDir = '/tmp/renovate-image-update-test';
  fs.mkdirSync(localDir, { recursive: true });
  GlobalConfig.set({ localDir });
  const packageRules = JSON.parse(fs.readFileSync('/config/renovate.json')).packageRules;
  const managerConfig = managers[1];
  const oldDigest = 'sha256:' + '2'.repeat(64);
  const newDigest = 'sha256:' + 'a'.repeat(64);
  const fixture = JSON.stringify({ registry: `registry:2@${oldDigest}` });
  const dep = extractPackageFile(fixture, 'test-images.json', managerConfig).deps[0];
  const upgrade = { ...managerConfig, ...dep, manager: 'regex', packageFile: 'test-images.json', depIndex: 0, newValue: '3', newDigest, autoReplaceGlobalMatch: true };
  await assert.rejects(() => doAutoReplace(upgrade, fixture, false), /update-failure/);
  const configured = await applyPackageRules({ ...upgrade, packageRules }, 'test');
  assert.equal(configured.autoReplaceGlobalMatch, false);
  const updated = await doAutoReplace(configured, fixture, false);
  assert.equal(JSON.parse(updated).registry, `registry:3@${newDigest}`);
  const digestOnly = { ...configured, currentValue: '3', currentDigest: newDigest, newValue: '3', newDigest: oldDigest, replaceString: `"registry:3@${newDigest}"` };
  const digestUpdated = await doAutoReplace(digestOnly, updated, false);
  assert.equal(JSON.parse(digestUpdated).registry, `registry:3@${oldDigest}`);
  console.log('Renovate Docker updater: major tag+digest and digest-only updates passed; unsafe global replacement rejected');
}
checkDockerReplacement().catch(error => { console.error(error); process.exit(1); });
