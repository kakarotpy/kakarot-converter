const grid = document.querySelector('#directory-grid');
const search = document.querySelector('#directory-search');
const category = document.querySelector('#category-filter');
const inputFormat = document.querySelector('#input-filter');
const outputFormat = document.querySelector('#output-filter');
const count = document.querySelector('#directory-count');
let tools = [];
const escapeValue = value => String(value).replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));

function fillFilter(element, values, uppercase = true) {
  for (const value of values.sort()) {
    const option = document.createElement('option');
    option.value = value;
    option.textContent = uppercase ? value.toUpperCase() : value;
    element.append(option);
  }
}

function render() {
  const query = search.value.toLowerCase().trim();
  const matches = tools.filter(tool => {
    const searchable = `${tool.name} ${tool.id.replaceAll('-', ' ')} ${tool.category} ${tool.description} ${tool.inputs.join(' ')} ${tool.outputs.join(' ')}`.toLowerCase();
    return searchable.includes(query)
      && (!category.value || tool.category === category.value)
      && (!inputFormat.value || tool.inputs.includes(inputFormat.value))
      && (!outputFormat.value || tool.outputs.includes(outputFormat.value));
  });
  count.textContent = `${matches.length} tool${matches.length === 1 ? '' : 's'} available`;
  grid.innerHTML = matches.map(tool => {
    const href = `/convert?tool=${encodeURIComponent(tool.operation)}`;
    return `<tr>
      <td><a class="conversion-name" href="${href}">${escapeValue(tool.name)}</a><p class="conversion-description">${escapeValue(tool.description)}</p><span class="conversion-category">${escapeValue(tool.category)}</span></td>
      <td><span class="mobile-column-label">Input</span><span class="format-value">${escapeValue(tool.inputs.join(' · ').toUpperCase())}</span></td>
      <td><span class="mobile-column-label">Output</span><span class="format-value">${escapeValue(tool.outputs.join(' · ').toUpperCase())}</span></td>
      <td><a class="row-action" href="${href}" aria-label="${escapeValue(`Use ${tool.name}`)}">Use tool ${window.KakarotUI.icon('chevron')}</a></td>
    </tr>`;
  }).join('');
  if (!matches.length) grid.innerHTML = '<tr><td class="empty-state" colspan="4">No tools match these filters. Try another format or reset the filters.</td></tr>';
}

for (const element of [search, category, inputFormat, outputFormat]) {
  element.addEventListener('input', render);
  element.addEventListener('change', render);
}
document.querySelector('#reset-filters').addEventListener('click', () => {
  search.value = '';
  category.value = '';
  inputFormat.value = '';
  outputFormat.value = '';
  render();
  search.focus();
});

async function loadDirectory() {
  try {
    const response = await window.KakarotUI.apiFetch('/api/v1/tools', {}, {onWait: seconds => { count.textContent = `API limit reached. Loading tools in ${seconds} seconds…`; }});
    if (!response.ok) throw new Error('Directory unavailable');
    const data = await response.json();
    tools = data.tools.filter(tool => tool.available);
    fillFilter(category, [...new Set(tools.map(tool => tool.category))], false);
    fillFilter(inputFormat, [...new Set(tools.flatMap(tool => tool.inputs))]);
    fillFilter(outputFormat, [...new Set(tools.flatMap(tool => tool.outputs))]);
    render();
  } catch {
    count.textContent = 'The conversion directory could not be loaded.';
    grid.innerHTML = '<tr><td class="empty-state" colspan="4">Reload the page to try again. You can check the server status in the documentation.</td></tr>';
  }
}
loadDirectory();
