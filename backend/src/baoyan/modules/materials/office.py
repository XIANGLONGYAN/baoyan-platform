"""One bounded LibreOffice worker per process, with a private persistent PDF cache."""
import hashlib
import logging
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
from threading import BoundedSemaphore
from xml.sax.saxutils import escape

SLOTS = BoundedSemaphore(1)
QUEUE_SECONDS = 90
CONVERT_SECONDS = 60
CACHE_BYTES = 200 * 1024 * 1024
LOG = logging.getLogger(__name__)


class OfficeError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code, self.status = code, 503


def convert(command, environment):
    # soffice may launch a child binary. A timeout must release the entire conversion,
    # otherwise a later request could run concurrently with the orphaned child.
    process = subprocess.Popen(command, env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=os.name == 'posix')
    try:
        process.communicate(timeout=CONVERT_SECONDS)
    except subprocess.TimeoutExpired:
        if os.name == 'posix':
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            process.kill()
        process.communicate()
        raise
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command)


def fontconfig(directory, font_cache=None):
    config = ['<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd"><fontconfig>']
    # Put the writable volume cache first, before system-config cachedirs. Reuse it
    # across conversions; only the LibreOffice profile and config XML must be private.
    font_cache = font_cache or directory / 'font-cache'
    font_cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    config.append('<cachedir>' + escape(str(font_cache)) + '</cachedir>')
    if Path('/etc/fonts/fonts.conf').is_file():
        config.append('<include ignore_missing="yes">/etc/fonts/fonts.conf</include>')
    for path in os.environ.get('BAOYAN_FONT_DIRS', '').split(os.pathsep):
        if path and Path(path).is_dir():
            config.append('<dir>' + escape(str(Path(path).resolve())) + '</dir>')
    for name in ('微软雅黑', 'Microsoft YaHei', '等线', 'DengXian', 'Arial', 'Calibri', '宋体', 'SimSun', 'Times New Roman'):
        families = ['Noto Serif CJK SC', 'Noto Sans CJK SC'] if name in ('宋体', 'SimSun', 'Times New Roman') else ['Noto Sans CJK SC']
        config.append('<alias><family>' + name + '</family><prefer>' + ''.join('<family>' + f + '</family>' for f in families) + '</prefer></alias>')
    target = directory / 'fonts.conf'
    target.write_text(''.join(config) + '</fontconfig>', encoding='utf-8')
    return target


def pdf_cache(raw, extension, key, data_root):
    """key identifies template bytes, content and photo; raw ZIP timestamps do not affect hits."""
    cache = Path(data_root) / 'office-cache'
    if cache.is_symlink():
        raise OfficeError('OFFICE_UNAVAILABLE')
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    digest = hashlib.sha256(key).hexdigest()
    target = cache / (digest + '.pdf')
    if not SLOTS.acquire(timeout=QUEUE_SECONDS):
        raise OfficeError('OFFICE_BUSY')
    try:
        if target.is_symlink():
            raise OfficeError('OFFICE_UNAVAILABLE')
        if target.is_file():
            return target.read_bytes()
        binary = os.environ.get('BAOYAN_SOFFICE', 'soffice')
        if not shutil.which(binary):
            raise OfficeError('OFFICE_UNAVAILABLE')
        with tempfile.TemporaryDirectory(prefix='conversion-', dir=cache) as temporary:
            work = Path(temporary)
            source = work / ('document.' + extension)
            source.write_bytes(raw)
            shared_cache = Path(os.environ.get('XDG_CACHE_HOME', ''))
            font_cache = shared_cache / 'fontconfig' if shared_cache.is_absolute() else cache / 'font-cache'
            # The service runs with ProtectHome, so LibreOffice gets this conversion's directory as its home too.
            environment = {**os.environ, 'FONTCONFIG_FILE': str(fontconfig(work, font_cache)),
                           'TMPDIR': str(work), 'TMP': str(work), 'TEMP': str(work), 'HOME': str(work)}
            try:
                convert([binary, '-env:UserInstallation=' + (work / 'profile').as_uri(),
                         '--headless', '--convert-to', 'pdf', '--outdir', str(work), str(source)], environment)
            except FileNotFoundError:
                raise OfficeError('OFFICE_UNAVAILABLE') from None
            except (subprocess.SubprocessError, OSError) as error:
                LOG.warning('LibreOffice conversion failed (%s, timeout=%ss)', type(error).__name__, CONVERT_SECONDS)
                raise OfficeError('OFFICE_CONVERSION_FAILED') from None
            try:
                result = source.with_suffix('.pdf').read_bytes()
                if not result.startswith(b'%PDF-'):
                    raise ValueError('not a PDF')
            except (OSError, ValueError):
                LOG.warning('LibreOffice conversion did not produce a PDF')
                raise OfficeError('OFFICE_CONVERSION_FAILED') from None
            staged = work / 'cached.pdf'
            staged.write_bytes(result)
            staged.replace(target)
        files = sorted(cache.glob('*.pdf'), key=lambda path: path.stat().st_mtime)
        size = sum(path.stat().st_size for path in files)
        for path in files:
            if size <= CACHE_BYTES:
                break
            size -= path.stat().st_size
            path.unlink()
        return result
    finally:
        SLOTS.release()
