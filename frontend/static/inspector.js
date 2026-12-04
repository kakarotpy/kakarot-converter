const form = document.querySelector('#inspect-form');
const fileInput = document.querySelector('#inspect-file');
const message = document.querySelector('#inspect-message');
const result = document.querySelector('#inspect-result');
const pretty = value => typeof value === 'string' ? value : JSON.stringify(value, null, 2);

function fact(label, value) {
  const item = document.createElement('div');
  const key = document.createElement('span');
  const content = document.createElement('strong');
  key.textContent = label;
  content.textContent = value;
  item.append(key, content);
  return item;
}

fileInput.addEventListener('change', () => {
  result.hidden = true;
  message.textContent = '';
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (!fileInput.files.length) return;
  const file = fileInput.files[0];
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  fileInput.disabled = true;
  form.setAttribute('aria-busy', 'true');
  message.textContent = 'Checking file contents…';
  result.hidden = true;
  const data = new FormData();
  data.append('file', file);
  try {
    const response = await window.KakarotUI.apiFetch('/api/v1/inspect', {method: 'POST', body: data}, {onWait: seconds => { message.textContent = `API limit reached. Inspecting in ${seconds} seconds…`; }});
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || 'Inspection failed');
    message.textContent = `Inspection complete: ${file.name}`;
    const size = payload.size < 1048576 ? `${(payload.size / 1024).toFixed(2)} KB` : `${(payload.size / 1048576).toFixed(2)} MB`;
    document.querySelector('#inspect-facts').replaceChildren(
      fact('Detected format', payload.format.toUpperCase()),
      fact('MIME type', payload.mime),
      fact('Content signature', payload.signature),
      fact('File size', size)
    );
    const metadata = document.querySelector('#inspect-metadata');
    metadata.replaceChildren();
    const previousEmpty = metadata.parentElement.querySelector('.metadata-empty');
    if (previousEmpty) previousEmpty.remove();
    for (const [key, value] of Object.entries(payload.metadata || {})) {
      const term = document.createElement('dt');
      const detail = document.createElement('dd');
      term.textContent = key.replaceAll('_', ' ');
      detail.textContent = pretty(value);
      metadata.append(term, detail);
    }
    if (!metadata.children.length) {
      const empty = document.createElement('p');
      empty.className = 'metadata-empty';
      empty.textContent = 'No additional metadata was returned for this file.';
      metadata.parentElement.append(empty);
    }
    const grid = document.querySelector('#inspect-conversions');
    grid.replaceChildren();
    for (const tool of payload.conversions) {
      const row = document.createElement('a');
      row.className = 'conversion-item';
      row.href = `/convert?tool=${encodeURIComponent(tool.operation)}`;
      const info = document.createElement('div');
      const title = document.createElement('h3');
      title.textContent = tool.name;
      const description = document.createElement('p');
      description.textContent = tool.description;
      const formats = document.createElement('span');
      formats.className = 'format-value';
      formats.textContent = `${payload.format.toUpperCase()} → ${tool.outputs.join(' · ').toUpperCase()}`;
      info.append(title, description, formats);
      row.append(info);
      row.insertAdjacentHTML('beforeend', window.KakarotUI.icon('arrow'));
      grid.append(row);
    }
    if (!payload.conversions.length) {
      const empty = document.createElement('p');
      empty.className = 'empty-state';
      empty.textContent = 'No available conversion is registered for this detected format.';
      grid.append(empty);
    }
    result.hidden = false;
  } catch (error) {
    message.textContent = error.message;
  } finally {
    submit.disabled = false;
    fileInput.disabled = false;
    form.setAttribute('aria-busy', 'false');
  }
});
