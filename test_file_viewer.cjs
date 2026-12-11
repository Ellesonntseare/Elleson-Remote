const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {webcrypto} = require('node:crypto');
const {JSDOM} = require('jsdom');

async function main() {
  const dom = new JSDOM('<button id="openFiles">Files</button>', {
    url: 'http://127.0.0.1:8788/view/test/', runScripts: 'outside-only',
  });
  const window = dom.window;
  const source = Buffer.alloc(300000, 42);
  const writes = [];
  const saved = [];
  let sawProgress = false;
  Object.defineProperty(window, 'crypto', {value: webcrypto});
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  window.HTMLDialogElement.prototype.close = function () { this.open = false; };
  window.showSaveFilePicker = async () => ({createWritable: async () => ({
    write: async bytes => saved.push(Buffer.from(bytes)), close: async () => {}, abort: async () => {},
  })});
  window.fetch = async (_url, options) => {
    const item = JSON.parse(options.body);
    let result;
    switch (item.action) {
      case 'browse':
        result = {path: 'C:\\Files', parent: 'C:\\', roots: ['C:\\'], next: null,
          entries: [{name: '<script>file.txt', path: 'C:\\Files\\sample.bin', size: source.length, directory: false}]};
        break;
      case 'begin': result = {offset: 0}; break;
      case 'write': {
        const progress = window.document.querySelector('progress');
        sawProgress ||= progress.value > 0 && progress.value < progress.max;
        writes.push(Buffer.from(item.data, 'base64'));
        result = {offset: item.offset + writes.at(-1).length};
        break;
      }
      case 'finish': result = {complete: true, name: 'sample.bin'}; break;
      case 'stat': result = {size: source.length, modified: '1', name: 'sample.bin'}; break;
      case 'read': {
        const bytes = source.subarray(item.offset, item.offset + 256 * 1024);
        const hash = await webcrypto.subtle.digest('SHA-256', bytes);
        result = {offset: item.offset, data: bytes.toString('base64'), sha256: Buffer.from(hash).toString('hex')};
        break;
      }
      default: throw new Error(`Unexpected operation ${item.action}`);
    }
    return {ok: true, status: 200, json: async () => result};
  };
  const waitFor = async predicate => {
    for (let i = 0; i < 100; i++) {
      if (predicate()) return;
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    throw new Error('Viewer did not reach expected state');
  };
  try {
    window.eval(fs.readFileSync(path.join(__dirname, 'web/files.js'), 'utf8'));
    window.document.getElementById('openFiles').click();
    await waitFor(() => window.document.querySelector('.file-entry'));
    assert.equal(window.document.querySelector('.file-name').textContent, '<script>file.txt');
    assert.equal(window.document.querySelector('.file-name script'), null);
    const picker = window.document.querySelector('[data-picker]');
    const file = {name: 'sample.bin', size: source.length,
      slice: (start, end) => ({arrayBuffer: async () => Uint8Array.from(source.subarray(start, end)).buffer})};
    Object.defineProperty(picker, 'files', {value: [file]});
    picker.dispatchEvent(new window.Event('change'));
    await waitFor(() => window.document.querySelector('.file-transfer').textContent.includes('Saved as sample.bin'));
    assert.deepEqual(Buffer.concat(writes), source);
    assert.equal(sawProgress, true);
    assert.equal(window.document.querySelector('progress').value, source.length);
    window.document.querySelector('.file-entry button:last-child').click();
    await waitFor(() => window.document.querySelector('.file-transfer').textContent.includes('100% · Saved'));
    assert.deepEqual(Buffer.concat(saved), source);
    console.log('Viewer browse, upload/download data, progress, and filename escaping passed.');
  } finally { window.close(); }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
