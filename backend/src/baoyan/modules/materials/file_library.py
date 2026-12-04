"""Shared source-file normalization and owner-scoped metadata."""
from io import BytesIO
from pathlib import PurePosixPath

from PIL import Image, ImageOps
from pydantic import Field
from typing import Annotated, Literal
from uuid import UUID, uuid4
from pydantic import StringConstraints

from .schemas import Input

FileCategory = Literal['award_certificate', 'transcript', 'language_score', 'resume', 'other']
FILE_CATEGORIES = {'award_certificate': '获奖证书', 'transcript': '成绩与排名', 'language_score': '语言成绩', 'resume': '简历', 'other': '其他'}
IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif', 'heic', 'heif'}
MAX_IMAGE_INPUT = 40 * 1024 * 1024


class FileEdit(Input):
    category: FileCategory | None = None
    folder_id: UUID | None = None
    filename: str | None = Field(None, min_length=1, max_length=160)


FolderName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class FolderWrite(Input):
    name: FolderName


class FolderCreate(FolderWrite):
    request_id: UUID = Field(default_factory=uuid4)


class FolderRead(Input):
    id: UUID
    name: str
    kind: Literal['system', 'custom']
    system_key: Literal['documents', 'award_certificate', 'transcript', 'language_score', 'resume', 'other'] | None = None
    sort_order: int
    created_at: str
    file_count: int = 0
    item_count: int = 0


def auto_category(name, current_resume=False):
    if current_resume or any(x in name.lower() for x in ('简历', 'resume', 'cv.')):
        return 'resume'
    if any(x in name for x in ('成绩单', '排名', '绩点')):
        return 'transcript'
    if any(x in name.lower() for x in ('雅思', '托福', '六级', '四级', 'ielts', 'toefl', 'cet')):
        return 'language_score'
    if any(x in name for x in ('证书', '奖状', '获奖')):
        return 'award_certificate'
    return 'other'


def normalize(name, data):
    extension = PurePosixPath(name).suffix.lower().lstrip('.')
    if extension not in IMAGE_EXTENSIONS:
        return name, data, None, None
    if len(data) > MAX_IMAGE_INPUT:
        raise ValueError('FILE_TOO_LARGE')
    if extension in ('heic', 'heif'):
        from pillow_heif import register_heif_opener
        register_heif_opener()
    with Image.open(BytesIO(data)) as source:
        if source.width * source.height > 60_000_000 or max(source.size) > 30000:
            raise ValueError('IMAGE_SIZE_OR_FORMAT')
        with ImageOps.exif_transpose(source) as oriented:
            oriented.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
            image = oriented.convert('RGB')
            try:
                output = BytesIO()
                # No EXIF or other identity/location metadata is retained.
                image.save(output, 'JPEG', quality=88, optimize=True)
                return str(PurePosixPath(name).with_suffix('.jpg')), output.getvalue(), image.width, image.height
            finally:
                image.close()


def thumbnail(data):
    with Image.open(BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert('RGB')
    try:
        image.thumbnail((360, 360), Image.Resampling.LANCZOS)
        output = BytesIO(); image.save(output, 'JPEG', quality=80)
        return output.getvalue()
    finally:
        image.close()
