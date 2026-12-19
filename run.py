"""Direct launcher: python3 run.py COMMAND --root PROJECT."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from clearproject.cli import main

if __name__ == '__main__':
    raise SystemExit(main())
