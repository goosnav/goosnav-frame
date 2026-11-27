"""Browser acceptance: BASE_URL SOURCE_FOLDER OUTPUT_FOLDER SCREENSHOT_DIR.

SOURCE_FOLDER must contain at least one image. Chooser UI is stubbed; folder
inspection, uploads, preview rendering and exports use the real server.
Run with: uv run --no-project --with playwright python app/tests/e2e_workflows.py ...
"""
import json
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

base, source, output, screenshots = sys.argv[1:]
source, output, screenshots = Path(source), Path(output), Path(screenshots)
screenshots.mkdir(parents=True, exist_ok=True)
photo = next(p for p in source.iterdir() if p.suffix.lower() in ('.png', '.jpg'))
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(base)
    expect(page.locator('h1')).to_contain_text('Goosnav Frame')
    expect(page.locator('#singleMedia')).to_be_visible()
    expect(page.locator('#batchBox')).not_to_be_visible()
    page.set_input_files('#file', str(photo))
    expect(page.locator('#status')).to_contain_text('Uploaded', timeout=30000)
    for look in ('web216', 'crt', 'handheld', 'zine', 'ps1'):
        page.locator('[data-path="media_fx.mode"]').select_option(look)
        page.wait_for_timeout(400)
        page.wait_for_function("() => document.querySelector('#busy').hidden && document.querySelector('#preview').naturalWidth === 1080")
    page.screenshot(path=str(screenshots / 'single.png'))
    page.locator('#exportBtn').click()
    expect(page.locator('#status')).to_contain_text('Exported', timeout=30000)
    expect(page.locator('#exports a[download]').first).to_have_attribute('download', re.compile(r'.*\.png'))
    with page.expect_download() as download:
        page.locator('#exports a[download]').first.click()
    download.value.save_as(str(screenshots / 'export.png'))
    page.locator('#folderMode').click()
    expect(page.locator('#batchBox')).to_be_visible()
    expect(page.locator('#singleExport')).not_to_be_visible()
    page.route('**/api/choose-path', lambda route: route.fulfill(json={'path': str(source)}))
    page.locator('#chooseFolder').click()
    expect(page.locator('#folderSummary')).to_contain_text('Preview:', timeout=30000)
    page.unroute('**/api/choose-path')
    page.locator('#batchOutput').fill(str(output))
    page.locator('#captionMode').select_option('random')
    assert page.locator('#batchExport').evaluate("el => !!(el.compareDocumentPosition(document.querySelector('#f-media')) & Node.DOCUMENT_POSITION_PRECEDING)")
    downloads = []
    page.on('download', lambda d: downloads.append(d))
    page.locator('#batchBtn').click()
    count = sum(p.suffix.lower() in ('.png', '.jpg', '.mp4') for p in source.iterdir())
    expect(page.locator('#batchStatus')).to_contain_text(f'{count} / {count} exported', timeout=60000)
    expect(page.locator('#batchSavedTo')).to_contain_text(str(output))
    assert not downloads
    assert page.locator('#batchResults a').count() == 0
    assert list(output.glob('goosnav_frame_*/*.png'))
    if any(p.suffix == '.mp4' for p in source.iterdir()):
        assert list(output.glob('goosnav_frame_*/*.mp4'))
    page.locator('#batchOutput').fill('')
    page.locator('#batchBtn').click()
    expect(page.locator('#batchSavedTo')).to_contain_text(str(source) + '/goosnav_frame_', timeout=60000)
    expect(page.locator('#batchStatus')).to_contain_text(f'{count} / {count} exported', timeout=60000)
    runs = list(source.glob('goosnav_frame_*'))
    assert runs and any(len(list(run.glob('*.png'))) + len(list(run.glob('*.mp4'))) == count for run in runs)
    assert not downloads
    page.screenshot(path=str(screenshots / 'batch.png'))
    page.set_viewport_size({'width': 900, 'height': 760})
    page.screenshot(path=str(screenshots / 'laptop.png'))
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    page.locator('#removeFolder').click()
    page.locator('#productsBox summary').click()
    for name in ('The Goosnav Dilemma', 'Goosnav Zine X'):
        page.locator('#productGrid').get_by_role('button', name=name, exact=True).click()
    expect(page.locator('#batchSelection li')).to_have_count(2)
    page.locator('#quantityMode').select_option('count')
    page.locator('#postCount').fill('4')
    page.locator('#captionOptions summary').click()
    page.locator('#captionUpload').set_input_files([
        {'name': title + '.txt', 'mimeType': 'text/plain', 'buffer': title.encode()}
        for title in ('First headline', 'Second headline')])
    expect(page.locator('#captionList li')).to_have_count(2)
    page.locator('#batchOutput').fill(str(output))
    page.locator('[data-path="export.format"]').select_option('png')
    expect(page.locator('[data-path="music.mode"]')).to_be_hidden()
    page.locator('#batchBtn').click()
    expect(page.locator('#batchStatus')).to_have_text('4 / 4 exported', timeout=60000)
    run = Path(page.locator('#batchSavedTo').inner_text().removeprefix('Saved to '))
    rows = json.loads(next(run.glob('batch-*.json')).read_text())['results']
    assert len({(r['source'], r['caption']) for r in rows}) == 4
    assert len(list(run.glob('*.png'))) == 4
    page.locator('[data-path="export.format"]').select_option('mp4')
    page.locator('[data-path="export.duration"]').fill('1.5')
    page.locator('[data-path="music.mode"]').select_option('track')
    song = next((Path(__file__).resolve().parents[1] / 'library/music').glob('*.mp3'))
    page.locator('#audioFile').set_input_files(song)
    expect(page.locator('#trackSelect')).to_have_value(re.compile('^audio-'))
    page.locator('#postCount').fill('1')
    page.locator('#batchBtn').click()
    expect(page.locator('#batchStatus')).to_have_text('1 / 1 exported', timeout=60000)
    run = Path(page.locator('#batchSavedTo').inner_text().removeprefix('Saved to '))
    assert len(list(run.glob('*.mp4'))) == 1
    assert not downloads
    assert not errors, errors
    browser.close()
print('PASS: workflow modes, five looks, PNG download, folder selection, mixed batch, laptop width; no JavaScript errors')
