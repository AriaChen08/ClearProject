"""Atomic local metadata and content-addressed, immutable review history."""
import contextlib
import errno
import hashlib
import json
import os
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from .cli import DEFAULT_IGNORE, files, is_redirect, load, safe_path

MAX_TEXT = 1024 * 1024
MAX_FILES = 20000
_locks = {}
_guard = threading.Lock()


class Conflict(ValueError):
    """The caller's view is stale; no mutation should be attempted."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def atomic(path, data, *, before_replace=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.write-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if before_replace:
            before_replace(Path(name))
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def json_write(path, data):
    atomic(path, (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode())


def json_read(path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


@contextlib.contextmanager
def locked(root):
    # The project must already exist. Metadata locks never lock external editors.
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError('项目目录不存在')
    meta = root / '.clearproject'
    if is_redirect(meta):
        raise ValueError('管理目录不能是符号链接')
    meta.mkdir(exist_ok=True)
    with _guard:
        lock = _locks.setdefault(str(root), threading.RLock())
    with lock:
        path = meta / 'write.lock'
        if is_redirect(path):
            raise ValueError('写锁不能经过链接')
        with path.open('a+b') as handle:
            with file_lock(handle):
                yield


@contextlib.contextmanager
def file_lock(handle):
    if os.name == 'nt':
        import msvcrt
        # Lock the first byte, even in an empty file. Its offset never changes.
        handle.seek(0)
        deadline = time.monotonic() + 125
        while True:
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise Conflict('另一个操作仍在写入，请稍后刷新') from exc
                time.sleep(.05)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def fingerprint(data):
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def text_bytes(data):
    if len(data) > MAX_TEXT or b'\x00' in data:
        return None
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def scan(root):
    config = load(root)
    result = {}
    paths = files(root, DEFAULT_IGNORE + config['ignore'])
    if len(paths) > MAX_FILES:
        raise ValueError('扫描超过 20000 个文件；请在项目配置中忽略依赖和构建目录')
    for path in paths:
        safe_path(root, path.relative_to(root).as_posix())
        before = path.stat()
        h = hashlib.sha256()
        small = bytearray()
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(chunk)
                if len(small) <= MAX_TEXT:
                    small.extend(chunk[:MAX_TEXT + 1 - len(small)])
        after = path.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
            raise Conflict('扫描时文件正在修改，请保存后刷新：' + str(path.relative_to(root)))
        content = text_bytes(bytes(small)) if after.st_size <= MAX_TEXT else None
        result[path.relative_to(root).as_posix()] = {'hash': h.hexdigest(), 'size': after.st_size,
                                                   'text': content, 'text_available': content is not None}
    return config, result


def hashes(records):
    return {p: value['hash'] for p, value in records.items()}


def change_set(before, after):
    return {'added': sorted(after.keys() - before.keys()),
            'modified': sorted(p for p in before.keys() & after.keys() if before[p] != after[p]),
            'deleted': sorted(before.keys() - after.keys())}


def changed(changes):
    return any(changes.values())


def store_snapshot(root, config, records, actor, note, **metadata):
    meta = root / '.clearproject' / 'history'
    entries = {}
    for path, info in records.items():
        item = {k: info[k] for k in ('hash', 'size', 'text_available')}
        if info['text_available']:
            blob = meta / 'objects' / info['hash']
            if not blob.exists():
                atomic(blob, info['text'].encode('utf-8'))
            item['blob'] = info['hash']
        entries[path] = item
    snapshot = {'id': uuid.uuid4().hex, 'at': now(), 'actor': actor, 'note': note,
                'config': config, 'files': entries, **metadata}
    json_write(meta / 'revisions' / (snapshot['id'] + '.json'), snapshot)
    return snapshot


def read_snapshot(root, ref):
    if not isinstance(ref, str) or len(ref) != 32 or any(x not in '0123456789abcdef' for x in ref):
        raise ValueError('无效的历史引用')
    path = root / '.clearproject/history/revisions' / (ref + '.json')
    if not path.exists():
        raise ValueError('历史引用不存在')
    return json_read(path)


def snapshot_text(root, info):
    if info is None:
        return ''
    ref = info.get('blob')
    if not ref:
        return None
    if len(ref) != 64 or any(x not in '0123456789abcdef' for x in ref):
        raise ValueError('内容历史损坏')
    data = (root / '.clearproject/history/objects' / ref).read_bytes()
    if hashlib.sha256(data).hexdigest() != info['hash']:
        raise ValueError('内容历史校验失败')
    return data.decode('utf-8')
