"""Batch-only workbook location audit; never exposes unrelated workbook rows."""
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .importer import normalize, safe_file


def verify_locations(root: Path, rows):
    requested = defaultdict(dict)
    errors, warnings, checked = [], [], 0
    mentors = {r['id']: r for r in rows['mentors']}
    for review in rows['reviews']:
        locations = review.get('source_locations') or [review.get('source_locator', {})]
        for location in locations:
            url = location.get('url', '')
            if url.startswith('attachments/'):
                relative = url
            elif url.startswith('https://github.com/lovely-car/CAR/blob/'):
                relative = 'attachments/' + unquote(urlsplit(url).path.rsplit('/', 1)[-1])
            else:
                continue
            if not isinstance(location.get('row'), int) or location['row'] < 1 or not location.get('sheet'):
                errors.append({'code': 'WORKBOOK_LOCATION_INVALID', 'mentor_id': review['mentor_id']})
                continue
            key = (relative, location['sheet'])
            requested[key].setdefault(location['row'], []).append(review)
    for (relative, sheet), positions in requested.items():
        try:
            file = safe_file(root, relative)
            if file.suffix.lower() == '.xlsx':
                from openpyxl import load_workbook
                book = load_workbook(file, read_only=True, data_only=True)
                try:
                    tab = book[sheet]
                    values = {i: row for i, row in enumerate(tab.iter_rows(max_row=max(positions), values_only=True), 1)
                              if i in positions or i <= 2}
                finally:
                    book.close()
            elif file.suffix.lower() == '.xls':
                import xlrd
                book = xlrd.open_workbook(file)
                try:
                    tab = book.sheet_by_name(sheet)
                    values = {i: tab.row_values(i-1) for i in set(positions) | {1, 2} if i <= tab.nrows}
                finally:
                    book.release_resources()
            else:
                raise ValueError('Unsupported workbook')
            headers = next((v for i, v in sorted(values.items()) if i <= 2 and any(str(x) in {'姓名', '教师名'} for x in v)), None)
            if not headers:
                raise ValueError('No identity headers')
            name_index = next(i for i, x in enumerate(headers) if x in {'姓名', '教师名'})
            school_index = next(i for i, x in enumerate(headers) if x == '学校')
            for number, reviews in positions.items():
                value = values.get(number, ())
                for review in reviews:
                    mid = review['mentor_id']
                    if mid not in mentors:
                        errors.append({'code': 'WORKBOOK_ORPHAN', 'mentor_id': mid})
                        continue
                    if len(value) <= max(name_index, school_index):
                        errors.append({'code': 'WORKBOOK_ROW_MISSING', 'file': relative, 'sheet': sheet, 'row': number})
                        continue
                    if (normalize(value[name_index]) != normalize(mentors[mid]['name']) or
                            normalize(value[school_index]) != normalize(mentors[mid]['institution'])):
                        errors.append({'code': 'WORKBOOK_IDENTITY_MISMATCH', 'mentor_id': mid, 'file': relative, 'sheet': sheet, 'row': number})
                        continue
                    checked += 1
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            errors.append({'code': 'WORKBOOK_INVALID', 'file': relative, 'sheet': sheet, 'message': str(exc)})
    return {'checked_locations': checked, 'errors': errors, 'warnings': warnings,
            'status': 'passed' if not errors else 'failed'}
