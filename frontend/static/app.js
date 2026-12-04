const state = {tools: [], selected: null, files: [], activeFiles: [], failedFiles: [], detections: [], job: null, batchFailures: [], request: 0, busy: false, stagedIds: [], transfer: 0, uploadPaused: false, options: {}, recalled: null, previewRequest: 0};
const $ = selector => document.querySelector(selector);
const safeText = value => String(value).replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
const formatBytes = value => value < 1024 ? `${value} B` : value < 1048576 ? `${(value / 1024).toFixed(1)} KB` : `${(value / 1048576).toFixed(2)} MB`;
const uiIcon = name => window.KakarotUI.icon(name);

function readPreference(name) {
  try {
    return localStorage.getItem(name);
  } catch {
    return null;
  }
}

function setWorking(busy) {
  state.busy = busy;
  for (const id of ['#file-input', '#choose-files', '#replace-files']) $(id).disabled = busy;
  $('#drop-zone').setAttribute('aria-disabled', String(busy));
  $('#tool-select').disabled = busy || !matchingTools().length;
  document.querySelectorAll('#options input, #options select').forEach(input => { input.disabled = busy; });
  $('#convert-button').disabled = busy || !state.files.length || !state.selected;
  renderHistory();
}

async function loadTools() {
  try {
    const response = await window.KakarotUI.apiFetch('/api/v1/tools');
    if (!response.ok) throw new Error('Directory unavailable');
    const data = await response.json();
    state.tools = (data.tools || []).filter(tool => tool.available);
    renderSelect();
    renderToolList();
    renderHistory();
    if (state.detections.length) renderDetection();
  } catch {
    $('#job-message').textContent = 'The conversion directory could not be loaded. Reload the page to try again.';
  }
}

function matchingTools() {
  if (!state.detections.length) return [];
  return state.tools.filter(tool => tool.available && state.detections.every(detection => detection.conversions.some(item => item.operation === tool.operation)))
    .map(tool => ({...tool, outputs: tool.outputs.filter(output => state.detections.every(detection => detection.conversions.some(item => item.operation === tool.operation && item.outputs.includes(output))))}))
    .filter(tool => tool.outputs.length);
}

function renderSelect() {
  const select = $('#tool-select');
  const matching = matchingTools();
  const prompt = !state.files.length ? 'Choose files to see compatible tools' : matching.length ? `Choose from ${matching.length} compatible tool${matching.length === 1 ? '' : 's'}` : 'No available tool accepts these files';
  select.innerHTML = `<option value="">${prompt}</option>`;
  select.disabled = state.busy || !matching.length;
  for (const tool of matching) {
    const option = document.createElement('option');
    option.value = tool.operation;
    option.textContent = `${tool.name} · ${tool.outputs.join(', ').toUpperCase()}`;
    select.append(option);
  }
  const requested = new URLSearchParams(location.search).get('tool');
  const remembered = readPreference('kakarot-last-tool');
  const preferred = matching.find(tool => tool.operation === state.recalled?.operation)
    || matching.find(tool => tool.operation === requested)
    || matching.find(tool => tool.operation === state.selected?.operation)
    || matching.find(tool => tool.operation === remembered)
    || (matching.length === 1 ? matching[0] : null);
  state.selected = preferred || null;
  if (preferred) select.value = preferred.operation;
  renderOptions();
  $('#convert-button').disabled = state.busy || !state.files.length || !state.selected;
}

function renderToolList(filter = '') {
  const query = filter.toLowerCase();
  const list = $('#tool-list');
  const matches = state.tools.filter(tool => `${tool.name} ${tool.id.replaceAll('-', ' ')} ${tool.category} ${tool.description} ${tool.inputs.join(' ')} ${tool.outputs.join(' ')}`.toLowerCase().includes(query));
  list.innerHTML = matches.map(tool => `<a class="tool-list-link" href="/convert?tool=${encodeURIComponent(tool.operation)}"><span>${uiIcon('file')}${safeText(tool.name)}</span><small>Choose a file</small></a>`).join('');
  if (!matches.length) list.innerHTML = '<p class="empty-state">No tools match your search. Try a format or task name.</p>';
}

function optionField(label, name, type = 'text', value = '', attrs = '') {
  return `<div class="field"><label for="option-${name}">${label}</label><input class="option-input" id="option-${name}" name="${name}" type="${type}" value="${safeText(value)}" ${attrs}></div>`;
}

function outputField(tool) {
  return `<div class="field"><label for="option-output_format">Output format</label><select class="option-input" id="option-output_format" name="output_format">${tool.outputs.map(value => `<option value="${safeText(value)}">${safeText(value).toUpperCase()}</option>`).join('')}</select></div>`;
}

function renderOptions() {
  const holder = $('#options');
  const tool = state.selected;
  if (!tool) {
    holder.innerHTML = '';
    return;
  }
  let markup = '';
  const op = tool.operation;
  if (op === 'image_convert') {
    markup = `${outputField(tool)}${optionField('Quality', 'quality', 'number', '85', 'min="1" max="100"')}${optionField('Width', 'width', 'number', '', 'min="1"')}${optionField('Height', 'height', 'number', '', 'min="1"')}${optionField('Background for formats without transparency', 'background', 'text', '', 'placeholder="#ffffff"')}<label class="check-field"><input type="checkbox" name="remove_metadata"> Remove metadata</label>`;
  } else if (op === 'images_to_pdf') {
    markup = '<div class="output-note"><span>Output</span><strong>PDF</strong><small>Images are combined in the order shown above.</small></div>';
  } else if (op.startsWith('pdf_')) {
    const output = op === 'pdf_text' ? 'TXT' : op === 'pdf_metadata' ? 'JSON' : 'PDF';
    markup = `<div class="output-note"><span>Output</span><strong>${output}</strong></div>`;
    if (['pdf_extract', 'pdf_delete', 'pdf_reorder', 'pdf_rotate'].includes(op)) markup += optionField('Pages', 'pages', 'text', '', 'placeholder="1-3, 5"');
    if (op === 'pdf_reorder') markup += optionField('New page order', 'order', 'text', '', 'placeholder="3, 1, 2"');
    if (op === 'pdf_rotate') markup += '<div class="field"><label for="option-degrees">Rotation</label><select class="option-input" id="option-degrees" name="degrees"><option value="90">90° clockwise</option><option value="180">180°</option><option value="270">270° clockwise</option></select></div>';
    if (['pdf_merge', 'pdf_unlock', 'pdf_extract'].includes(op)) markup += optionField('PDF password, if required', 'password', 'password');
  } else if (['document_convert', 'spreadsheet_convert', 'media_convert'].includes(op)) {
    markup = outputField(tool);
  } else if (op.startsWith('archive_')) {
    markup = `<div class="output-note"><span>Output</span><strong>${op === 'archive_inspect' ? 'JSON' : op === 'archive_create_tar' ? 'TAR' : 'ZIP'}</strong></div>`;
  } else if (tool.outputs.length === 1) {
    markup = `<div class="output-note"><span>Output</span><strong>${safeText(tool.outputs[0]).toUpperCase()}</strong></div>`;
  } else {
    markup = outputField(tool);
  }
  if (op.startsWith('extended:')) {
    const supported = tool.options || [];
    if (supported.includes('offset_ms')) markup += optionField('Timing offset (milliseconds)', 'offset_ms', 'number', '0');
    if (supported.includes('line_ending')) markup += '<div class="field"><label for="option-line_ending">Line endings</label><select class="option-input" id="option-line_ending" name="line_ending"><option value="lf">LF</option><option value="crlf">CRLF</option><option value="cr">CR</option></select></div>';
    if (supported.includes('table')) markup += optionField('Table name', 'table', 'text', 'data');
    const labels = {title: 'Book title', authors: 'Authors', tags: 'Tags', language: 'Language', array: 'Array name', variable: 'Variable name', x_column: 'Longitude column', y_column: 'Latitude column', crs: 'Coordinate reference system', layer: 'Dataset layer', space: 'Source color space', count: 'Number of colors', angle: 'Gradient angle', encoding: 'Input text encoding', target_encoding: 'Output text encoding', name: 'Type name', max_error: 'Maximum curve approximation error', text: 'Preview text', size: 'Preview size in pixels'};
    const defaults = {x_column: 'longitude', y_column: 'latitude', crs: 'EPSG:4326', space: 'hex', encoding: 'utf-8-sig', target_encoding: 'utf-8', count: '6', angle: '90', max_error: '1', size: '512'};
    for (const name of supported) {
      if (labels[name]) markup += optionField(labels[name], name, ['count', 'angle', 'max_error', 'size'].includes(name) ? 'number' : 'text', defaults[name] || '');
    }
    for (const [name, label] of [['allow_style_loss', 'Allow removal of SVG color and styling'], ['allow_metadata_loss', 'Allow removal of scientific metadata in CSV'], ['allow_property_loss', 'Allow removal of feature properties'], ['allow_timing_rounding', 'Allow rounding to centiseconds']]) {
      if (supported.includes(name)) markup += `<label class="check-field"><input type="checkbox" name="${name}"> ${label}</label>`;
    }
  }
  if (state.files.length > 1 && tool.outputs.length > 1 && !['pdf_merge', 'images_to_pdf', 'archive_create_zip', 'archive_create_tar'].includes(op)) {
    markup += state.files.map((file, index) => `<div class="field"><label for="file-output-${index}">${safeText(file.name)} output</label><select id="file-output-${index}" data-file-index="${index}"><option value="">Use common output</option>${tool.outputs.map(format => `<option value="${safeText(format)}">${safeText(format).toUpperCase()}</option>`).join('')}</select></div>`).join('');
  }
  holder.innerHTML = markup;
  if (state.recalled?.operation === op) {
    document.querySelectorAll('#options [name]').forEach(input => {
      const value = state.recalled.options[input.name];
      if (value === undefined) return;
      if (input.name === 'output_format' && !tool.outputs.includes(value)) return;
      if (input.type === 'checkbox') input.checked = Boolean(value);
      else if (input.tagName !== 'SELECT' || Array.from(input.options).some(option => option.value === String(value))) input.value = String(value);
    });
  }
}

function renderFiles() {
  const list = $('#file-list');
  list.hidden = !state.files.length;
  list.innerHTML = state.files.map(file => `<div class="file-item">${uiIcon('file')}<span>${safeText(file.name)}</span><span class="file-size">${formatBytes(file.size)}</span></div>`).join('');
}

function renderDetection() {
  const panel = $('#detected-panel');
  if (!state.detections.length) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  const formats = [...new Set(state.detections.map(item => item.format.toUpperCase()))];
  $('#detected-format').textContent = formats.join(' + ');
  const signatures = [...new Set(state.detections.map(item => item.signature))];
  $('#detected-signature').textContent = signatures.length === 1 ? signatures[0] : 'Content signatures checked';
  const size = state.files.reduce((total, file) => total + file.size, 0);
  const facts = [['Files', String(state.files.length)], ['Combined size', formatBytes(size)]];
  const first = state.detections[0];
  if (formats.length === 1 && first.metadata) {
    if (first.metadata.pages !== undefined && first.metadata.pages !== null) facts.push(['Pages', String(first.metadata.pages)]);
    else if (first.metadata.width && first.metadata.height) facts.push(['Dimensions', `${first.metadata.width} × ${first.metadata.height}`]);
    else if (first.metadata.glyphs) facts.push(['Glyphs', String(first.metadata.glyphs)]);
  }
  $('#detected-facts').replaceChildren(...facts.map(([label, value]) => {
    const item = document.createElement('div');
    const key = document.createElement('span');
    key.textContent = label;
    const content = document.createElement('strong');
    content.textContent = value;
    item.append(key, content);
    return item;
  }));
  const compatible = matchingTools().length;
  $('#format-detection').textContent = compatible ? `${compatible} available tool${compatible === 1 ? '' : 's'} accept ${state.files.length === 1 ? 'this file' : 'these files'}.` : 'No available conversion accepts every selected file.';
}

function setFiles(files) {
  if (state.busy || !files.length) return;
  state.request++;
  state.files = Array.from(files);
  state.detections = [];
  state.selected = null;
  state.batchFailures = [];
  state.failedFiles = [];
  state.activeFiles = [];
  state.job = null;
  state.stagedIds = [];
  state.resumeConversion = null;
  state.previewRequest++;
  $('#image-comparison').hidden = true;
  $('#comparison-content').hidden = true;
  $('#upload-progress').hidden = true;
  renderFiles();
  renderDetection();
  $('#progress-wrap').hidden = true;
  const previousBatch = $('#batch-results');
  if (previousBatch) previousBatch.replaceChildren();
  $('#retry-button').hidden = true;
  $('#job-message').textContent = 'Checking file contents…';
  $('#convert-button').disabled = true;
  $('#tool-select').innerHTML = '<option>Checking file contents…</option>';
  $('#tool-select').disabled = true;
  renderOptions();
  detectFiles();
}

async function detectFiles() {
  const request = state.request;
  const resumable = window.KakarotTransfers?.needed(state.files);
  let controls;
  try {
    let detections;
    if (resumable) {
      setWorking(true);
      controls = transferControls();
      state.stagedIds = await window.KakarotTransfers.prepare(state.files, controls);
      if (!controls.active()) throw new Error('Upload paused');
      $('#pause-upload').hidden = true;
      $('#upload-status').textContent = 'Upload complete. Checking file contents…';
      detections = [];
      for (const id of state.stagedIds) detections.push(await window.KakarotTransfers.inspect(id, controls));
      if (!controls.active()) throw new Error('Upload paused');
      $('#upload-status').textContent = 'Upload complete';
      setWorking(false);
    } else detections = await Promise.all(state.files.map(async file => {
      const data = new FormData();
      data.append('file', file);
      const response = await window.KakarotUI.apiFetch('/api/v1/inspect', {method: 'POST', body: data}, {active: () => request === state.request, onWait: seconds => { $('#job-message').textContent = `API limit reached. Continuing file inspection in ${seconds} seconds…`; }});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || `Could not inspect ${file.name}`);
      return result;
    }));
    if (request !== state.request) return;
    state.detections = detections;
    renderDetection();
    renderSelect();
    $('#job-message').textContent = matchingTools().length ? '' : 'No available conversion accepts every selected file.';
  } catch (error) {
    if (request !== state.request) return;
    if (resumable) {
      if (controls?.token !== state.transfer) return;
      pauseTransfer(error.message);
    }
    $('#job-message').textContent = error.message;
    $('#tool-select').innerHTML = '<option value="">File inspection failed</option>';
    $('#tool-select').disabled = true;
    state.selected = null;
    renderOptions();
  }
}

function collectOptions() {
  const options = {};
  document.querySelectorAll('#options [name]').forEach(input => {
    if (input.type === 'checkbox') options[input.name] = input.checked;
    else if (input.value) options[input.name] = input.value;
  });
  const perFile = {};
  document.querySelectorAll('[data-file-index]').forEach(input => {
    if (input.value) perFile[input.dataset.fileIndex] = {output_format: input.value};
  });
  if (Object.keys(perFile).length) options.per_file = perFile;
  return options;
}

async function startJob(retryOnly = false) {
  if (state.busy || !state.files.length || !state.selected) return;
  const files = retryOnly ? state.failedFiles : state.files;
  if (!files.length) return;
  const options = collectOptions();
  const inputs = [...document.querySelectorAll('#options input')];
  if (inputs.some(input => !input.reportValidity())) return;
  if (retryOnly && options.per_file) {
    options.per_file = Object.fromEntries(files.map((file, index) => [String(index), options.per_file[String(state.files.indexOf(file))] || {}]));
  }
  state.job = null;
  state.activeFiles = files;
  state.batchFailures = [];
  state.options = options;
  state.previewRequest++;
  $('#image-comparison').hidden = true;
  $('#comparison-content').hidden = true;
  setWorking(true);
  $('#retry-button').hidden = true;
  $('#progress-wrap').hidden = true;
  $('#job-message').textContent = 'Uploading files…';
  let transferring = false;
  try {
    let settings;
    if (window.KakarotTransfers?.needed(files)) {
      transferring = true;
      state.resumeConversion = () => startJob(retryOnly);
      const controls = transferControls();
      const ids = !retryOnly && state.stagedIds.length === files.length ? state.stagedIds : await window.KakarotTransfers.prepare(files, controls);
      if (!controls.active()) throw new Error('Upload paused');
      if (!retryOnly) state.stagedIds = ids;
      $('#pause-upload').hidden = true;
      $('#upload-status').textContent = 'Upload complete';
      transferring = false;
      state.resumeConversion = null;
      settings = {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({upload_ids: ids, operation: state.selected.operation, options})};
    } else {
      const form = new FormData();
      files.forEach(file => form.append('files', file));
      form.append('operation', state.selected.operation);
      form.append('options', JSON.stringify(options));
      settings = {method: 'POST', body: form};
    }
    const response = await window.KakarotUI.apiFetch('/api/v1/convert', settings, {onWait: seconds => { $('#job-message').textContent = `API limit reached. Submitting in ${seconds} seconds…`; }});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || 'Upload failed');
    state.job = data.job_id;
    $('#job-message').textContent = '';
    $('#progress-wrap').hidden = false;
    $('#download-link').hidden = true;
    $('#cancel-button').hidden = false;
    $('#cancel-button').disabled = false;
    $('#progress-status').textContent = 'Queued';
    $('#progress-percent').textContent = '0%';
    $('#progress-bar').style.width = '0%';
    $('.progress-track').setAttribute('aria-valuenow', '0');
    renderBatchResults([]);
    pollJob();
  } catch (error) {
    if (transferring) pauseTransfer(error.message);
    $('#job-message').textContent = error.message;
    setWorking(false);
    $('#retry-button').hidden = !state.failedFiles.length;
  }
}

async function pollJob() {
  if (!state.job) return;
  const jobId = state.job;
  try {
    const response = await window.KakarotUI.apiFetch(`/api/v1/jobs/${jobId}`, {}, {reserve: 2, active: () => state.job === jobId, onWait: seconds => { $('#job-message').textContent = `API limit reached. Checking job status in ${seconds} seconds…`; }});
    const data = await response.json();
    if (jobId !== state.job) return;
    if (!response.ok) {
      $('#job-message').textContent = data.error?.message || 'Job lookup failed';
      $('#cancel-button').hidden = true;
      setWorking(false);
      return;
    }
    $('#progress-status').textContent = data.status[0].toUpperCase() + data.status.slice(1);
    $('#progress-percent').textContent = `${data.progress}%`;
    $('#progress-bar').style.width = `${data.progress}%`;
    $('.progress-track').setAttribute('aria-valuenow', String(data.progress));
    renderBatchResults(data.batch_results || []);
    state.batchFailures = (data.batch_results || []).filter(item => item.status === 'failed');
    state.failedFiles = state.batchFailures.map(item => state.activeFiles[item.index]).filter(Boolean);
    if (data.status === 'completed') {
      const link = $('#download-link');
      link.href = `/api/v1/jobs/${jobId}/result`;
      link.download = data.result_name || 'result';
      link.hidden = false;
      $('#cancel-button').hidden = true;
      $('#retry-button').hidden = !state.batchFailures.length;
      $('#job-message').textContent = state.batchFailures.length ? `${data.batch_results.length - state.batchFailures.length} file${data.batch_results.length - state.batchFailures.length === 1 ? '' : 's'} converted; ${state.batchFailures.length} failed.` : 'Ready to download.';
      setWorking(false);
      window.KakarotTransfers?.forget(state.activeFiles);
      state.stagedIds = [];
      recordHistory(data);
      offerComparison(data);
      if (state.selected) {
        try {
          localStorage.setItem('kakarot-last-tool', state.selected.operation);
        } catch {}
      }
      return;
    }
    if (data.status === 'failed' || data.status === 'cancelled') {
      $('#job-message').textContent = data.error || (data.status === 'cancelled' ? 'Conversion cancelled.' : 'The job could not be completed.');
      $('#retry-button').hidden = !state.batchFailures.length;
      $('#cancel-button').hidden = true;
      setWorking(false);
      window.KakarotTransfers?.forget(state.activeFiles);
      state.stagedIds = [];
      return;
    }
    $('#job-message').textContent = '';
    setTimeout(pollJob, 7000);
  } catch (error) {
    if (jobId !== state.job) return;
    $('#job-message').textContent = `${error.message} Retrying status check…`;
    setTimeout(() => { if (state.job === jobId) pollJob(); }, 2000);
  }
}

function renderBatchResults(items) {
  let list = $('#batch-results');
  if (!list) {
    list = document.createElement('div');
    list.id = 'batch-results';
    list.className = 'file-list';
    $('#progress-wrap').append(list);
  }
  list.hidden = !items.length;
  list.replaceChildren();
  for (const item of items) {
    const row = document.createElement('div');
    row.className = 'file-item';
    const label = document.createElement('span');
    label.textContent = `${item.name}: ${item.status}${item.error ? ` · ${item.error}` : ''}`;
    row.append(label);
    if (item.status === 'completed') {
      const link = document.createElement('a');
      link.className = 'text-link';
      link.href = `/api/v1/jobs/${encodeURIComponent(state.job)}/items/${item.index}/result`;
      link.textContent = 'Download file';
      row.append(link);
    }
    list.append(row);
  }
}

async function cancelJob() {
  if (!state.job) return;
  const jobId = state.job;
  const cancel = $('#cancel-button');
  cancel.disabled = true;
  try {
    const response = await window.KakarotUI.apiFetch(`/api/v1/jobs/${jobId}`, {method: 'DELETE'}, {active: () => state.job === jobId, onWait: seconds => { $('#job-message').textContent = `API limit reached. Cancelling in ${seconds} seconds…`; }});
    const data = await response.json();
    if (state.job !== jobId) return;
    if (!response.ok) throw new Error(data.error?.message || 'Cancellation failed');
    cancel.hidden = true;
    $('#job-message').textContent = data.status === 'cancelled' ? 'Conversion cancelled.' : 'The job has already finished.';
    if (data.status === 'cancelled') {
      $('#progress-status').textContent = 'Cancelled';
      $('#progress-percent').textContent = '100%';
      $('#progress-bar').style.width = '100%';
      $('.progress-track').setAttribute('aria-valuenow', '100');
      setWorking(false);
      state.job = null;
      window.KakarotTransfers?.forget(state.activeFiles);
      state.stagedIds = [];
    }
  } catch (error) {
    $('#job-message').textContent = error.message;
    cancel.disabled = false;
  }
}

function transferControls() {
  state.uploadPaused = false;
  const token = ++state.transfer;
  $('#upload-progress').hidden = false;
  $('#pause-upload').hidden = false;
  $('#pause-upload').disabled = false;
  $('#resume-upload').hidden = true;
  $('#discard-upload').hidden = true;
  return {
    token,
    active: () => token === state.transfer && !state.uploadPaused,
    message: message => { if (token === state.transfer) $('#upload-status').textContent = message; },
    progress: (received, total) => {
      const percent = total ? Math.floor(received / total * 100) : 100;
      $('#upload-percent').textContent = `${percent}%`;
      $('#upload-meter').value = percent;
    }
  };
}

function pauseTransfer(message) {
  setWorking(false);
  $('#pause-upload').hidden = true;
  $('#resume-upload').hidden = false;
  $('#discard-upload').hidden = false;
  $('#upload-status').textContent = state.uploadPaused ? 'Upload paused. Confirmed chunks are saved.' : `${message} Choose Resume upload to retry from the confirmed offset.`;
}

function privateSettings(options) {
  const result = {};
  const numeric = ['quality', 'width', 'height', 'offset_ms', 'degrees', 'rotate', 'size', 'max_error', 'count', 'angle'];
  const choices = {line_ending: ['lf', 'crlf', 'cr'], flip: ['horizontal', 'vertical'], space: ['hex', 'rgb', 'rgba', 'hsl', 'hsla', 'hsv', 'cmyk', 'lab']};
  for (const [name, value] of Object.entries(options || {})) {
    if (numeric.includes(name) && /^-?\d+(\.\d+)?$/.test(String(value)) && String(value).length < 16) result[name] = String(value);
    if (name === 'output_format' && /^[a-z0-9]{1,12}$/.test(value)) result[name] = value;
    if (name === 'background' && /^#[a-fA-F0-9]{6}$/.test(value)) result[name] = value;
    if (name === 'remove_metadata' && typeof value === 'boolean') result[name] = value;
    if (choices[name]?.includes(value)) result[name] = value;
  }
  return result;
}

function readHistory() {
  if (readPreference('kakarot-history-enabled') !== 'true') return [];
  try {
    const saved = readPreference('kakarot-history-v1');
    if (!saved) return [];
    const value = JSON.parse(saved);
    if (!Array.isArray(value)) return [];
    const items = value.filter(item => item && typeof item.operation === 'string' && /^[a-z0-9:_-]{1,100}$/.test(item.operation) && Number.isFinite(item.created) && item.created > Date.now() - 30 * 86400000 && item.created <= Date.now())
      .slice(0, 20).map(item => ({operation: item.operation, created: item.created, options: privateSettings(item.options)}));
    localStorage.setItem('kakarot-history-v1', JSON.stringify(items));
    return items;
  } catch { return []; }
}

function recordHistory() {
  if (readPreference('kakarot-history-enabled') !== 'true' || !state.selected) return;
  const entry = {operation: state.selected.operation, created: Date.now(), options: privateSettings(state.options)};
  try {
    localStorage.setItem('kakarot-history-v1', JSON.stringify([entry, ...readHistory()].slice(0, 20)));
  } catch { $('#history-message').textContent = 'Browser storage is full. These settings could not be saved.'; }
  renderHistory();
}

function recallSettings(entry) {
  if (state.busy) return;
  const tool = state.tools.find(item => item.operation === entry.operation);
  if (!tool) return;
  state.recalled = {operation: entry.operation, options: privateSettings(entry.options)};
  if (state.files.length && !matchingTools().some(item => item.operation === entry.operation)) {
    $('#history-message').textContent = 'Choose compatible files to use these settings.';
    return;
  }
  state.selected = tool;
  renderSelect();
  $('#history-message').textContent = state.files.length ? 'Saved settings applied. Review them before converting.' : 'Choose files to use these settings.';
}

function renderHistory() {
  const items = readHistory();
  const list = $('#history-list');
  list.replaceChildren();
  $('#clear-history').hidden = !items.length;
  for (const item of items) {
    const tool = state.tools.find(tool => tool.operation === item.operation);
    const row = document.createElement('div');
    row.className = 'history-item';
    const label = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = tool?.name || 'Unavailable conversion';
    const details = document.createElement('small');
    const target = item.options.output_format ? ` · ${item.options.output_format.toUpperCase()}` : '';
    details.textContent = `${new Date(item.created).toLocaleDateString()}${target}`;
    label.append(title, details);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'text-link';
    button.textContent = tool ? 'Use settings' : 'Unavailable';
    button.disabled = !tool || state.busy;
    button.addEventListener('click', () => recallSettings(item));
    row.append(label, button);
    list.append(row);
  }
}

function offerComparison(data) {
  if (state.selected?.operation !== 'image_convert') return;
  const items = data.batch_results?.length ? data.batch_results.filter(item => item.status === 'completed') : [{index: 0, name: state.activeFiles[0]?.name || 'Converted image'}];
  if (!items.length) return;
  const select = $('#comparison-file');
  select.replaceChildren();
  for (const item of items) {
    const option = document.createElement('option');
    option.value = String(item.index);
    option.textContent = item.name;
    select.append(option);
  }
  select.value = String(items[0].index);
  $('#comparison-file-field').hidden = items.length === 1;
  $('#image-comparison').hidden = false;
  $('#load-comparison').hidden = false;
  $('#load-comparison').disabled = false;
  $('#comparison-message').textContent = '';
}

async function loadComparison() {
  if (!state.job) return;
  const job = state.job;
  const request = ++state.previewRequest;
  const index = $('#comparison-file').value || '0';
  const active = () => request === state.previewRequest && job === state.job;
  $('#load-comparison').disabled = true;
  $('#comparison-message').textContent = 'Loading image comparison…';
  $('#comparison-content').hidden = true;
  try {
    const response = await window.KakarotUI.apiFetch(`/api/v1/jobs/${job}/preview?index=${encodeURIComponent(index)}`, {}, {active, onWait: seconds => { if (active()) $('#comparison-message').textContent = `API limit reached. Loading in ${seconds} seconds…`; }});
    const data = await response.json();
    if (!active()) return;
    if (!response.ok) throw new Error(data.error?.message || 'Image comparison is unavailable');
    for (const label of ['before', 'after']) {
      const item = data[label];
      if (!item || !/^data:image\/png;base64,[A-Za-z0-9+/]+=*$/.test(item.image)) throw new Error('Invalid image preview');
      const image = $(`#comparison-${label}`);
      image.src = item.image;
      image.width = item.preview_width;
      image.height = item.preview_height;
      $(`#comparison-${label}-facts`).textContent = `${item.format} · ${item.width} × ${item.height} · ${formatBytes(item.size)}${item.frames > 1 ? ` · ${item.frames} frames` : ''}`;
    }
    const difference = data.after.size - data.before.size;
    const change = data.before.size ? Math.abs(difference) / data.before.size * 100 : 0;
    $('#comparison-change').textContent = difference === 0 ? 'File size unchanged.' : `${formatBytes(Math.abs(difference))} ${difference < 0 ? 'smaller' : 'larger'} (${change.toFixed(1)}%).`;
    $('#comparison-content').hidden = false;
    $('#load-comparison').hidden = true;
    $('#comparison-message').textContent = '';
  } catch (error) {
    if (active()) $('#comparison-message').textContent = `${error.message}. The converted file can still be downloaded.`;
  } finally { if (active()) $('#load-comparison').disabled = false; }
}

function activateTab(tab, focus = false) {
  document.querySelectorAll('.tab').forEach(item => {
    const active = item === tab;
    item.classList.toggle('active', active);
    item.setAttribute('aria-selected', String(active));
    item.tabIndex = active ? 0 : -1;
  });
  $('#convert-view').hidden = tab.dataset.view !== 'convert';
  $('#tools-view').hidden = tab.dataset.view !== 'tools';
  if (focus) tab.focus();
}

function setup() {
  const select = $('#tool-select');
  const input = $('#file-input');
  const drop = $('#drop-zone');
  $('#upload-hint').textContent = window.KakarotTransfers?.supported() ? 'Add one file or a batch. Uploads from 8 MiB support pause and resume.' : 'Add one file or a batch. Use HTTPS to enable resumable large uploads.';
  select.addEventListener('change', () => {
    state.recalled = null;
    state.selected = matchingTools().find(tool => tool.operation === select.value) || null;
    renderOptions();
    $('#convert-button').disabled = !state.files.length || !state.selected;
  });
  $('#choose-files').addEventListener('click', () => input.click());
  $('#replace-files').addEventListener('click', () => input.click());
  input.addEventListener('change', () => {
    setFiles(input.files);
    input.value = '';
  });
  ['dragenter', 'dragover'].forEach(event => drop.addEventListener(event, e => {
    e.preventDefault();
    if (!state.busy) drop.classList.add('dragging');
  }));
  ['dragleave', 'drop'].forEach(event => drop.addEventListener(event, e => {
    e.preventDefault();
    drop.classList.remove('dragging');
  }));
  drop.addEventListener('drop', event => { if (!state.busy) setFiles(event.dataTransfer.files); });
  drop.addEventListener('keydown', event => {
    if (event.target === drop && (event.key === 'Enter' || event.key === ' ')) {
      event.preventDefault();
      if (!state.busy) input.click();
    }
  });
  $('#convert-button').addEventListener('click', () => startJob());
  $('#retry-button').addEventListener('click', () => startJob(true));
  $('#cancel-button').addEventListener('click', cancelJob);
  $('#pause-upload').addEventListener('click', () => {
    state.uploadPaused = true;
    $('#upload-status').textContent = 'Pausing after the current request…';
    $('#pause-upload').disabled = true;
  });
  $('#resume-upload').addEventListener('click', () => {
    if (state.resumeConversion) {
      state.resumeConversion();
      return;
    }
    state.stagedIds = [];
    detectFiles();
  });
  $('#discard-upload').addEventListener('click', async () => {
    setWorking(true);
    $('#resume-upload').disabled = true;
    $('#discard-upload').disabled = true;
    try {
      const controls = {active: () => true, message: message => { $('#upload-status').textContent = message; }};
      await window.KakarotTransfers.discard(state.files, controls);
      state.stagedIds = [];
      $('#upload-progress').hidden = true;
      $('#job-message').textContent = 'Upload discarded. Choose files to start again.';
    } catch (error) { $('#upload-status').textContent = error.message; }
    finally {
      setWorking(false);
      $('#resume-upload').disabled = false;
      $('#discard-upload').disabled = false;
    }
  });
  $('#load-comparison').addEventListener('click', loadComparison);
  $('#comparison-file').addEventListener('change', () => {
    state.previewRequest++;
    $('#comparison-content').hidden = true;
    $('#load-comparison').hidden = false;
    $('#load-comparison').disabled = false;
    $('#comparison-message').textContent = '';
  });
  $('#remember-history').checked = readPreference('kakarot-history-enabled') === 'true';
  $('#remember-history').addEventListener('change', () => {
    try {
      localStorage.setItem('kakarot-history-enabled', String($('#remember-history').checked));
      if (!$('#remember-history').checked) localStorage.removeItem('kakarot-history-v1');
      $('#history-message').textContent = '';
    } catch {
      $('#remember-history').checked = false;
      $('#history-message').textContent = 'Browser storage is unavailable. History is disabled.';
    }
    renderHistory();
  });
  $('#clear-history').addEventListener('click', () => {
    try {
      localStorage.removeItem('kakarot-history-v1');
      localStorage.removeItem('kakarot-last-tool');
      $('#history-message').textContent = 'History cleared.';
    } catch { $('#history-message').textContent = 'Browser storage could not be cleared.'; }
    state.recalled = null;
    renderHistory();
  });
  $('#tool-search').addEventListener('input', event => renderToolList(event.target.value));
  const tabs = [...document.querySelectorAll('.tab')];
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => activateTab(tab));
    tab.addEventListener('keydown', event => {
      let next;
      if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
      if (event.key === 'ArrowLeft') next = (index + tabs.length - 1) % tabs.length;
      if (event.key === 'Home') next = 0;
      if (event.key === 'End') next = tabs.length - 1;
      if (next !== undefined) {
        event.preventDefault();
        activateTab(tabs[next], true);
      }
    });
  });
}
setup();
renderHistory();
loadTools();
