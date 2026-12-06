"""Install pinned tools, build mods and check the output for the composite action."""
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import fetch_build_tools as fetch


def run_build(env):
    groups = [(name, env.get(key, ''), template) for name, key, template in (
        ('normal mods', 'ANNOMOD_MODS', '{name}-{version}.zip'),
        ('shared mods', 'ANNOMOD_SHARED', '{id}.zip')) if env.get(key, '').strip()]
    if not groups:
        if Path('mods').is_dir() or Path('shared').is_dir():
            groups = [('normal mods', 'mods/**/modinfo.json', '{name}-{version}.zip'),
                      ('shared mods', 'shared/**/modinfo.json', '{id}.zip')]
        else:
            groups = [('normal mods', '**/modinfo.json', '{name}-{version}.zip')]
    package = (env.get('ANNOMOD_PACKAGE') or 'false').strip().lower()
    if package not in ('true', 'false'):
        raise ValueError('The package input must be true or false, not a filename template')
    version = env.get('ANNOMOD_VERSION') or json.loads(
        (Path(__file__).resolve().parents[1] / 'tools.lock.json').read_text(encoding='utf-8'))['version']
    fetch.release_version(version)
    directory = (Path(env['RUNNER_TEMP']) / 'annomod-tools' / version).resolve()
    manifest = fetch.install(version, directory)
    if env.get('GITHUB_PATH'):
        with open(env['GITHUB_PATH'], 'a', encoding='utf-8') as stream:
            stream.write(str(directory) + '\n')
    if env.get('GITHUB_OUTPUT'):
        with open(env['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
            stream.write('path=' + str(directory) + '\nversion=' + manifest['version'] + '\n')
    binary = directory / ('annomod.exe' if sys.platform == 'win32' else 'annomod')
    selections = []
    owners = {}
    output = env.get('ANNOMOD_OUTPUT') or 'out'
    # Keep native glob handling, but package only outermost mod roots here.
    # Check both groups before starting either build.
    for name, pattern, template in groups:
        result = subprocess.run([str(binary), 'build', '--allow-empty', '--list-inputs',
                                 '--', pattern], capture_output=True, text=True, check=False)
        if result.returncode:
            print(f'Discovering {name} failed:\n{result.stderr}', file=sys.stderr)
            return result.returncode
        paths = json.loads(result.stdout)
        if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
            raise ValueError('Invalid native input discovery result')
        roots = {path: Path(path).resolve().parent for path in paths}
        paths = [path for path in paths
                 if not any(parent != roots[path] and parent in roots[path].parents for parent in roots.values())]
        for path in paths:
            root = Path(path).resolve().parent
            if root in owners and owners[root] != name:
                raise ValueError(f'Mod selected as both normal and shared: {root}')
            owners[root] = name
        selections.append((name, paths, template))
    for name, paths, template in selections:
        if not paths:
            print(f'No {name} matched; skipping', flush=True)
            continue
        print(f'::group::Build {name}', flush=True)
        command = [str(binary), 'build', '--output', output]
        if package == 'true':
            command += ['--package', template]
        # Pass the resolved paths literally, never as shell code or CLI options.
        try:
            code = subprocess.run(command + ['--', *paths], check=False).returncode
        finally:
            print('::endgroup::', flush=True)
        if code:
            return code
    if any(paths for _, paths, _ in selections):
        print('::group::Check built mods', flush=True)
        try:
            return subprocess.run([str(binary), 'check', '--', output], check=False).returncode
        finally:
            print('::endgroup::', flush=True)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(run_build(os.environ))
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        raise SystemExit(f'annomod build action: {error}')
