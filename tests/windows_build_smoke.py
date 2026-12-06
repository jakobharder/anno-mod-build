"""Exercise the real pinned tools using a cache path exceeding MAX_PATH."""
import json
import os
from pathlib import Path
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import build_action

if sys.platform != 'win32':
    raise SystemExit('This integration check requires Windows')

with tempfile.TemporaryDirectory(prefix='annomod-long-path-') as directory:
    root = Path(directory)
    source = root / ('source-' + 'x' * 65) / ('nested-' + 'y' * 65)
    source.mkdir(parents=True)
    (source / 'modinfo.json').write_text(json.dumps({
        'Anno': 7, 'ModID': 'long-path-test', 'Version': '1.0.0',
        'Category': {'English': 'Test'},
        'ModName': {'English': 'Long Path'},
        'converter': [{'action': 'modinfo'}]}), encoding='utf-8')
    (source / 'README.md').write_text('## 1.0.0\n\nLong-path regression test.\n', encoding='utf-8')
    env = {'RUNNER_TEMP': os.environ['RUNNER_TEMP'], 'ANNOMOD_MODS': str(source / 'modinfo.json'),
           'ANNOMOD_OUTPUT': str(root / 'out'), 'ANNOMOD_PACKAGE': 'true'}
    assert build_action.run_build(env) == 0
    stages = list((source / '.modcache').rglob('state.json'))
    assert stages, 'Expected persistent cache state'
    assert len(str(stages[0].parent / 'stage-000000000000000-0/output/modinfo.json')) > 260
    with zipfile.ZipFile(root / 'out/Long-Path-1.0.0.zip') as package:
        metadata = next(n for n in package.namelist() if n.endswith('/modinfo.json'))
        assert json.loads(package.read(metadata))['ModID'] == 'long-path-test'
    print('Real Windows build and packaging passed with staging paths over 260 characters')
