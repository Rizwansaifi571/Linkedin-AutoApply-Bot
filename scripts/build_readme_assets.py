'''
Renders the README pictures in assets/ from scripts/readme_visuals.html.

Only needed when that page changes. The bot itself does not use it. Setup, in any virtual environment:
    python -m pip install playwright
    python -m playwright install chromium
Then:
    python scripts/build_readme_assets.py
'''
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / 'scripts' / 'readme_visuals.html').as_uri()


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()

        def shoot(width: int, scale: float, names: dict[str, str]) -> None:
            page = browser.new_page(viewport={'width': width, 'height': 900}, device_scale_factor=scale)
            page.goto(PAGE)
            page.evaluate('document.fonts.ready.then(() => 1)')
            for element, name in names.items():
                target = ROOT / 'assets' / f'{name}.png'
                page.locator(f'#{element}').screenshot(path=target, omit_background=True)
                print(f'{target.name}: {target.stat().st_size // 1024} KB')

        shoot(1200, 1.6, {'hero': 'hero', 'features': 'features', 'steps': 'steps'})
        shoot(440, 2, {'hero': 'hero-phone', 'features': 'features-phone', 'steps': 'steps-phone'})
        shoot(1280, 2, {'btn-start': 'button-start', 'btn-watch': 'button-watch'})
        shoot(1280, 1, {'poster': 'demo-poster', 'social': 'social-preview'})
        browser.close()


if __name__ == '__main__':
    main()
