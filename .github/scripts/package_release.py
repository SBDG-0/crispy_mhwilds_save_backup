"""Package tracked distribution files without local settings or development output."""
import argparse
import ast
import hashlib
import re
import subprocess
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, ZIP_DEFLATED

CONFIG = {'name': 'MHWilds-Save-Backup', 'roots': ['src', 'README.md', 'LICENSE'], 'mode': 'mhwilds'}
ROOT = Path(__file__).resolve().parents[2]


def project_version():
    mode = CONFIG['mode']
    if mode in ('external', 'junction'):
        package = 'ExternalFileManager' if mode == 'external' else 'JunctionManager'
        tree = ast.parse((ROOT / package / 'plugin.py').read_text(encoding='utf-8-sig'))
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'version')
        call = next(n for n in ast.walk(method) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'VersionInfo')
        return '.'.join(str(ast.literal_eval(a)) for a in call.args)
    if mode == 'kenshi':
        index = (ROOT / 'site/index.html').read_text(encoding='utf-8')
        return re.search(r'Kenshi_UI_Layout_Editor_([0-9.]+)\.html', index).group(1)
    if mode == 'mhwilds':
        command = (ROOT / '.resources/ps2exe_cmd.txt').read_text(encoding='utf-8-sig')
        return re.search(r'-version\s+"([0-9.]+)"', command).group(1)
    return None


def build(tag):
    version = project_version()
    if tag:
        if not re.fullmatch(r'v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){1,3}', tag):
            raise ValueError('Use a numeric version tag such as v1.2.3 or v1.2.3.4.')
        if version and tag[1:] != version:
            raise ValueError(f'Tag {tag} does not match project version {version}.')
    label = tag or ('v' + version if version else 'manual')
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode('utf-8').split('\0')
    payload = {}
    for name in filter(None, tracked):
        if not any(name == r or name.startswith(r + '/') for r in CONFIG['roots']):
            continue
        path = ROOT / name
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()):
            raise ValueError(f'Refusing linked package file: {name}')
        if any(p == '__pycache__' or p == 'backups' for p in PurePosixPath(name).parts) or name.endswith(('.pyc', '.log', '.bak')):
            continue
        data = path.read_bytes()
        target = name
        if CONFIG['mode'] == 'junction' and name.startswith('JunctionManager/'):
            target = 'plugins/' + name
            if name == 'JunctionManager/README.md':
                data = data.replace(b'(../README.md)', b'(../../README.md)')
        if name.endswith('.py'):
            ast.parse(data.decode('utf-8-sig'), filename=name)
        payload[target] = data
    for required in CONFIG['roots']:
        if not any(n == required or n.startswith(required + '/') for n in tracked):
            raise ValueError(f'Missing tracked distribution input: {required}')
    if CONFIG['mode'] == 'mhwilds':
        exe = ROOT / 'release-build/MHWilds Save Backup GUI.exe'
        if not exe.is_file():
            raise ValueError('Build the executable from src before packaging.')
        payload['dist/' + exe.name] = exe.read_bytes()
    if not payload:
        raise ValueError('Package is empty.')
    output = ROOT / 'release-artifacts'
    output.mkdir(exist_ok=True)
    archive_path = output / (CONFIG['name'] + '-' + label + '.zip')
    with ZipFile(archive_path, 'w', compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(payload.items()):
            archive.writestr(name, data)
    with ZipFile(archive_path) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != set(payload):
            raise ValueError('Archive verification failed.')
        for name, data in payload.items():
            if archive.read(name) != data:
                raise ValueError(f'Archive content mismatch: {name}')
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    (output / 'SHA256SUMS.txt').write_text(f'{digest}  {archive_path.name}\n', encoding='ascii')
    print(f'Verified {archive_path.name}: {len(payload)} files; SHA256 {digest}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', default='')
    parser.add_argument('--version-only', action='store_true')
    args = parser.parse_args()
    if args.version_only:
        print(project_version() or '')
    else:
        build(args.tag)
