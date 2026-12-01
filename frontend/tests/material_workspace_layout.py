"""Shared browser assertions for the actual workspace, including first-draft/error states."""
import json
from playwright.sync_api import expect


def check_workspace(page, proof, name):
    workspace = page.locator('.material-workspace')
    if not workspace.count():
        return
    original = page.viewport_size
    sizes = [(1440, 900), (1366, 768)] if original['width'] > 900 else [(390, original['height'])]
    reports = []
    for width, height in sizes:
        page.set_viewport_size({'width': width, 'height': height})
        expect(workspace).to_be_visible()
        left = workspace.locator('.material-edit-side')
        right = workspace.locator('.material-preview-side')
        expect(left).to_be_visible(); expect(right).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), name
        measurements = page.evaluate('''() => ({height:innerHeight, scrollHeight:document.documentElement.scrollHeight,
            left:document.querySelector('.material-edit-side').getBoundingClientRect().height,
            right:document.querySelector('.material-preview-side').getBoundingClientRect().height})''')
        if width > 900:
            assert measurements['scrollHeight'] <= height, (name, width, measurements)
            assert abs(measurements['left'] - measurements['right']) <= 2, (name, measurements)
            for button in workspace.locator('.material-export-bar button').all():
                expect(button).to_be_in_viewport()
            textarea = workspace.get_by_label('告诉 AI 怎么改', exact=True)
            if textarea.count() and textarea.is_visible():
                box = textarea.bounding_box()
                assert box['y'] >= 0 and box['y'] + box['height'] <= height, (name, box)
                expect(workspace.get_by_role('button', name='发送', exact=True)).to_be_in_viewport()
        reports.append({'name': name, 'width': width, **measurements})
        page.screenshot(path=proof / f'{width}x{height}-{name}.png', full_page=True)
    report_path = proof / 'workspace-layout.json'
    previous = json.loads(report_path.read_text()) if report_path.exists() else []
    report_path.write_text(json.dumps(previous + reports, ensure_ascii=False, indent=2))
    page.set_viewport_size(original)
