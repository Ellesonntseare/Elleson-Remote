'use strict';
(() => {
  const CHUNK = 256 * 1024;
  const MAX_FILE = 2 * 1024 * 1024 * 1024;
  const MEMORY_DOWNLOAD = 256 * 1024 * 1024;
  const dialog = document.createElement('dialog');
  dialog.id = 'fileDialog';
  dialog.setAttribute('aria-label', 'Host files');
  dialog.innerHTML = `<header><h2>Files</h2><button type="button" data-close>Close</button></header>
    <div class="file-navigation"><button type="button" data-up>Up</button>
      <select data-roots aria-label="Host drive or home folder"></select>
      <form data-path-form><input data-path aria-label="Host folder path" autocomplete="off"><button>Go</button></form>
      <button type="button" data-refresh>Refresh</button></div>
    <div data-drop tabindex="0" role="button" aria-label="Choose files or drop files to upload">Drop files here or choose files</div>
    <input data-picker type="file" multiple hidden>
    <p data-status role="status"></p>
    <div data-entries class="file-entries"></div><button type="button" data-more hidden>Load more</button>
    <section data-transfers class="file-transfers" aria-label="Transfers" aria-live="polite"></section>`;
  document.body.append(dialog);
  const element = selector => dialog.querySelector(selector);
  let folder = '', parent = '', nextOffset = null, browseGeneration = 0;
  let uploadQueue = Promise.resolve();
  const active = new Set();
  const identifier = () => crypto.randomUUID().replaceAll('-', '');
  const pause = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
  const formatBytes = bytes => bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${(bytes / 1024).toFixed(1)} KB`;

  async function operation(payload, signal) {
    const body = JSON.stringify({request_id: identifier(), ...payload});
    for (let attempt = 0; attempt < 3; attempt++) {
      signal?.throwIfAborted();
      const controller = new AbortController();
      const abort = () => controller.abort();
      signal?.addEventListener('abort', abort, {once: true});
      const timer = setTimeout(abort, 28000);
      try {
        const response = await fetch('files', {method: 'POST', cache: 'no-store',
          headers: {'Content-Type': 'application/json'}, body, signal: controller.signal});
        const result = await response.json();
        if (response.ok) return result;
        if (response.status !== 504 || attempt === 2) {
          const error = new Error(result.error || 'File transfer failed');
          error.permanent = true;
          throw error;
        }
      } catch (error) {
        if (signal?.aborted || error.permanent || attempt === 2) throw error;
      } finally {
        clearTimeout(timer);
        signal?.removeEventListener('abort', abort);
      }
      await pause(500);
    }
  }

  async function browse(path = folder, more = false) {
    const generation = ++browseGeneration;
    element('[data-status]').textContent = 'Loading folder…';
    element('[data-more]').disabled = true;
    try {
      const result = await operation({action: 'browse', path, offset: more ? nextOffset : 0});
      if (generation !== browseGeneration) return;
      folder = result.path;
      parent = result.parent;
      nextOffset = result.next;
      element('[data-path]').value = folder;
      const roots = element('[data-roots]');
      roots.replaceChildren(new Option('Drives and home', ''));
      for (const root of result.roots) roots.add(new Option(root, root));
      if (!more) element('[data-entries]').replaceChildren();
      for (const entry of result.entries) {
        const row = document.createElement('div');
        row.className = 'file-entry';
        const name = document.createElement('button');
        name.type = 'button';
        name.className = 'file-name';
        name.textContent = (entry.directory ? '▸ ' : '') + entry.name;
        name.onclick = () => entry.directory ? browse(entry.path) : download(entry);
        const size = document.createElement('span');
        size.textContent = entry.directory ? 'Folder' : formatBytes(entry.size);
        row.append(name, size);
        if (!entry.directory) {
          const button = document.createElement('button');
          button.type = 'button';
          button.textContent = 'Download';
          button.onclick = () => download(entry);
          row.append(button);
        }
        element('[data-entries]').append(row);
      }
      element('[data-more]').hidden = nextOffset === null;
      element('[data-status]').textContent = !result.entries.length && !more ? 'Folder is empty' : '';
    } catch (error) {
      if (generation === browseGeneration) element('[data-status]').textContent = error.message;
    } finally {
      if (generation === browseGeneration) element('[data-more]').disabled = false;
    }
  }

  function card(name, direction, total) {
    const node = document.createElement('div');
    node.className = 'file-transfer';
    const title = document.createElement('strong');
    title.textContent = `${direction} · ${name}`;
    const progress = document.createElement('progress');
    progress.max = Math.max(total, 1);
    progress.value = 0;
    progress.setAttribute('aria-label', `${direction} ${name}`);
    const status = document.createElement('span');
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.textContent = 'Cancel';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.textContent = 'Retry';
    retry.hidden = true;
    node.append(title, progress, status, cancel, retry);
    element('[data-transfers]').prepend(node);
    return {node, status, cancel, retry, progress,
      update(bytes) {
        progress.value = bytes;
        status.textContent = `${total ? Math.floor(bytes / total * 100) : 0}% · ${formatBytes(bytes)} / ${formatBytes(total)}`;
      },
      done(message) {
        progress.value = progress.max;
        status.textContent = `100% · ${message}`;
        cancel.hidden = true;
        retry.hidden = true;
      }};
  }

  function encode(bytes) {
    let value = '';
    for (let start = 0; start < bytes.length; start += 8192) {
      value += String.fromCharCode(...bytes.subarray(start, start + 8192));
    }
    return btoa(value);
  }

  function uploads(files) {
    if (!folder) { element('[data-status]').textContent = 'Open a host folder first'; return; }
    for (const file of files) {
      const destination = folder;
      const transfer = identifier();
      const view = card(file.name, 'Sending', file.size);
      let cancelled = false;
      let controller = null;
      view.cancel.onclick = () => {
        cancelled = true;
        controller?.abort();
        view.status.textContent = 'Cancelling…';
      };
      async function run() {
        controller = new AbortController();
        active.add(controller);
        view.cancel.hidden = false;
        view.cancel.disabled = false;
        view.retry.hidden = true;
        try {
          if (cancelled) throw new DOMException('Cancelled', 'AbortError');
          if (file.size > MAX_FILE) throw new Error('Files can be up to 2 GB');
          const begin = await operation({action: 'begin', transfer, path: destination, name: file.name, size: file.size}, controller.signal);
          if (begin.complete) { view.done(`Saved as ${begin.name}`); return; }
          let offset = begin.offset;
          view.update(offset);
          while (offset < file.size) {
            controller.signal.throwIfAborted();
            const chunk = new Uint8Array(await file.slice(offset, offset + CHUNK).arrayBuffer());
            const result = await operation({action: 'write', transfer, offset, data: encode(chunk)}, controller.signal);
            if (result.offset !== offset + chunk.length) throw new Error('Unexpected upload progress. Retry');
            offset = result.offset;
            view.update(offset);
          }
          controller.signal.throwIfAborted();
          view.cancel.disabled = true;
          view.status.textContent = 'Saving on host…';
          const result = await operation({action: 'finish', transfer}, controller.signal);
          view.done(`Saved as ${result.name}`);
          if (dialog.open && folder === destination) browse(folder);
        } catch (error) {
          if (cancelled || controller.signal.aborted) {
            try {
              await operation({action: 'cancel', transfer});
              view.status.textContent = 'Cancelled';
            } catch {
              view.status.textContent = 'Cancelled locally. The host will remove the unfinished file after reconnecting';
            }
          } else {
            view.status.textContent = error.message;
          }
          view.cancel.hidden = true;
          view.retry.hidden = false;
        } finally { active.delete(controller); }
      }
      function enqueue() {
        cancelled = false;
        view.status.textContent = 'Queued';
        view.retry.hidden = true;
        view.cancel.hidden = false;
        uploadQueue = uploadQueue.then(run, run);
      }
      view.retry.onclick = enqueue;
      enqueue();
    }
  }

  async function download(entry, existingCard) {
    const view = existingCard || card(entry.name, 'Receiving', entry.size);
    view.retry.hidden = true;
    view.cancel.hidden = false;
    const controller = new AbortController();
    active.add(controller);
    view.cancel.onclick = () => controller.abort();
    view.retry.onclick = () => download(entry, view);
    let writer = null;
    try {
      // Invoke the native picker during the click, before awaiting a network request.
      const target = window.showSaveFilePicker ? await window.showSaveFilePicker({suggestedName: entry.name}) : null;
      const info = await operation({action: 'stat', path: entry.path}, controller.signal);
      if (!target && info.size > MEMORY_DOWNLOAD) throw new Error('This viewer can download files up to 256 MB. Use a browser with the Save File picker for larger files');
      if (target) writer = await target.createWritable();
      const chunks = [];
      let offset = 0;
      view.progress.max = Math.max(info.size, 1);
      while (offset < info.size) {
        const result = await operation({action: 'read', path: entry.path, size: info.size, modified: info.modified, offset}, controller.signal);
        controller.signal.throwIfAborted();
        const bytes = Uint8Array.from(atob(result.data), char => char.charCodeAt(0));
        if (!bytes.length || bytes.length > CHUNK || result.offset !== offset || offset + bytes.length > info.size) throw new Error('Incomplete file data. Retry');
        const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), byte => byte.toString(16).padStart(2, '0')).join('');
        if (digest !== result.sha256) throw new Error('File verification failed. Retry');
        if (writer) await writer.write(bytes); else chunks.push(bytes);
        offset += bytes.length;
        view.progress.value = offset;
        view.status.textContent = `${Math.floor(offset / Math.max(1, info.size) * 100)}% · ${formatBytes(offset)} / ${formatBytes(info.size)}`;
      }
      controller.signal.throwIfAborted();
      if (writer) { await writer.close(); writer = null; view.done('Saved'); }
      else {
        const url = URL.createObjectURL(new Blob(chunks, {type: 'application/octet-stream'}));
        const link = document.createElement('a');
        link.href = url; link.download = info.name; link.click();
        setTimeout(() => URL.revokeObjectURL(url), 60000);
        view.done('Download ready');
      }
    } catch (error) {
      if (writer) { try { await writer.abort(); } catch {} }
      view.status.textContent = controller.signal.aborted || error.name === 'AbortError' ? 'Cancelled' : error.message;
      view.cancel.hidden = true;
      view.retry.hidden = false;
    } finally { active.delete(controller); }
  }

  document.getElementById('openFiles').onclick = () => { dialog.showModal(); browse(); };
  element('[data-close]').onclick = () => dialog.close();
  element('[data-up]').onclick = () => browse(parent);
  element('[data-refresh]').onclick = () => browse();
  element('[data-more]').onclick = () => browse(folder, true);
  element('[data-roots]').onchange = event => { if (event.target.value) browse(event.target.value); };
  element('[data-path-form]').onsubmit = event => { event.preventDefault(); browse(element('[data-path]').value); };
  const drop = element('[data-drop]');
  drop.onclick = () => element('[data-picker]').click();
  drop.onkeydown = event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); drop.click(); } };
  element('[data-picker]').onchange = event => { uploads(event.target.files); event.target.value = ''; };
  drop.ondragover = event => { event.preventDefault(); event.dataTransfer.dropEffect = 'copy'; drop.classList.add('dragging'); };
  drop.ondragleave = () => drop.classList.remove('dragging');
  drop.ondrop = event => {
    event.preventDefault(); drop.classList.remove('dragging');
    const items = Array.from(event.dataTransfer.items || []);
    if (items.some(item => item.webkitGetAsEntry?.()?.isDirectory)) {
      element('[data-status]').textContent = 'Select files inside the folder to transfer them';
      return;
    }
    uploads(event.dataTransfer.files);
  };
  window.addEventListener('beforeunload', event => { if (active.size) { event.preventDefault(); event.returnValue = ''; } });
  window.addEventListener('pagehide', () => { for (const controller of active) controller.abort(); });
})();
