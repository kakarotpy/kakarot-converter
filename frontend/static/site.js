window.KakarotUI = {
  icon(name) {
    return `<svg class="icon" aria-hidden="true"><use href="/static/icons.svg#${name}"></use></svg>`;
  }
};

const themeRoot = document.documentElement;
const themeButtons = [...document.querySelectorAll('#theme-toggle, #mobile-theme-toggle')];
let savedTheme = null;
try {
  savedTheme = localStorage.getItem('kakarot-theme');
} catch {}
if (savedTheme === 'dark' || savedTheme === 'light') themeRoot.dataset.theme = savedTheme;

function syncThemeControls() {
  const dark = themeRoot.dataset.theme === 'dark';
  for (const button of themeButtons) {
    button.setAttribute('aria-label', `Switch to ${dark ? 'light' : 'dark'} theme`);
    button.setAttribute('aria-pressed', String(dark));
    button.querySelector('use').setAttribute('href', `/static/icons.svg#${dark ? 'sun' : 'moon'}`);
    button.querySelector('span').textContent = `${dark ? 'Light' : 'Dark'} theme`;
  }
}

for (const button of themeButtons) {
  button.addEventListener('click', () => {
    themeRoot.dataset.theme = themeRoot.dataset.theme === 'dark' ? 'light' : 'dark';
    try {
      localStorage.setItem('kakarot-theme', themeRoot.dataset.theme);
    } catch {}
    syncThemeControls();
  });
}
syncThemeControls();

const menuToggle = document.querySelector('#menu-toggle');
const mobileNav = document.querySelector('#mobile-nav');
function closeNavigation(restoreFocus = false) {
  mobileNav.hidden = true;
  menuToggle.setAttribute('aria-expanded', 'false');
  menuToggle.setAttribute('aria-label', 'Open navigation');
  menuToggle.querySelector('use').setAttribute('href', '/static/icons.svg#menu');
  if (restoreFocus) menuToggle.focus();
}
if (menuToggle && mobileNav) {
  menuToggle.addEventListener('click', () => {
    const open = mobileNav.hidden;
    mobileNav.hidden = !open;
    menuToggle.setAttribute('aria-expanded', String(open));
    menuToggle.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
    menuToggle.querySelector('use').setAttribute('href', `/static/icons.svg#${open ? 'close' : 'menu'}`);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !mobileNav.hidden) closeNavigation(true);
  });
  mobileNav.querySelectorAll('a').forEach(link => link.addEventListener('click', () => closeNavigation()));
  window.matchMedia('(min-width: 761px)').addEventListener('change', event => {
    if (event.matches) closeNavigation();
  });
}

let apiQueue = Promise.resolve();
let apiRemaining = Infinity;
let apiResetAt = 0;
const apiPause = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

window.KakarotUI.apiFetch = async (url, options = {}, scheduling = {}) => {
  const reserve = scheduling.reserve || 0;
  const active = scheduling.active || (() => true);
  for (;;) {
    const attempt = async () => {
      if (!active()) throw new Error('Request superseded');
      const wait = apiRemaining <= reserve ? apiResetAt - Date.now() : 0;
      if (wait > 0) return {wait};
      const response = await fetch(url, options);
      const remaining = response.headers.get('RateLimit-Remaining');
      const reset = response.headers.get('RateLimit-Reset');
      if (remaining !== null && reset !== null) {
        apiRemaining = Number(remaining);
        apiResetAt = Date.now() + Number(reset) * 1000;
      }
      if (response.status !== 429 || !response.headers.has('Retry-After')) return {response};
      const seconds = Math.max(1, Number(response.headers.get('Retry-After')) || 60);
      apiRemaining = 0;
      apiResetAt = Date.now() + seconds * 1000;
      return {wait: seconds * 1000};
    };
    const pending = apiQueue.then(attempt, attempt);
    apiQueue = pending.then(() => undefined, () => undefined);
    const outcome = await pending;
    if (outcome.response) return outcome.response;
    scheduling.onWait?.(Math.ceil(outcome.wait / 1000));
    await apiPause(outcome.wait + 100);
  }
};

document.querySelectorAll('[data-api-example]').forEach(example => {
  example.textContent = example.textContent.replaceAll('http://127.0.0.1:8000', location.origin);
});
