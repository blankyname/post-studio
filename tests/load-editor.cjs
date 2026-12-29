'use strict';

// Use the code shipped in Editor.html so tests cannot drift from the release.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInThisContext } = require('node:vm');

const html = readFileSync(join(__dirname, '..', 'Editor.html'), 'utf8');
const scripts = Array.from(html.matchAll(/<script>([\s\S]*?)<\/script>/g), match => match[1]);
assert.equal(scripts.length, 4);
const [settings, engineSource, filesSource] = scripts;
const kit = JSON.parse(settings.match(/^const KIT = (.*);$/m)[1]);
assert.equal(kit.portable, true);
assert.equal(kit.bot, '');
assert.deepEqual(kit.media, {});
assert.equal(kit.archive, 'telegram-post.zip');

const box = { exports: {} };
runInThisContext('(function (module) {\n' + engineSource + '\n})')(box);
const files = runInThisContext('(function (KIT) {\n' + filesSource + '\nreturn PostFiles;\n})')(kit);
module.exports = { engineSource, engine: box.exports, files };
