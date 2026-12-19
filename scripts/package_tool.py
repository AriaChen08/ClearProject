"""Build a software-only archive, excluding coursework and private project state."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOP = ('README.md', 'README.en.md', 'LICENSE', 'pyproject.toml', 'run.py', 'Start-Windows.cmd', 'Start-macOS.command', '.gitignore')
DIRECTORIES = ('src', 'skill', 'tests', 'examples')
CI = '.github/workflows/test.yml' if (ROOT / '.github/workflows/test.yml').is_file() else '.github/test.yml'
EXTRA = (CI, 'docs/protocol.md', 'scripts/package_tool.py', 'scripts/validate_cases.py', 'scripts/demo_maintenance.py')


def selected_files():
    for name in TOP + EXTRA:
        yield ROOT / name
    for folder in DIRECTORIES:
        for path in sorted((ROOT / folder).rglob('*')):
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix == '.pyc' or path.name.startswith('~$'):
                continue
            if any(part in ('__pycache__', '.git', '.venv', 'node_modules') for part in path.parts):
                continue
            if any(part.endswith('.egg-info') for part in path.parts):
                continue
            yield path


def main():
    output = ROOT / 'output'
    output.mkdir(exist_ok=True)
    target = output / 'ClearProject工具包.zip'
    # Build in a private temporary path, publish only after extracted tests pass.
    with tempfile.TemporaryDirectory(prefix='clearproject-package-') as temp:
        candidate = Path(temp) / 'tool.zip'
        with zipfile.ZipFile(candidate, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in selected_files():
                archive.write(path, Path('ClearProject') / path.relative_to(ROOT))
        unpack = Path(temp) / 'unpack'
        with zipfile.ZipFile(candidate) as archive:
            assert archive.testzip() is None
            assert not any('/assets/course/' in n or n.endswith('.docx') or n.startswith('ClearProject/coursework/') for n in archive.namelist())
            archive.extractall(unpack)
        source = unpack / 'ClearProject'
        env = dict(os.environ, PYTHONPATH=str(source / 'src'))
        subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'], cwd=source, env=env, check=True)
        subprocess.run([sys.executable, 'scripts/validate_cases.py'], cwd=source, env=env, check=True)
        data = candidate.read_bytes()
        # Same final filename on each delivery, without partial archives.
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=output, prefix='.tool-', delete=False) as stream:
            staged = Path(stream.name)
            stream.write(data)
        try:
            os.replace(staged, target)
        finally:
            staged.unlink(missing_ok=True)
    print('软件工具包：', target, '字节：', target.stat().st_size)


if __name__ == '__main__':
    main()
