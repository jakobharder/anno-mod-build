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
    nested = source / 'finished-child'
    (nested / 'data').mkdir(parents=True)
    nested_info = ('// Finished nested mod\n' + json.dumps({'Anno': 7, 'ModID': 'nested-child', 'Version': '1.0.0',
        'Category': {'English': 'Test'}, 'ModName': {'English': 'Nested Child'}})).encode()
    (nested / 'modinfo.jsonc').write_bytes(nested_info)
    payload = b'finished nested payload\x00\r\n'
    (nested / 'data/payload.bin').write_bytes(payload)
    env = {'RUNNER_TEMP': os.environ['RUNNER_TEMP'], 'ANNOMOD_MODS': str(source / '**/modinfo.{json,jsonc}'),
           'ANNOMOD_OUTPUT': str(root / 'out'), 'ANNOMOD_PACKAGE': 'true'}
    assert build_action.run_build(env) == 0
    stages = list((source / '.modcache').rglob('state.json'))
    assert stages, 'Expected persistent cache state'
    assert len(str(stages[0].parent / 'stage-000000000000000-0/output/modinfo.json')) > 260
    assert len(list((root / 'out').glob('*.zip'))) == 1, 'Nested mods must not be packaged separately'
    with zipfile.ZipFile(root / 'out/Long-Path-1.0.0.zip') as package:
        metadata = next(n for n in package.namelist() if n.endswith('/modinfo.json') and n.count('/') == 1)
        assert json.loads(package.read(metadata))['ModID'] == 'long-path-test'
        prefix = metadata.rsplit('/', 1)[0] + '/finished-child/'
        assert package.read(prefix + 'modinfo.jsonc') == nested_info
        assert package.read(prefix + 'data/payload.bin') == payload
    assert not (nested / '.modcache').exists(), 'Nested mods must be copied without building'
    print('Real Windows build and nested packaging passed with staging paths over 260 characters')
