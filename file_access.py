"""Bounded file operations performed on an already approved host."""
import base64
import hashlib
import os
from pathlib import Path
import re
import stat
import time
import uuid

CHUNK_SIZE = 256 * 1024
MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024


def file_name(value):
    if (not isinstance(value, str) or not value or len(value) > 180
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
            or value.endswith((' ', '.')) or value in ('.', '..')
            or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', value)):
        raise ValueError('Choose a valid Windows filename')
    return value


class FileAccess:
    def __init__(self, home=None):
        self.home = Path(home or Path.home()).resolve()
        self.uploads = {}
        self.finished = {}

    def cleanup(self, all_files=False):
        now = time.monotonic()
        for key, item in list(self.uploads.items()):
            if all_files or now - item['seen'] > 300:
                item['stream'].close()
                item['temp'].unlink(missing_ok=True)
                del self.uploads[key]
        self.finished = {key: item for key, item in self.finished.items()
                         if now - item['seen'] < 300}
        while len(self.finished) > 128:
            self.finished.pop(next(iter(self.finished)))

    def path(self, value):
        if not isinstance(value, str) or len(value) > 4096 or '\x00' in value:
            raise ValueError('Invalid path')
        path = Path(value)
        if not path.is_absolute() or value.startswith(('\\\\', '//', '\\\\?\\', '\\\\.\\')):
            raise ValueError('Choose a local drive or folder')
        if os.name == 'nt' and ':' in str(path)[2:]:
            raise ValueError('Alternate data streams are not supported')
        resolved = path.resolve(strict=True)
        if str(resolved).startswith(('\\\\', '//')):
            raise ValueError('Choose a local drive or folder')
        return resolved

    def execute(self, item):
        self.cleanup()
        action = item.get('action')
        if action == 'browse':
            return self.browse(item)
        if action == 'stat':
            path = self.path(item.get('path'))
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Choose a regular file')
            if info.st_size > MAX_FILE_SIZE:
                raise ValueError('Files can be up to 2 GB')
            return {'name': path.name, 'size': info.st_size, 'modified': str(info.st_mtime_ns)}
        if action == 'read':
            return self.read(item)
        if action == 'begin':
            return self.begin(item)
        if action == 'write':
            return self.write(item)
        if action == 'finish':
            return self.finish(item)
        if action == 'cancel':
            key = self.key(item)
            upload = self.uploads.pop(key, None)
            if upload:
                upload['stream'].close()
                upload['temp'].unlink(missing_ok=True)
            return {'cancelled': True}
        raise ValueError('Unknown file operation')

    def browse(self, item):
        requested = item.get('path', '')
        default = self.home / 'Downloads'
        path = self.path(requested) if requested else (default if default.is_dir() else self.home)
        if not path.is_dir():
            raise ValueError('Choose a folder')
        offset = item.get('offset', 0)
        if type(offset) is not int or not 0 <= offset <= 100000:
            raise ValueError('Invalid folder offset')
        entries = []
        count = 0
        with os.scandir(path) as iterator:
            for entry in iterator:
                if count < offset:
                    count += 1
                    continue
                if len(entries) >= 200:
                    break
                count += 1
                try:
                    info = entry.stat(follow_symlinks=False)
                    # Junctions and links need an explicit local path, not implicit traversal.
                    if entry.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
                        continue
                    directory = stat.S_ISDIR(info.st_mode)
                    if directory or stat.S_ISREG(info.st_mode):
                        entries.append({'name': entry.name, 'path': str(Path(entry.path)),
                                        'directory': directory, 'size': info.st_size})
                except OSError:
                    continue
            else:
                count = None
        entries.sort(key=lambda entry: (not entry['directory'], entry['name'].casefold()))
        roots = [str(self.home)]
        if os.name == 'nt':
            import ctypes
            drives = ctypes.windll.kernel32.GetLogicalDrives()
            roots += [chr(65 + n) + ':\\' for n in range(26) if drives & (1 << n)]
        else:
            roots.append('/')
        return {'path': str(path), 'parent': str(path.parent), 'roots': roots,
                'entries': entries, 'next': count}

    def read(self, item):
        path = self.path(item.get('path'))
        offset = item.get('offset')
        if type(offset) is not int or not 0 <= offset <= MAX_FILE_SIZE:
            raise ValueError('Invalid file offset')
        with path.open('rb') as source:
            info = os.fstat(source.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_size != item.get('size')
                    or str(info.st_mtime_ns) != item.get('modified')):
                raise ValueError('The file changed. Download it again')
            source.seek(offset)
            chunk = source.read(CHUNK_SIZE)
            if os.fstat(source.fileno()).st_mtime_ns != info.st_mtime_ns:
                raise ValueError('The file changed. Download it again')
        return {'data': base64.b64encode(chunk).decode('ascii'), 'offset': offset,
                'sha256': hashlib.sha256(chunk).hexdigest()}

    def key(self, item):
        key = item.get('transfer')
        if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{32}', key):
            raise ValueError('Invalid transfer')
        return key

    def begin(self, item):
        key = self.key(item)
        name = file_name(item.get('name'))
        directory = self.path(item.get('path'))
        size = item.get('size')
        if not directory.is_dir() or type(size) is not int or not 0 <= size <= MAX_FILE_SIZE:
            raise ValueError('Choose a folder and a file up to 2 GB')
        if key in self.finished:
            return self.finished[key]['result']
        if key in self.uploads:
            previous = self.uploads[key]
            if (previous['directory'], previous['name'], previous['size']) != (directory, name, size):
                raise ValueError('Transfer details changed')
            previous['seen'] = time.monotonic()
            return {'offset': previous['offset']}
        if len(self.uploads) >= 4:
            raise ValueError('Finish or cancel an existing transfer first')
        temp = directory / ('.elleson-' + uuid.uuid4().hex + '.part')
        stream = temp.open('x+b')
        self.uploads[key] = {'directory': directory, 'name': name, 'size': size,
                             'temp': temp, 'stream': stream, 'offset': 0,
                             'hash': hashlib.sha256(), 'seen': time.monotonic()}
        return {'offset': 0}

    def write(self, item):
        key = self.key(item)
        upload = self.uploads.get(key)
        if upload is None:
            raise ValueError('Transfer expired. Retry the file')
        data = base64.b64decode(item.get('data', ''), validate=True)
        offset = item.get('offset')
        if (not data or len(data) > CHUNK_SIZE or type(offset) is not int or offset < 0
                or offset + len(data) > upload['size']):
            raise ValueError('Invalid file chunk')
        stream = upload['stream']
        if offset < upload['offset']:
            stream.seek(offset)
            if stream.read(len(data)) != data:
                raise ValueError('Retried chunk does not match')
        elif offset == upload['offset']:
            stream.seek(offset)
            stream.write(data)
            stream.flush()
            upload['hash'].update(data)
            upload['offset'] += len(data)
        else:
            raise ValueError('Missing file chunk')
        upload['seen'] = time.monotonic()
        return {'offset': upload['offset']}

    def finish(self, item):
        key = self.key(item)
        if key in self.finished:
            return self.finished[key]['result']
        upload = self.uploads.get(key)
        if upload is None or upload['offset'] != upload['size']:
            raise ValueError('The file has not finished uploading')
        stream = upload['stream']
        if not stream.closed:
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
        name = Path(upload['name'])
        for index in range(1000):
            leaf = name.name if index == 0 else f'{name.stem} ({index}){name.suffix}'
            destination = upload['directory'] / leaf
            try:
                # Windows rename fails if the destination exists. POSIX link is also exclusive.
                if os.name == 'nt':
                    os.rename(upload['temp'], destination)
                else:
                    os.link(upload['temp'], destination)
                    upload['temp'].unlink()
                break
            except FileExistsError:
                continue
        else:
            raise ValueError('Too many files with the same name')
        result = {'complete': True, 'path': str(destination), 'name': destination.name,
                  'offset': upload['size'], 'sha256': upload['hash'].hexdigest()}
        self.finished[key] = {'result': result, 'seen': time.monotonic()}
        del self.uploads[key]
        return result
