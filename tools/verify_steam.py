#!/usr/bin/env python3
"""Validate the English Steam installation before staging a native build."""

import argparse
import hashlib
from pathlib import Path


def verify(source, manifest, config):
    source = Path(source).expanduser().resolve(strict=True)
    modules = {config['game']['executable']: config['game']['sha256']}
    modules.update((module['name'], module['sha256']) for module in config['modules']['aux'].values())
    for name, digest in modules.items():
        path = source / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Missing or unsupported Steam module: {name}')
    rows = manifest.read_text(encoding='utf-8').splitlines()
    for row in rows:
        size, name = row.split('\t', 1)
        path = source / name
        if not path.is_file():
            raise ValueError(f'Missing Steam game file: {name}')
        actual = path.stat().st_size
        if actual == 0 or (size != '*' and int(size) != actual):
            raise ValueError(f'Unexpected file size for {name} ({actual} bytes). Verify the game files in Steam.')
    return len(modules), len(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    try:
        import tomllib
        root = Path(__file__).resolve().parents[1]
        with (root / 'game.toml').open('rb') as profile:
            modules, count = verify(args.source, root / 'installer/steam-files.tsv', tomllib.load(profile))
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(f'Verified {modules} Steam modules and {count} resource files.')
