const grid = document.querySelector('#directory-grid');
const search = document.querySelector('#directory-search');
const category = document.querySelector('#category-filter');
const inputFormat = document.querySelector('#input-filter');
const outputFormat = document.querySelector('#output-filter');
const availability = document.querySelector('#availability-filter');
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
      && (!outputFormat.value || tool.outputs.includes(outputFormat.value))
      && (availability.value === 'all' || (availability.value === 'available' ? tool.available : !tool.available));
  });
  const availableCount = matches.filter(tool => tool.available).length;
  count.textContent = `${matches.length} tool${matches.length === 1 ? '' : 's'}${availability.value === 'all' ? ` · ${availableCount} available` : availability.value === 'available' ? ' available' : ' need an engine'}`;
  grid.innerHTML = matches.map(tool => {
    const href = tool.available ? `/convert?tool=${encodeURIComponent(tool.operation)}` : '/api/v1/capabilities';
    const requirements = (tool.missing_dependencies || []).join(', ') || 'Optional engine';
    return `<tr>
      <td><a class="conversion-name" href="${href}">${escapeValue(tool.name)}</a><p class="conversion-description">${escapeValue(tool.description)}</p><span class="conversion-category">${escapeValue(tool.category)}</span></td>
      <td><span class="mobile-column-label">Input</span><span class="format-value">${escapeValue(tool.inputs.join(' · ').toUpperCase())}</span></td>
      <td><span class="mobile-column-label">Output</span><span class="format-value">${escapeValue(tool.outputs.join(' · ').toUpperCase())}</span></td>
      <td><span class="status ${tool.available ? '' : 'status-unavailable'}">${tool.available ? 'Available' : 'Needs engine'}</span>${tool.available ? '' : `<span class="dependency-note">Requires ${escapeValue(requirements)}</span>`}</td>
      <td><a class="row-action" href="${href}" aria-label="${escapeValue(tool.available ? `Use ${tool.name}` : `View requirements for ${tool.name}`)}">${tool.available ? 'Use tool' : 'Details'} ${window.KakarotUI.icon('chevron')}</a></td>
    </tr>`;
  }).join('');
  if (!matches.length) grid.innerHTML = '<tr><td class="empty-state" colspan="5">No tools match these filters. Try another format or reset the filters.</td></tr>';
}

for (const element of [search, category, inputFormat, outputFormat, availability]) {
  element.addEventListener('input', render);
  element.addEventListener('change', render);
}
document.querySelector('#reset-filters').addEventListener('click', () => {
  search.value = '';
  category.value = '';
  inputFormat.value = '';
  outputFormat.value = '';
  availability.value = 'available';
  render();
  search.focus();
});

async function loadDirectory() {
  try {
    const response = await window.KakarotUI.apiFetch('/api/v1/tools', {}, {onWait: seconds => { count.textContent = `API limit reached. Loading tools in ${seconds} seconds…`; }});
    if (!response.ok) throw new Error('Directory unavailable');
    const data = await response.json();
    tools = data.tools;
    fillFilter(category, [...new Set(tools.map(tool => tool.category))], false);
    fillFilter(inputFormat, [...new Set(tools.flatMap(tool => tool.inputs))]);
    fillFilter(outputFormat, [...new Set(tools.flatMap(tool => tool.outputs))]);
    render();
  } catch {
    count.textContent = 'The conversion directory could not be loaded.';
    grid.innerHTML = '<tr><td class="empty-state" colspan="5">Reload the page to try again. You can check the server status in the documentation.</td></tr>';
  }
}
loadDirectory();
