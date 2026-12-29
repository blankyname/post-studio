'use strict';

// A synthetic four-slide post. Write only the editor's ZIP bytes to stdout.
const assert = require('node:assert/strict');
const { engine, files } = require('./load-editor.cjs');
const pixel = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4n+EKAAQWAa14UCJ+AAAAAElFTkSuQmCC';
const blocks = [
  { type: 'text', id: 'heading', text: '# Photo notes' },
  { type: 'slideshow', id: 'gallery', caption: '',
    items: [1, 2, 3, 4].map(i => ({ kind: 'photo', url: 'asset:slide' + i })) },
  { type: 'buttons', id: 'actions', align: 'center', items: [
    { kind: 'url', label: 'Read', value: 'https://telegram.org/', style: '' },
    { kind: 'copy_text', label: 'Copy', value: 'sample', style: 'primary' }
  ] }
];
const compiled = engine.compile(blocks);
assert.deepEqual(compiled.issues, []);
const attachments = files.packageFiles(blocks, () => ({ data: pixel }));
files.makeZip(compiled, attachments, true).arrayBuffer().then(buf => process.stdout.write(Buffer.from(buf)));
