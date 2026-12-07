const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const cards = $$('.card');
const filters = $$('input[name="category"]');
const search = $('#search');
const count = $('#result-count');
const selected = new Set(['all']);

function renderCards() {
  const query = (search?.value || '').trim().toLowerCase();
  let shown = 0;
  for (const card of cards) {
    const categories = card.dataset.categories.split(/\s+/);
    const matchesCategory = selected.has('all') || categories.some(category => selected.has(category));
    const matchesSearch = !query || `${card.dataset.search} ${card.textContent}`.toLowerCase().includes(query);
    card.hidden = !(matchesCategory && matchesSearch);
    if (!card.hidden) shown++;
  }
  if (count) count.textContent = `${shown} ${shown === 1 ? 'integration' : 'integrations'}`;
  if (window.gsap && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    gsap.fromTo(cards.filter(card => !card.hidden), { y: 8, opacity: .75 }, { y: 0, opacity: 1, duration: .24, stagger: .018, overwrite: true });
  }
}
filters.forEach(input => input.addEventListener('change', () => {
  if (input.value === 'all' && input.checked) {
    filters.filter(item => item !== input).forEach(item => { item.checked = false; selected.delete(item.value); });
    selected.clear(); selected.add('all');
  } else {
    selected.delete('all');
    selected.has(input.value) ? selected.delete(input.value) : selected.add(input.value);
    const all = filters.find(item => item.value === 'all');
    if (all) all.checked = false;
    if (!selected.size) { selected.add('all'); if (all) all.checked = true; }
  }
  renderCards();
}));
search?.addEventListener('input', renderCards);

const sample = $('#trace-input')?.value.trim() || '';
const input = $('#trace-input');
const message = $('#validation-message');
const preview = $('#event-preview');
const previous = $('#previous-event');
const next = $('#next-event');
const fork = $('#fork-prefix');
const rowsLabel = $('#event-position');
const meter = $('#meter-fill');
const status = $('#run-status');
const forkResult = $('#fork-result');
const forkOutput = $('#fork-output');
let events = [];
let cursor = -1;

function showEvent() {
  const event = events[cursor];
  if (!event) return;
  preview.replaceChildren();
  const box = document.createElement('div'); box.className = 'event-data';
  const type = document.createElement('strong'); type.textContent = event.type;
  const body = document.createElement('pre'); body.textContent = JSON.stringify(event, null, 2);
  box.append(type, body); preview.append(box);
  rowsLabel.textContent = `Event ${cursor + 1} of ${events.length}`;
  message.textContent = `Showing event ${cursor + 1} of ${events.length}.`;
  meter.style.width = `${((cursor + 1) / events.length) * 100}%`;
  previous.disabled = cursor <= 0; next.disabled = cursor >= events.length - 1; fork.disabled = cursor < 0;
  forkResult.hidden = true;
  if (window.gsap && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) gsap.fromTo(box, { opacity: 0, y: 6 }, { opacity: 1, y: 0, duration: .2 });
}

$('#validate-trace')?.addEventListener('click', () => {
  const lines = input.value.split(/\r?\n/).filter(line => line.trim());
  const parsed = [];
  try {
    lines.forEach((line, i) => {
      let item;
      try { item = JSON.parse(line); } catch { throw new Error(`Line ${i + 1}: invalid JSON.`); }
      if (!item || Array.isArray(item) || typeof item !== 'object' || typeof item.type !== 'string' || !item.type || !item.data || Array.isArray(item.data) || typeof item.data !== 'object') throw new Error(`Line ${i + 1}: expected an event with a type and object data.`);
      parsed.push(item);
    });
    if (!parsed.length) throw new Error('Add at least one JSONL event.');
    const header = parsed.find(item => item.type === 'session.format');
    if (header && header.data.version !== 1) throw new Error('The session.format header must declare version 1.');
    events = parsed; cursor = 0; showEvent();
    message.textContent = `Valid JSONL envelope · ${events.length} events · checked locally in this tab.`;
    const label = status?.querySelector('span'); if (label) label.textContent = 'Validated';
    if (status) status.classList.add('is-valid');
  } catch (error) {
    events = []; cursor = -1; previous.disabled = true; next.disabled = true; fork.disabled = true;
    message.textContent = error.message; const label = status?.querySelector('span'); if (label) label.textContent = 'Needs a fix';
    if (status) status.classList.remove('is-valid');
  }
});
$('#load-sample')?.addEventListener('click', () => { input.value = sample; message.textContent = 'Example data stays in this browser tab.'; });
previous?.addEventListener('click', () => { cursor = Math.max(0, cursor - 1); showEvent(); });
next?.addEventListener('click', () => { cursor = Math.min(events.length - 1, cursor + 1); showEvent(); });
fork?.addEventListener('click', () => {
  if (cursor < 0) return;
  forkOutput.textContent = events.slice(0, cursor + 1).map(event => JSON.stringify(event)).join('\n');
  forkResult.hidden = false;
  message.textContent = `Created a local prefix containing ${cursor + 1} event${cursor ? 's' : ''}.`;
});
$('#copy-fork')?.addEventListener('click', async event => {
  try { await navigator.clipboard.writeText(forkOutput.textContent); event.currentTarget.textContent = 'Copied'; }
  catch { message.textContent = 'Clipboard access is unavailable. Select and copy the prefix above.'; }
});
const snippets = {
  python: `from chronotrace import TraceWriter\n\nwith TraceWriter("run.jsonl") as trace:\n    trace.record("assistant.message", {"content": "done"})`,
  typescript: `import { TraceWriter } from "chronotrace";\n\nconst trace = await TraceWriter.open("run.jsonl");\ntrace.record("assistant.message", { content: "done" });\nawait trace.close();`,
  go: `writer, err := chronotrace.Open("run.jsonl")\nif err != nil { return err }\ndefer writer.Close()\nreturn writer.Record("assistant.message", map[string]any{"content": "done"})`
};
$$('[data-language]').forEach(tab => tab.addEventListener('click', () => {
  $$('[data-language]').forEach(item => item.setAttribute('aria-selected', String(item === tab)));
  $('#sdk-snippet').textContent = snippets[tab.dataset.language];
}));

function animatePage() {
  if (!window.gsap || !window.ScrollTrigger || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  gsap.registerPlugin(ScrollTrigger);
  const reveal = (selector, vars = {}) => gsap.fromTo(selector, { y: 20, opacity: 0, ...vars.from }, {
    y: 0, opacity: 1, duration: vars.duration || .65, stagger: vars.stagger || .08, ease: 'power2.out',
    scrollTrigger: { trigger: vars.trigger || selector, start: 'top 86%', once: true }, ...vars.to
  });
  gsap.fromTo('.hero-copy-block', { y: 22, opacity: 0 }, { y: 0, opacity: 1, duration: .75, ease: 'power3.out' });
  gsap.fromTo('.flow-panel', { y: 12, opacity: 0 }, { y: 0, opacity: 1, duration: .65, stagger: .12, delay: .2, ease: 'power2.out' });
  gsap.fromTo('.route', { strokeDasharray: 1200, strokeDashoffset: 1200 }, { strokeDashoffset: 0, duration: 1.1, stagger: .12, delay: .28, ease: 'power2.inOut' });
  reveal('.hero-caption', { trigger: '.flow', from: { y: 8 }, duration: .45 });
  reveal('.filter-rail', { trigger: '.directory', from: { x: -18, y: 0 } });
  reveal('.searchbox', { trigger: '.directory', from: { y: 10 }, duration: .45 });
  reveal('.card', { trigger: '.cards', stagger: .045, from: { y: 16 } });
  reveal('.playground-shell', { trigger: '.playground-shell', from: { y: 18 }, duration: .7 });
  reveal('.scope-card', { trigger: '.scope-grid', stagger: .1, from: { y: 18 } });
  reveal('.cta-copy', { trigger: '.cta-panel', from: { x: -18, y: 0 } });
  gsap.fromTo('.cta-route', { strokeDasharray: 1000, strokeDashoffset: 1000 }, { strokeDashoffset: 0, duration: 1.15, stagger: .1, ease: 'power2.inOut', scrollTrigger: { trigger: '.cta-diagram', start: 'top 85%', once: true } });
  reveal('.footer-col', { trigger: '.footer-main', stagger: .08, from: { y: 10 }, duration: .45 });
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', animatePage, { once: true }); else animatePage();
