'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Draws the README graphics (hero, features, pipeline, charts) in a dark and a light
version. Every number in the charts is read from the source code, so run this again
after a change to keep them true:

    python scripts/build_readme_assets.py

Needs only the Python standard library.
'''

import ast
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'assets'

THEMES = {
    'dark': dict(bg='#0B1220', surface='#111A2E', text='#E6EAF2', muted='#94A3B8', line='#24314D',
                 teal='#14B8A6', violet='#8B5CF6', amber='#F59E0B', teal_ink='#2DD4BF', violet_ink='#A78BFA', on='#0B1220'),
    'light': dict(bg='#FFFFFF', surface='#F4F6FB', text='#0F172A', muted='#475569', line='#D8DEEA',
                  teal='#14B8A6', violet='#8B5CF6', amber='#F59E0B', teal_ink='#0F766E', violet_ink='#6D28D9', on='#FFFFFF'),
}

# 24x24 line icons.
ICONS = {
    'search': '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    'filter': '<path d="M4 5h16l-6.3 7.5V19l-3.4-2v-4.5z"/>',
    'answer': '<path d="M5 4h14v12H10l-5 4z"/><path d="m9 10 2 2 4-4"/>',
    'spark': '<path d="M12 3v5M12 16v5M3 12h5M16 12h5M6 6l3 3M15 15l3 3M18 6l-3 3M9 15l-3 3"/>',
    'lock': '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    'people': '<circle cx="9" cy="8.5" r="3.5"/><path d="M2.5 20c.6-3.7 3.2-5.5 6.5-5.5s5.9 1.8 6.5 5.5M16 5.3a3.5 3.5 0 0 1 0 6.4M18.5 15c1.7.9 2.7 2.6 3 5"/>',
    'eye': '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    'send': '<path d="M21 3 10 14M21 3l-7 18-4-7-7-4 18-7Z"/>',
    'list': '<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>',
}


def icon(name: str, x: float, y: float, size: float, colour: str) -> str:
    '''One line icon with its top left corner at x, y.'''
    return (f'<g transform="translate({x} {y}) scale({size / 24})" fill="none" stroke="{colour}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')


def label(x: float, y: float, words: str, size: int, colour: str, weight: int = 400, anchor: str = 'start') -> str:
    '''One line of text.'''
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{colour}" text-anchor="{anchor}">{escape(words)}</text>'


def card(x: float, y: float, w: float, h: float, t: dict, extra: str = '') -> str:
    '''A rounded surface.'''
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{t["surface"]}" stroke="{t["line"]}" stroke-width="1.5" {extra}/>'


def page(w: int, h: int, title: str, desc: str, body: str, css: str, t: dict) -> str:
    '''A complete SVG. Movement is only added when the reader allows it, so the still picture is complete.'''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d" font-family="'Segoe UI', system-ui, sans-serif">
<title id="t">{escape(title)}</title>
<desc id="d">{escape(desc)}</desc>
<style>@media (prefers-reduced-motion: no-preference) {{ {css} }}</style>
<rect width="{w}" height="{h}" rx="14" fill="{t['bg']}"/>
{body}
</svg>
'''


def hero(t: dict) -> str:
    '''Name, pitch, and one job card that travels through filter, form and review.'''
    ink, muted = t['text'], t['muted']
    b = [label(40, 96, 'LinkedIn Auto Apply Bot', 58, ink, 700),
         label(40, 146, 'Easy Apply, done by your own rules.', 32, muted),
         f'<path d="M150 236H690" stroke="{t["line"]}" stroke-width="3" stroke-dasharray="2 10" stroke-linecap="round"/>']
    for i, (name, ic) in enumerate((('Filter', 'filter'), ('Form', 'answer'), ('Review', 'eye'))):
        x = 30 + i * 270
        b.append(card(x, 290, 240, 230, t))
        b.append(f'<rect class="on on{i}" x="{x}" y="290" width="240" height="230" rx="14" fill="none" stroke="{t["teal"]}" stroke-width="3" opacity="{1 if i == 2 else 0}"/>')
        b.append(icon(ic, x + 22, 310, 30, t['teal_ink']) + label(x + 64, 335, name, 28, ink, 600))
    # filter: one job passes, one is crossed out
    b.append(label(52, 396, 'Python Dev', 26, ink) + f'<path d="m222 387 7 7 13-14" fill="none" stroke="{t["teal_ink"]}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>')
    b.append(label(52, 452, 'Senior Dev', 26, muted) + f'<path d="M50 444H186" stroke="{muted}" stroke-width="2.5"/>'
             f'<path d="m224 437 14 14m0-14-14 14" stroke="{muted}" stroke-width="4" stroke-linecap="round"/>')
    # form: three answers
    for n, width in enumerate((150, 176, 116)):
        y = 368 + n * 48
        b.append(f'<rect x="322" y="{y}" width="196" height="34" rx="8" fill="{t["bg"]}" stroke="{t["line"]}" stroke-width="1.5"/>'
                 f'<rect class="fill f{n}" x="331" y="{y + 11}" width="{width}" height="12" rx="6" fill="{t["violet"]}"/>')
    # review: a page with a tick
    b.append(f'<rect x="592" y="368" width="106" height="128" rx="10" fill="{t["bg"]}" stroke="{t["line"]}" stroke-width="1.5"/>'
             f'<path d="M608 394h74M608 418h74M608 442h46" stroke="{muted}" stroke-width="6" stroke-linecap="round" opacity=".55"/>'
             f'<g class="tick"><circle cx="738" cy="432" r="28" fill="{t["teal"]}"/><path d="m725 433 9 9 17-19" fill="none" stroke="{t["on"]}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></g>')
    # the travelling job card, at rest over Review
    b.append(f'<g class="job"><rect x="600" y="198" width="180" height="76" rx="14" fill="{t["surface"]}" stroke="{t["teal"]}" stroke-width="2.5"/>'
             f'<rect x="616" y="216" width="40" height="40" rx="10" fill="{t["violet"]}"/><path d="M627 231h18v13h-18zM632 231v-4h8v4" fill="none" stroke="#fff" stroke-width="2.5" stroke-linejoin="round"/>'
             f'<path d="M670 228h92M670 246h58" stroke="{muted}" stroke-width="7" stroke-linecap="round"/></g>')
    css = '''
.job { animation: go 9s cubic-bezier(.6,0,.3,1) infinite; }
@keyframes go { 0% { transform: translateX(-660px); opacity: 0 } 6% { opacity: 1 } 10%,28% { transform: translateX(-540px) } 38%,58% { transform: translateX(-270px) } 68%,94% { transform: none; opacity: 1 } 100% { transform: none; opacity: 0 } }
.on { animation: a0 9s infinite; } .on1 { animation-name: a1 } .on2 { animation-name: a2 }
@keyframes a0 { 0%,8% { opacity: 0 } 12%,28% { opacity: 1 } 34%,100% { opacity: 0 } }
@keyframes a1 { 0%,35% { opacity: 0 } 40%,58% { opacity: 1 } 64%,100% { opacity: 0 } }
@keyframes a2 { 0%,65% { opacity: 0 } 70%,94% { opacity: 1 } 100% { opacity: 0 } }
.fill { transform-origin: 331px 0; animation: f0 9s infinite; } .f1 { animation-name: f1 } .f2 { animation-name: f2 }
@keyframes f0 { 0%,39% { transform: scaleX(0) } 45%,96% { transform: none } 100% { transform: scaleX(0) } }
@keyframes f1 { 0%,44% { transform: scaleX(0) } 50%,96% { transform: none } 100% { transform: scaleX(0) } }
@keyframes f2 { 0%,49% { transform: scaleX(0) } 55%,96% { transform: none } 100% { transform: scaleX(0) } }
.tick { transform-origin: 738px 432px; animation: tick 9s infinite; }
@keyframes tick { 0%,72% { transform: scale(0) } 77% { transform: scale(1.15) } 80%,96% { transform: none } 100% { transform: scale(0) } }'''
    return page(840, 550, 'LinkedIn Auto Apply Bot', 'Easy Apply, done by your own rules. A job card moves through three steps: filter, form and review.', '\n'.join(b), css, t)


def features(t: dict) -> str:
    '''Six cards, two in a row.'''
    items = [('search', 'Precise search', ('Title, place, level,', 'type and date.')),
             ('filter', 'Smart filters', ('Skips the titles and', 'words you ban.')),
             ('answer', 'Answer bank', ('Answer once.', 'Reused on every form.')),
             ('spark', 'Optional AI', ('Cloud or local,', 'and off by default.')),
             ('lock', 'Runs locally', ('Your settings stay', 'on your computer.')),
             ('people', 'Hiring team contact', ('Connect, then follow up', 'after applying.'))]
    b = []
    for i, (ic, title, lines) in enumerate(items):
        x, y = 24 + (i % 2) * 404, 24 + (i // 2) * 204
        colour = 'teal' if i % 2 == (i // 2) % 2 else 'violet'
        b.append(f'<g class="c" style="animation-delay:{i * .12:.2f}s">' + card(x, y, 388, 184, t) +
                 f'<rect x="{x + 22}" y="{y + 24}" width="52" height="52" rx="14" fill="{t[colour]}" fill-opacity=".16"/>' + icon(ic, x + 34, y + 36, 28, t[colour + '_ink']) +
                 label(x + 90, y + 60, title, 30, t['text'], 600) + label(x + 24, y + 118, lines[0], 27, t['muted']) + label(x + 24, y + 154, lines[1], 27, t['muted']) + '</g>')
    css = '.c { animation: rise .7s cubic-bezier(.2,.7,.2,1) backwards; } @keyframes rise { from { opacity: 0; transform: translateY(16px) } }'
    return page(840, 640, 'Features', ' '.join(f'{title}: {" ".join(lines)}' for _, title, lines in items), '\n'.join(b), css, t)


def pipeline(t: dict) -> str:
    '''The six steps as a snake: three to the right, then three back to the left.'''
    steps = [('search', 'Search', ('Your titles', 'and filters')), ('filter', 'Filter', ('Bad fits', 'are skipped')), ('answer', 'Answer', ('Bank, then AI,', 'then you')),
             ('eye', 'Review', ('Pause here in', 'terminal runs')), ('send', 'Submit', ('Or stop first', 'for a dry run')), ('list', 'History', ('Saved to CSV', 'on your PC'))]
    spots = [(30, 40), (300, 40), (570, 40), (570, 330), (300, 330), (30, 330)]
    path = 'M150 86H690V376H150'
    b = [f'<path d="{path}" fill="none" stroke="{t["line"]}" stroke-width="4"/>']
    for i, ((x, y), (ic, title, lines)) in enumerate(zip(spots, steps)):
        b.append(card(x, y, 240, 214, t) + f'<circle cx="{x + 120}" cy="{y + 46}" r="34" fill="{t["bg"]}" stroke="{t["line"]}" stroke-width="2"/>'
                 f'<circle class="r r{i}" cx="{x + 120}" cy="{y + 46}" r="34" fill="none" stroke="{t["teal"]}" stroke-width="3"/>' + icon(ic, x + 105, y + 31, 30, t['teal_ink']) +
                 label(x + 120, y + 118, f'{i + 1}. {title}', 29, t['text'], 600, 'middle') + label(x + 120, y + 156, lines[0], 26, t['muted'], 400, 'middle') + label(x + 120, y + 188, lines[1], 26, t['muted'], 400, 'middle'))
    # arrows in the gaps
    for x, y, turn in ((285, 86, 0), (555, 86, 0), (690, 292, 90), (555, 376, 180), (285, 376, 180)):
        b.append(f'<path transform="translate({x} {y}) rotate({turn})" d="m-6-9 10 9-10 9" fill="none" stroke="{t["muted"]}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>')
    # the answer bank loop
    b.append(card(30, 574, 780, 92, t) + icon('answer', 54, 604, 32, t['violet_ink']) +
             label(104, 612, 'A question it has not seen?', 27, t['text'], 600) + label(104, 646, 'Saved for you. Answer it once, and it is reused.', 26, t['muted']))
    b.append(f'<circle class="dot" cx="0" cy="0" r="9" fill="{t["violet"]}" stroke="{t["bg"]}" stroke-width="3" opacity="0"/>')
    rings = ''.join(f'.r{i} {{ animation-delay: {-10 + d * 10:.2f}s }}' for i, d in enumerate((0, .197, .394, .606, .803, .97)))
    css = f'''.dot {{ offset-path: path("{path}"); animation: run 10s linear infinite; }} @keyframes run {{ 0% {{ offset-distance: 0%; opacity: 1 }} 97% {{ offset-distance: 100%; opacity: 1 }} 100% {{ offset-distance: 100%; opacity: 0 }} }}
.r {{ animation: ring 10s infinite; }} @keyframes ring {{ 0%,4% {{ opacity: 1 }} 14%,94% {{ opacity: .25 }} 100% {{ opacity: 1 }} }} {rings}'''
    return page(840, 690, 'How it works', 'Search, filter, answer, review, submit, history. ' + ' '.join(f'{s[1]}: {" ".join(s[2])}.' for s in steps) +
                ' A question that is not in the answer bank is saved for you to answer once.', '\n'.join(b), css, t)


# ---- charts: numbers read from the code ----

# What you do once, and the function in the code that does each step for every job.
YOUR_STEPS = ['Open the panel', 'Add your profile', 'Set search and filters', 'Press start']
BOT_STEPS = [('Check the title', 'unwanted_card'), ('Open the job', 'get_new_card_details'), ('Read the description', 'get_job_description'),
             ('Check your filters', 'find_bad_word'), ('Answer the questions', 'answer_questions'), ('Attach the resume', 'upload_resume'),
             ('Confirm it was sent', 'application_was_submitted'), ('Save it to history', 'submitted_jobs')]


def check_bot_steps() -> None:
    '''Stop when a step in the picture no longer exists in the bot.'''
    tree = ast.parse((ROOT / 'runAiBot.py').read_text(encoding='utf-8'))
    names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    missing = [name for _, name in BOT_STEPS if name not in names]
    if missing:
        raise SystemExit(f'runAiBot.py no longer has {missing}. Update BOT_STEPS.')


def count_lines(*patterns: str) -> int:
    '''Lines that are not empty.'''
    files = {path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()}
    return sum(1 for path in files for line in path.read_text(encoding='utf-8').splitlines() if line.strip())


def providers() -> list[str]:
    '''The choices of the "AI provider" setting.'''
    source = (ROOT / 'config_schema.py').read_text(encoding='utf-8')
    found = re.search(r'"ai_provider".*?options=\[(.*?)\]', source, re.S)
    names = {'openai': 'OpenAI', 'gemini': 'Gemini', 'deepseek': 'DeepSeek'}
    return [names.get(key, key) for key in re.findall(r'"(\w+)"', found.group(1))]


def charts(t: dict) -> str:
    '''Steps, code size and AI providers in one panel.'''
    ink, muted = t['text'], t['muted']
    b = [card(24, 24, 792, 430, t), label(52, 74, 'Who does what', 31, ink, 600)]
    for x, colour, count, heading, steps in ((52, 'violet', len(YOUR_STEPS), 'steps for you, once', YOUR_STEPS), (420, 'teal', len(BOT_STEPS), 'for the bot, every job', [s for s, _ in BOT_STEPS])):
        b.append(label(x, 142, str(count), 60, t[colour + '_ink'], 700) + label(x + 46, 140, heading, 26, muted))
        for n, step in enumerate(steps):
            y = 184 + n * 34
            b.append(f'<g class="s" style="animation-delay:{.3 + n * .12:.2f}s"><circle cx="{x + 9}" cy="{y - 8}" r="7" fill="{t[colour]}"/>' + label(x + 28, y, step, 25, ink) + '</g>')

    rows = sorted([('Python, app', count_lines('*.py', 'modules/**/*.py', 'config/*.py')), ('Python, tests', count_lines('tests/**/*.py')),
                   ('HTML, CSS, JS', count_lines('templates/*.html', 'static/*.css')), ('Launch scripts', count_lines('*.bat', '*.sh', '*.command'))], key=lambda r: -r[1])
    b += [card(24, 474, 792, 290, t), label(52, 524, 'Lines of code by language', 31, ink, 600)]
    for n, (name, value) in enumerate(rows):
        y, width = 556 + n * 48, max(4, 410 * value / rows[0][1])
        b.append(label(52, y + 22, name, 26, ink) + f'<path class="b" style="animation-delay:{n * .1:.1f}s" d="M250 {y}h{width - 4:.1f}a4 4 0 0 1 4 4v20a4 4 0 0 1-4 4h-{width - 4:.1f}z" fill="{t["teal"]}"/>' +
                 label(250 + width + 14, y + 23, f'{value:,}', 26, muted, 600))

    names = providers()
    b += [card(24, 784, 792, 220, t), label(52, 834, 'AI providers, all optional', 31, ink, 600)]
    x = 52
    for name in names:
        width = 48 + len(name) * 16
        b.append(f'<rect x="{x}" y="858" width="{width}" height="52" rx="14" fill="{t["violet"]}" fill-opacity=".16"/>' + label(x + width / 2, 893, name, 27, ink, 600, 'middle'))
        x += width + 14
    b.append(label(52, 948, 'Or a local server that works like OpenAI, such as', 25, muted) + label(52, 980, 'Ollama or LM Studio.', 25, muted))
    b.append(label(420, 1042, 'Counted from this repository. Empty lines are left out.', 24, muted, 400, 'middle'))
    css = '''.b { transform-origin: 250px 0; animation: grow .9s cubic-bezier(.2,.7,.2,1) backwards; } @keyframes grow { from { transform: scaleX(0) } }
.s { animation: show .5s ease-out backwards; } @keyframes show { from { opacity: 0; transform: translateX(-10px) } }'''
    desc = (f'You do {len(YOUR_STEPS)} steps once: {", ".join(YOUR_STEPS)}. The bot does {len(BOT_STEPS)} steps for every job: {", ".join(s for s, _ in BOT_STEPS)}. '
            f'Lines of code: {", ".join(f"{n} {v:,}" for n, v in rows)}. AI providers: {", ".join(names)}, or a local server that works like OpenAI.')
    return page(840, 1070, 'The project in numbers', desc, '\n'.join(b), css, t)


def main() -> None:
    '''Write all eight files.'''
    check_bot_steps()
    for name, draw in (('hero', hero), ('features', features), ('pipeline', pipeline), ('charts', charts)):
        for theme, colours in THEMES.items():
            path = OUT / f'{name}-{theme}.svg'
            path.write_text(draw(colours), encoding='utf-8', newline='\n')
            print(f'{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.1f} KB')


if __name__ == '__main__':
    main()
