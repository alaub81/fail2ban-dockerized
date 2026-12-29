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
