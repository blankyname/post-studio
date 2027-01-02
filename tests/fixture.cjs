'use strict';

// Synthetic media. Write only the editor's ZIP bytes to stdout.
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
const assets = {slide1:pixel, slide2:pixel, slide3:pixel, slide4:pixel};
if (process.argv.includes('--gif')) {
  const header = '47494638396101000100800000000000ffffff';
  const frame = '21f904000a0000002c0000000001000100000202';
  const bytes = Buffer.from(header + frame + '440100' + frame + '4c01003b', 'hex');
  assets.loop = 'data:image/gif;base64,' + bytes.toString('base64');
  blocks.splice(1, 0,
    { type:'text', text:'First\n\nSecond\nLine' },
    { type:'text', text:'Third' },
    { type:'photo', items:[{kind:'animation', url:'asset:loop'}], caption:'Two frames' });
}
const compiled = engine.compile(blocks);
assert.deepEqual(compiled.issues, []);
const attachments = files.packageFiles(blocks, url => ({data:assets[url.slice(6)]}), true);
files.makeZip(compiled, attachments, true).arrayBuffer().then(buf => process.stdout.write(Buffer.from(buf)));
