"""Validated, read-only packaged templates. Invalid entries never prevent startup."""
import logging
import os
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

LOG = logging.getLogger(__name__)
LEGACY = {'classic', 'modern', 'ppt-classic', 'ppt-modern'}
TAGS = {'单栏', '双栏', '带照片', '学术', '英文', '简约', '彩色', '深色'}
FILES = {'resume_docx': ('template.docx', 'sample.docx'), 'resume_latex': ('latex.zip',), 'ppt': ('template.pptx',)}


class License(BaseModel):
    name: str = Field(min_length=1)
    source: str = ''
    file: str = ''


class TemplateMeta(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[a-z0-9]+(-[a-z0-9]+){1,5}$')
    kind: Literal['resume_docx', 'resume_latex', 'ppt']
    name: str = Field(min_length=1, max_length=12)
    language: Literal['zh', 'en']
    tags: list[str]
    photo: bool
    order: int
    pages: int = Field(ge=1, le=7)
    license: License

    @model_validator(mode='after')
    def contract(self):
        prefix = {'resume_docx': 'resume-', 'resume_latex': 'latex-', 'ppt': 'ppt-'}[self.kind]
        if self.id in LEGACY or not self.id.startswith(prefix) or set(self.tags) - TAGS:
            raise ValueError('invalid template id or tags')
        return self


class Entry:
    def __init__(self, meta, directory):
        self.meta, self.directory = meta, directory

    def file(self, name):
        path = self.directory / name
        if path.is_symlink() or not path.is_file() or path.resolve().parent != self.directory:
            raise ValueError('TEMPLATE_NOT_FOUND')
        return path

    @property
    def download_name(self):
        return {'resume_docx': 'sample.docx', 'resume_latex': 'latex.zip', 'ppt': 'template.pptx'}[self.meta.kind]


def scan(root):
    entries = {}
    for path in sorted(Path(root).glob('*/meta.json')):
        if path.parent.name.startswith('_'):
            continue
        try:
            if path.is_symlink() or path.parent.is_symlink():
                raise ValueError('symlink template')
            meta = TemplateMeta.model_validate_json(path.read_text(encoding='utf-8'))
            if meta.id != path.parent.name or meta.id in entries:
                raise ValueError('duplicate or mismatched id')
            entry = Entry(meta, path.parent.resolve())
            for name in (*FILES[meta.kind], 'thumbnail.png', *(f'preview-{n}.png' for n in range(1, meta.pages + 1))):
                entry.file(name)
            if meta.kind == 'resume_latex':
                with zipfile.ZipFile(entry.file('latex.zip')) as archive:
                    if not meta.license.file or meta.license.file not in archive.namelist():
                        raise ValueError('missing LaTeX license')
            entries[meta.id] = entry
        except (ValueError, OSError, zipfile.BadZipFile) as error:
            LOG.warning('Skipping invalid template %s: %s', path.parent.name, error)
    return dict(sorted(entries.items(), key=lambda item: (item[1].meta.order, item[0])))


@lru_cache(maxsize=8)
def _registry(root):
    return scan(root)


def registry():
    return _registry(str(Path(os.environ.get('BAOYAN_TEMPLATE_ROOT', Path(__file__).parent)).resolve()))


def get(identifier, kind=None):
    entry = registry().get(identifier)
    if entry is None or kind is not None and entry.meta.kind != kind:
        raise ValueError('TEMPLATE_NOT_FOUND')
    return entry


def validate_resume(value):
    if value not in ('classic', 'modern'):
        get(value, 'resume_docx')
    return value


def validate_ppt(value):
    if value not in ('ppt-classic', 'ppt-modern'):
        get(value, 'ppt')
    return value
