const $ = (s, p = document) => p.querySelector(s), $$ = (s, p = document) => [...p.querySelectorAll(s)];

// Hero: the same form, for three companies, filled in with the same answers. Runs once.
const companies = [['AR', 'Acme Robotics', '#f6c667'], ['NL', 'Northwind Labs', '#9fc5f0'], ['GD', 'Globex Data', '#b5e08c']];
const wait = ms => new Promise(r => setTimeout(r, ms));
async function fillForms() {
  const rows = $$('#form .q'), answers = rows.map(q => $('span', q).textContent);
  for (const [initials, name, colour] of companies) {
    $('#tile').textContent = initials; $('#tile').style.background = colour; $('#company').textContent = name + ', Remote';
    rows.forEach(q => { q.classList.add('empty'); $('span', q).textContent = ''; });
    await wait(450);
    for (const [i, q] of rows.entries()) {
      for (let n = 1; n <= answers[i].length; n++) { $('span', q).textContent = answers[i].slice(0, n); await wait(34); }
      q.classList.remove('empty'); await wait(190);
    }
    await wait(900);
  }
}
if (!matchMedia('(prefers-reduced-motion: reduce)').matches) fillForms();

// Video: one large play button until it starts
const video = $('#video'), play = $('#play');
play.hidden = false; video.controls = false;
play.addEventListener('click', () => { video.controls = true; video.play(); video.focus(); });
video.addEventListener('play', () => { play.hidden = true; });

// Chapters: jump to a feature, and mark the one that is playing
const chapters = $$('#chapters button');
chapters.forEach(b => b.addEventListener('click', () => {
  video.controls = true; video.currentTime = Number(b.dataset.t); video.play();
  $('.player').scrollIntoView({ block: 'nearest' });
}));
video.addEventListener('timeupdate', () => {
  const now = chapters.findLast(b => Number(b.dataset.t) <= video.currentTime + .1);
  chapters.forEach(b => b === now ? b.setAttribute('aria-current', 'true') : b.removeAttribute('aria-current'));
});

// Filters: the same whole-word rule as find_bad_word() in runAiBot.py
const letter = /[\p{L}\p{N}_]/u;
function findBadWord(text, words) {
  return words.find(word => {
    const left = letter.test(word[0]) ? '(?<![\\p{L}\\p{N}_])' : '', right = letter.test(word.at(-1)) ? '(?![\\p{L}\\p{N}_])' : '';
    return new RegExp(left + word.replace(/[\\^$.*+?()[\]{}|\/-]/g, '\\$&') + right, 'iu').test(text);
  });
}
const words = ['Senior'], jobs = $$('#jobs li');
jobs.forEach(li => { const b = document.createElement('b'); b.textContent = li.textContent; li.replaceChildren(b, document.createElement('span')); });
function draw() {
  $('#chips').replaceChildren(...words.map(word => {
    const li = document.createElement('li'), x = document.createElement('button');
    li.append(word, x); x.type = 'button'; x.setAttribute('aria-label', 'Unblock ' + word); x.innerHTML = '<svg aria-hidden="true"><use href="#i-cross"/></svg>';
    x.addEventListener('click', () => { words.splice(words.indexOf(word), 1); draw(); $('#word').focus(); });
    return li;
  }));
  let kept = 0;
  jobs.forEach(li => { const bad = findBadWord($('b', li).textContent, words); li.className = bad ? 'no' : ''; $('span', li).textContent = bad ? 'Skipped' : 'Kept'; kept += !bad; });
  $('#count').textContent = `${kept} of ${jobs.length} jobs kept`;
  $$('.hints button').forEach(b => { b.disabled = words.some(w => w.toLowerCase() === b.dataset.word.toLowerCase()); });
}
function block(text) {
  for (const word of text.split(',').map(w => w.trim()).filter(Boolean)) if (words.length < 8 && !words.some(w => w.toLowerCase() === word.toLowerCase())) words.push(word);
  draw();
}
$('#block').addEventListener('submit', e => { e.preventDefault(); block($('#word').value); $('#word').value = ''; });
$$('.hints button').forEach(b => b.addEventListener('click', () => block(b.dataset.word)));
draw();

// Install tabs, opened on the visitor's own system
const tabs = $$('[role=tab]');
function open(tab, focus) {
  tabs.forEach(t => { const on = t === tab; t.setAttribute('aria-selected', on); t.tabIndex = on ? 0 : -1; $('#' + t.getAttribute('aria-controls')).hidden = !on; });
  if (focus) tab.focus();
}
tabs.forEach((t, i) => {
  t.addEventListener('click', () => open(t));
  t.addEventListener('keydown', e => { const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (step) open(tabs[(i + step + tabs.length) % tabs.length], true); });
});
open($(/Mac/.test(navigator.userAgent) ? '#t-mac' : /Linux/.test(navigator.userAgent) && !/Android/.test(navigator.userAgent) ? '#t-lin' : '#t-win'));

const copy = $('#copy');
if (navigator.clipboard) {
  copy.hidden = false;
  copy.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('[role=tabpanel]:not([hidden]) code').textContent); copy.textContent = 'Copied'; }
    catch { copy.textContent = 'Select the text to copy it'; }
    setTimeout(() => { copy.textContent = 'Copy commands'; }, 2000);
  });
}
