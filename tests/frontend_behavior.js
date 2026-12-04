async function runFrontendChecks(sources) {
  const QueryParams = typeof URLSearchParams !== 'undefined' ? URLSearchParams : class {
    constructor(query) { this.entries = query.replace(/^\?/, '').split('&').filter(Boolean).map(part => part.split('=').map(value => decodeURIComponent(value.replace(/\+/g, ' ')))); }
    get(name) { return this.entries.find(entry => entry[0] === name)?.[1] ?? null; }
  };
  const passed = [];
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };

  function environment() {
    const nodes = new Map();
    const selectors = new Map();
    const timers = [];
    const storage = new Map();
    let now = 0;
    class Element {
      constructor(tag = 'div') {
        this.tagName = tag;
        this.value = '';
        this.textContent = '';
        this.innerHTML = '';
        this.children = [];
        this.attributes = {};
        this.events = {};
        this.parts = {};
        this.dataset = {};
        this.style = {};
        this.files = [];
        this.hidden = false;
        this.disabled = false;
        this.classes = new Set();
        this.classList = {
          add: name => this.classes.add(name),
          remove: name => this.classes.delete(name),
          toggle: (name, force) => {
            const enabled = force === undefined ? !this.classes.has(name) : force;
            enabled ? this.classes.add(name) : this.classes.delete(name);
            return enabled;
          }
        };
      }
      setAttribute(name, value) { this.attributes[name] = value; }
      getAttribute(name) { return this.attributes[name]; }
      addEventListener(type, handler) { (this.events[type] ||= []).push(handler); }
      async fire(type, event = {}) {
        const payload = {target: this, preventDefault() {}, ...event};
        for (const handler of this.events[type] || []) await handler(payload);
      }
      querySelector(selector) {
        if (this.parts[selector]) return this.parts[selector];
        if (selector === 'span' || selector === 'use' || selector === 'button[type="submit"]') return this.parts[selector] = new Element(selector);
        if (selector.startsWith('.')) return this.children.find(child => child.className === selector.slice(1)) || null;
        return null;
      }
      querySelectorAll() { return []; }
      append(...children) {
        for (const child of children) {
          child.parentElement = this;
          this.children.push(child);
          if (child.id) nodes.set(`#${child.id}`, child);
        }
      }
      replaceChildren(...children) { this.children = []; this.append(...children); }
      insertAdjacentHTML(position, content) { this.innerHTML += content; }
      remove() { this.parentElement.children = this.parentElement.children.filter(child => child !== this); }
      focus() { this.focused = true; }
      click() { return this.fire('click'); }
      reportValidity() { return true; }
    }
    const node = selector => {
      if (!nodes.has(selector)) nodes.set(selector, new Element());
      return nodes.get(selector);
    };
    const document = {
      documentElement: new Element('html'),
      querySelector: selector => selector === '#batch-results' ? nodes.get(selector) || null : node(selector),
      querySelectorAll: selector => selectors.get(selector) || [],
      createElement: tag => new Element(tag),
      addEventListener(type, handler) { node('document').addEventListener(type, handler); }
    };
    const window = {
      KakarotUI: {icon: name => `<svg data-icon="${name}"></svg>`},
      matchMedia: () => ({addEventListener() {}})
    };
    const location = {search: '', origin: 'https://converter.test'};
    const localStorage = {getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)};
    class Blob {
      constructor(parts) {
        const bytes = parts.flatMap(part => part instanceof Blob ? [...part.bytes] : typeof part === 'string' ? [...part].map(char => char.charCodeAt(0)) : [...part]);
        this.bytes = new Uint8Array(bytes);
        this.size = this.bytes.length;
      }
      slice(start, end) { return new Blob([this.bytes.slice(start, end)]); }
      async arrayBuffer() { return this.bytes.slice().buffer; }
    }
    class FormData {
      constructor() { this.fields = []; }
      append(name, value) { this.fields.push([name, value]); }
      get(name) { return this.fields.find(item => item[0] === name)?.[1] ?? null; }
      getAll(name) { return this.fields.filter(item => item[0] === name).map(item => item[1]); }
    }
    const setTimeout = (callback, milliseconds) => { timers.push({callback, milliseconds}); return timers.length; };
    class Date extends globalThis.Date { static now() { return now; } }
    const response = (payload, status = 200, headers = {}) => ({ok: status >= 200 && status < 300, status, json: async () => payload, headers: {get: name => headers[name] ?? null, has: name => headers[name] !== undefined}});
    function execute(file, exports = '') {
      const fetch = (...args) => window.KakarotUI.apiFetch(...args);
      return new Function('document', 'window', 'localStorage', 'location', 'URLSearchParams', 'FormData', 'setTimeout', 'fetch', 'Date', 'Blob', `${sources[file]}\n${exports}`)(document, window, localStorage, location, QueryParams, FormData, setTimeout, window.rawFetch || fetch, Date, Blob);
    }
    const advance = milliseconds => {
      now += milliseconds;
      const timer = timers.shift();
      check(Boolean(timer), 'Expected a scheduled retry');
      timer.callback();
    };
    return {node, nodes, selectors, document, window, location, storage, timers, response, execute, advance, Element, Blob};
  }

  {
    const env = environment();
    const themeButtons = [env.node('#theme-toggle'), env.node('#mobile-theme-toggle')];
    env.selectors.set('#theme-toggle, #mobile-theme-toggle', themeButtons);
    env.storage.set('kakarot-theme', 'dark');
    env.node('#mobile-nav').hidden = true;
    env.execute('site.js');
    check(env.document.documentElement.dataset.theme === 'dark', 'Saved theme must be restored');
    await themeButtons[0].click();
    check(env.storage.get('kakarot-theme') === 'light', 'Theme toggle must persist the selection');
    check(themeButtons[1].getAttribute('aria-pressed') === 'false', 'Mobile theme must stay synchronized');
    await env.node('#menu-toggle').click();
    check(!env.node('#mobile-nav').hidden, 'Mobile navigation must open');
    await env.node('document').fire('keydown', {key: 'Escape'});
    check(env.node('#mobile-nav').hidden && env.node('#menu-toggle').focused, 'Escape must close navigation and restore focus');
    passed.push('Theme persistence and keyboard navigation');
  }

  {
    const env = environment();
    let calls = 0;
    env.window.rawFetch = async () => env.response({}, 200, {'RateLimit-Remaining': String(calls++ ? 9 : 0), 'RateLimit-Reset': '5'});
    env.execute('site.js');
    await env.window.KakarotUI.apiFetch('/api/v1/tools');
    const pending = env.window.KakarotUI.apiFetch('/api/v1/health');
    await flush();
    check(calls === 1 && env.timers[0].milliseconds === 5100, 'Exhausted budget must delay the next request');
    env.advance(5100);
    await pending;
    check(calls === 2, 'Queued request must resume after the reset');
    passed.push('Proactive API budget handling');
  }

  {
    const env = environment();
    const options = {method: 'POST', body: {file: 'fixture'}};
    const calls = [];
    env.window.rawFetch = async (url, settings) => {
      calls.push({url, settings});
      return calls.length === 1 ? env.response({}, 429, {'Retry-After': '3', 'RateLimit-Remaining': '0', 'RateLimit-Reset': '3'}) : env.response({job_id: 'test'}, 202);
    };
    env.execute('site.js');
    const pending = env.window.KakarotUI.apiFetch('/api/v1/convert', options);
    await flush();
    check(calls.length === 1 && env.timers[0].milliseconds === 3100, '429 must honor Retry-After');
    env.advance(3100);
    check((await pending).status === 202, 'Rate-limited upload must be retried');
    check(calls[1].settings === options, 'Retry must preserve the upload and request method');
    passed.push('429 retry with unchanged upload');
  }

  {
    const env = environment();
    const calls = [];
    let active = true;
    env.window.rawFetch = async url => { calls.push(url); return env.response({}, 200, {'RateLimit-Remaining': '2', 'RateLimit-Reset': '10'}); };
    env.execute('site.js');
    await env.window.KakarotUI.apiFetch('/api/v1/tools');
    const poll = env.window.KakarotUI.apiFetch('/api/v1/jobs/test', {}, {reserve: 2, active: () => active}).catch(error => error.message);
    await flush();
    await env.window.KakarotUI.apiFetch('/api/v1/jobs/test', {method: 'DELETE'});
    check(calls.length === 2, 'A waiting status poll must leave cancellation usable');
    active = false;
    env.advance(10100);
    check(await poll === 'Request superseded', 'Superseded queued requests must not run');
    passed.push('Reserved capacity for cancellation and stale-request handling');
  }

  const tools = [
    {id: 'image-convert', operation: 'image_convert', name: 'Image converter', description: 'Convert images', category: 'Image tools', available: true, inputs: ['png', 'jpg'], outputs: ['webp', 'png']},
    {id: 'epub-to-pdf', operation: 'extended:epub-to-pdf', name: 'EPUB to PDF', description: 'Convert ebooks', category: 'Ebooks', available: false, inputs: ['epub'], outputs: ['pdf'], missing_dependencies: ['calibre']},
    {id: 'csv-to-parquet', operation: 'extended:csv-to-parquet', name: 'CSV to Parquet', description: 'Convert tables', category: 'Scientific data', available: true, inputs: ['csv'], outputs: ['parquet']}
  ];

  {
    const env = environment();
    env.window.KakarotUI.apiFetch = async () => env.response({tools});
    const api = env.execute('directory.js', 'return {render};');
    await flush();
    check(env.node('#directory-count').textContent === '2 tools available', 'Directory must default to available converters');
    check(!env.node('#directory-grid').innerHTML.includes('EPUB to PDF'), 'Unavailable tools must not appear as usable');
    env.node('#directory-search').value = 'EPUB to PDF';
    api.render();
    check(!env.node('#directory-grid').innerHTML.includes('EPUB to PDF') && env.node('#directory-grid').innerHTML.includes('No tools match'), 'Searching must never expose unavailable converters');
    check(!env.node('#category-filter').children.some(option => option.value === 'Ebooks'), 'Filter choices must come only from available tools');
    env.node('#directory-search').value = '';
    env.node('#category-filter').value = 'Scientific data';
    env.node('#input-filter').value = 'csv';
    env.node('#output-filter').value = 'parquet';
    api.render();
    check(env.node('#directory-count').textContent === '1 tool available', 'Combined category and format filtering must work');
    env.node('#output-filter').value = 'png';
    api.render();
    check(env.node('#directory-grid').innerHTML.includes('No tools match'), 'Empty searches need an explicit state');
    await env.node('#reset-filters').click();
    check(env.node('#directory-count').textContent === '2 tools available', 'Reset must restore available tools');
    passed.push('Available-only directory, search, combined filters and reset');
  }

  function workspace(fetchHandler = null) {
    const env = environment();
    const tabs = [env.node('#convert-tab'), env.node('#tools-tab')];
    tabs[0].dataset.view = 'convert';
    tabs[1].dataset.view = 'tools';
    env.selectors.set('.tab', tabs);
    env.window.KakarotUI.apiFetch = fetchHandler || (async () => env.response({tools}));
    const api = env.execute('app.js', 'return {state, matchingTools, setFiles, collectOptions, startJob, pollJob, cancelJob, activateTab, privateSettings, readHistory, recordHistory, recallSettings, renderHistory, loadComparison, renderOptions};');
    return {...env, api, tabs};
  }

  {
    const env = workspace();
    await flush();
    check(!env.node('#tool-list').innerHTML.includes('EPUB to PDF'), 'Workspace tool search must hide unavailable engines');
    env.api.state.detections = [
      {conversions: [{operation: 'image_convert', outputs: ['webp', 'png']}]},
      {conversions: [{operation: 'image_convert', outputs: ['png']}, {operation: 'extended:epub-to-pdf', outputs: ['pdf']}]}
    ];
    const matches = env.api.matchingTools();
    check(matches.length === 1 && matches[0].outputs.join() === 'png', 'Batch compatibility must intersect actual per-file targets');
    env.api.state.detections[1].conversions = [];
    check(!env.api.matchingTools().length, 'A batch cannot offer a converter that rejects one file');
    await env.tabs[0].fire('keydown', {key: 'ArrowRight'});
    check(env.node('#convert-view').hidden && !env.node('#tools-view').hidden, 'Keyboard navigation must switch tab panels');
    check(env.tabs[1].getAttribute('aria-selected') === 'true' && env.tabs[1].focused, 'Selected tab must be announced and focused');
    let releaseRegistry;
    let inspections = 0;
    const pending = workspace(async url => {
      if (url === '/api/v1/tools') return new Promise(resolve => { releaseRegistry = resolve; });
      inspections++;
      return env.response({format: 'png', signature: 'png-signature', metadata: {}, conversions: [{operation: 'image_convert', outputs: ['png']}]});
    });
    pending.api.setFiles([{name: 'fixture.png', size: 12}]);
    await flush();
    releaseRegistry(env.response({tools}));
    await flush();
    check(inspections === 1 && !pending.node('#convert-button').disabled, 'Late registry loading must update compatibility without repeating file uploads');
    passed.push('Batch compatibility, late registry loading and accessible tabs');
  }

  {
    const env = workspace();
    await flush();
    const files = [{name: '<script>.png', size: 20}, {name: 'bad.png', size: 15}];
    const submitted = [];
    let attempts = 0;
    env.window.KakarotUI.apiFetch = async (url, options = {}) => {
      if (url === '/api/v1/inspect') return env.response({format: 'png', signature: 'png-signature', metadata: {width: 3, height: 2}, conversions: [{operation: 'image_convert', outputs: ['webp', 'png']}]});
      if (url === '/api/v1/convert') { submitted.push(options.body); attempts++; return env.response({job_id: `job-${attempts}`}, 202); }
      return env.response({status: 'completed', progress: 100, result_name: 'result.zip', batch_results: attempts === 1 ? [{index: 0, name: files[0].name, status: 'completed'}, {index: 1, name: files[1].name, status: 'failed'}] : [{index: 0, name: files[1].name, status: 'completed'}]});
    };
    env.api.setFiles(files);
    await flush();
    check(env.node('#file-list').innerHTML.includes('&lt;script&gt;'), 'Uploaded filenames must be escaped');
    env.api.state.selected = {...tools[0], outputs: ['webp', 'png']};
    const perFile = new env.Element('select');
    perFile.dataset.fileIndex = '1';
    perFile.value = 'png';
    env.selectors.set('[data-file-index]', [perFile]);
    await env.api.startJob();
    await flush();
    check(env.api.state.failedFiles[0] === files[1], 'Only failed files should be queued for retry');
    check(!env.node('#download-link').hidden && env.node('#download-link').href.includes('job-1'), 'Successful partial batch needs a result download');
    check(!env.node('#retry-button').hidden && !env.api.state.busy, 'Failed-file retry must become usable');
    await env.api.startJob(true);
    await flush();
    check(submitted[1].getAll('files').length === 1 && submitted[1].getAll('files')[0] === files[1], 'Retry must upload only the failed file');
    check(JSON.parse(submitted[1].get('options')).per_file['0'].output_format === 'png', 'Retry must preserve and reindex individual output settings');
    passed.push('File detection, safe filenames, partial results and failed-file retry');
  }

  {
    const env = workspace();
    await flush();
    env.api.state.files = [{name: 'source.png', size: 20}];
    env.api.state.selected = tools[0];
    env.api.state.detections = [{conversions: [{operation: 'image_convert', outputs: ['webp']}]}];
    env.window.KakarotUI.apiFetch = async (url, options = {}) => env.response(options.method === 'DELETE' ? {status: 'cancelled'} : url === '/api/v1/convert' ? {job_id: 'job-cancel'} : {status: 'processing', progress: 5, batch_results: []});
    await env.api.startJob();
    await flush();
    check(env.api.state.busy && env.node('#file-input').disabled, 'Active conversion must keep files stable');
    await env.api.cancelJob();
    check(!env.api.state.busy && env.api.state.job === null && !env.node('#file-input').disabled, 'Cancellation must unlock the workspace and stop stale polling');
    check(env.node('.progress-track').getAttribute('aria-valuenow') === '100', 'Progress must be available to assistive technology');
    passed.push('Cancellation, upload protection and progress accessibility');
  }

  {
    const env = environment();
    env.node('#inspect-metadata').parentElement = new env.Element();
    env.node('#inspect-file').files = [{name: 'fixture.png'}];
    const metadata = {title: '<img src=x onerror=alert(1)>', description: 'x'.repeat(300)};
    env.window.KakarotUI.apiFetch = async () => env.response({format: 'png', mime: 'image/png', signature: 'png-signature', size: 42, metadata, conversions: []});
    env.execute('inspector.js');
    await env.node('#inspect-form').fire('submit');
    check(!env.node('#inspect-result').hidden, 'Successful inspection must show results');
    check(env.node('#inspect-metadata').children[1].textContent === metadata.title, 'Untrusted metadata must be text, not HTML');
    check(env.node('#inspect-metadata').children[3].textContent.length === 300, 'Metadata must not be silently truncated');
    check(env.node('#inspect-conversions').children[0].textContent.includes('No available conversion'), 'Unsupported files need an explicit conversion state');
    env.window.KakarotUI.apiFetch = async () => env.response({error: {message: 'Unsupported file'}}, 400);
    await env.node('#inspect-form').fire('submit');
    check(env.node('#inspect-result').hidden && env.node('#inspect-message').textContent === 'Unsupported file', 'Inspection failure must hide stale results and explain the error');
    check(!env.node('#inspect-file').disabled, 'Failed inspection must leave file selection usable');
    passed.push('Inspector metadata integrity, safe rendering and failure handling');
  }
  {
    const env = workspace();
    await flush();
    env.api.state.selected = tools[0];
    env.api.state.options = {output_format: 'webp', quality: '72', width: '800', password: 'secret', authors: 'Private person', table: 'Private table', title: 'Private title', per_file: {'0': {name: 'private-file.png'}}};
    env.api.recordHistory();
    check(!env.storage.has('kakarot-history-v1'), 'History must be off until explicitly enabled');
    env.node('#remember-history').checked = true;
    await env.node('#remember-history').fire('change');
    env.api.recordHistory();
    const stored = env.storage.get('kakarot-history-v1');
    check(!/secret|Private|private-file|password|authors|per_file/.test(stored), 'History must exclude filenames, private text, passwords and per-file data');
    const entry = JSON.parse(stored)[0];
    check(entry.options.quality === '72' && entry.options.width === '800', 'Supported numeric settings should persist');
    for (let i = 0; i < 25; i++) env.api.recordHistory();
    check(env.api.readHistory().length === 20, 'History must remain bounded');
    env.api.state.detections = [{conversions: [{operation: 'image_convert', outputs: ['webp']}]}];
    env.api.state.files = [{name: 'new.png', size: 30}];
    const quality = new env.Element('input'); quality.name = 'quality'; quality.value = '85';
    env.selectors.set('#options [name]', [quality]);
    env.api.recallSettings(entry);
    check(quality.value === '72', 'Reusing history must apply saved settings to compatible files');
    env.storage.set('kakarot-history-v1', JSON.stringify([{...entry, created: -31 * 86400000}, entry]));
    check(env.api.readHistory().length === 1, 'History must discard expired entries');
    await env.node('#clear-history').click();
    check(!env.storage.has('kakarot-history-v1'), 'Clear history must delete local entries');
    env.node('#remember-history').checked = false;
    await env.node('#remember-history').fire('change');
    check(env.storage.get('kakarot-history-enabled') === 'false', 'Disabling history must persist');
    passed.push('Private opt-in history, safe settings reuse, size limit, expiry and deletion');
  }

  {
    const env = workspace();
    await flush();
    env.api.state.job = 'preview-job';
    env.window.KakarotUI.apiFetch = async () => env.response({before: {image: 'data:image/png;base64,YQ==', width: 1600, height: 1200, preview_width: 1024, preview_height: 768, frames: 1, format: 'PNG', size: 2000}, after: {image: 'data:image/png;base64,Yg==', width: 800, height: 600, preview_width: 800, preview_height: 600, frames: 1, format: 'WEBP', size: 500}});
    await env.api.loadComparison();
    check(!env.node('#comparison-content').hidden, 'Actual image comparison should become visible');
    check(env.node('#comparison-before-facts').textContent.includes('1600 × 1200'), 'Facts must use full dimensions, not thumbnail dimensions');
    check(env.node('#comparison-change').textContent.includes('75.0%'), 'Size comparison must use actual output bytes');
    env.window.KakarotUI.apiFetch = async () => env.response({error: {message: 'Preview expired'}}, 410);
    await env.api.loadComparison();
    check(env.node('#comparison-content').hidden && env.node('#comparison-message').textContent.includes('still be downloaded'), 'Preview failure must leave conversion download usable');
    let release;
    env.window.KakarotUI.apiFetch = () => new Promise(resolve => { release = resolve; });
    const pending = env.api.loadComparison();
    env.api.state.previewRequest++;
    release(env.response({error: {message: 'Stale preview'}}, 410));
    await pending;
    check(!env.node('#comparison-message').textContent.includes('Stale preview'), 'Stale previews must not overwrite a new selection');
    passed.push('Image comparison dimensions, size changes, preview failure and stale responses');
  }

  {
    const env = environment();
    env.window.crypto = {subtle: {digest: async (algorithm, buffer) => {
      const result = new Uint8Array(32);
      [...new Uint8Array(buffer)].forEach((byte, index) => { result[index % 32] = (result[index % 32] * 31 + byte) % 256; });
      return result.buffer;
    }}};
    const file = new env.Blob(['abcdefghijklmnop']);
    file.name = 'large.dat'; file.lastModified = 7;
    const token = 'abcdefghijklmnopqrstuvwx';
    let session = {id: token, size: file.size, offset: 0, expires: 3600, chunk_bytes: 6, chunks: [], complete: false, job_id: null};
    let disconnected = false;
    const sent = [];
    env.window.KakarotUI.apiFetch = async (url, options = {}) => {
      if (options.method === 'POST') return env.response(session, 201);
      if (options.method === 'DELETE') return env.response({status: 'deleted'});
      if (options.method === 'PATCH') {
        const offset = Number(options.headers['Upload-Offset']);
        sent.push(offset);
        const size = options.body.size;
        session = {...session, offset: offset + size, chunks: [...session.chunks, {offset, size, sha256: options.headers['Upload-Checksum']}], complete: offset + size === file.size};
        if (!disconnected) { disconnected = true; throw new Error('Connection lost after commit'); }
      }
      return env.response(session);
    };
    env.execute('transfers.js');
    const controls = {active: () => true, message() {}, progress() {}};
    let failed = false;
    try { await env.window.KakarotTransfers.prepare([file], controls); } catch { failed = true; }
    check(failed && session.offset === 6, 'A network loss after commit must retain the confirmed server chunk');
    env.execute('transfers.js');
    const ids = await env.window.KakarotTransfers.prepare([file], controls);
    check(ids[0] === token && sent.join() === '0,6,12', 'Reloaded upload must verify saved bytes and resume without retransmitting them');
    check(!env.storage.get('kakarot-pending-uploads-v1').includes(file.name), 'Pending-upload storage must omit filenames');
    session.chunks[0].sha256 = '0'.repeat(64);
    let rejected = false;
    try { await env.window.KakarotTransfers.prepare([file], controls); } catch (error) { rejected = error.message.includes('differs'); }
    check(rejected, 'Changed bytes must not be appended to a saved file');
    await env.window.KakarotTransfers.discard([file], controls);
    check(env.storage.get('kakarot-pending-uploads-v1') === '[]', 'Discard must remove the browser resume token');
    passed.push('Resumable upload reload, lost response, chunk verification, privacy and discard');
  }
  {
    const env = workspace();
    await flush();
    let attempts = 0;
    let preparations = 0;
    let rejectFirst;
    const token = 'abcdefghijklmnopqrstuvwx';
    env.window.KakarotTransfers = {
      needed: () => true,
      prepare: async (files, controls) => {
        preparations++;
        attempts++;
        controls.progress(attempts === 1 ? 4 : 8, 8);
        if (attempts === 1) return new Promise((resolve, reject) => { rejectFirst = reject; });
        return [token];
      },
      inspect: async () => ({format: 'png', signature: 'png-signature', metadata: {}, conversions: [{operation: 'image_convert', outputs: ['webp']}]}),
      forget() {}
    };
    const file = {name: 'large.png', size: 9 * 1024 * 1024};
    env.api.setFiles([file]);
    await flush();
    check(env.api.state.busy && env.node('#upload-meter').value === 50, 'Resumable detection must expose confirmed progress and lock file selection');
    await env.node('#pause-upload').click();
    rejectFirst(new Error('Upload paused'));
    await flush();
    check(!env.api.state.busy && !env.node('#resume-upload').hidden, 'Pausing an upload must allow explicit resume');
    await env.node('#resume-upload').click();
    await flush();
    check(!env.api.state.busy && env.api.state.stagedIds[0] === token, 'Resuming must finish staging and inspection');
    const calls = [];
    env.window.KakarotUI.apiFetch = async (url, options = {}) => {
      calls.push({url, options});
      return env.response(url === '/api/v1/convert' ? {job_id: 'staged-job'} : {status: 'completed', progress: 100, result_name: 'image.webp', batch_results: []});
    };
    await env.api.startJob();
    await flush();
    check(preparations === 2, 'Submitting a staged file must not upload or hash it again');
    const payload = JSON.parse(calls.find(call => call.url === '/api/v1/convert').options.body);
    check(payload.upload_ids[0] === token && payload.operation === 'image_convert', 'Staged conversion must submit JSON upload IDs');
    check(!env.node('#image-comparison').hidden, 'Image results must offer an on-demand comparison');
    passed.push('Workspace upload pause/resume, progress, staged submission reuse and comparison discovery');
  }
  return passed;
}

if (typeof module !== 'undefined') {
  module.exports = {runFrontendChecks};
  if (require.main === module) {
    const fs = require('node:fs');
    const sources = Object.fromEntries(['site.js', 'app.js', 'directory.js', 'inspector.js', 'transfers.js'].map(file => [file, fs.readFileSync(`frontend/static/${file}`, 'utf8')]));
    runFrontendChecks(sources).then(results => {
      for (const result of results) console.log(`PASS ${result}`);
      console.log(`${results.length} frontend behavior checks passed`);
    }).catch(error => { console.error(error); process.exitCode = 1; });
  }
}
