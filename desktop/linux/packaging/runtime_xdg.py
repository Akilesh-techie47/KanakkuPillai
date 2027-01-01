"""Linux test package uses a distinct private XDG data directory."""
import os
from pathlib import Path
if os.name != 'posix':
    raise RuntimeError('Native Linux test runtime required')
base = Path(os.environ.get('XDG_DATA_HOME') or (Path.home() / '.local' / 'share'))
if not base.is_absolute():
    raise RuntimeError('XDG_DATA_HOME must be absolute')
os.umask(0o077)
os.environ['APPDATA'] = str(base)
os.environ['LOCALAPPDATA'] = str(base)
