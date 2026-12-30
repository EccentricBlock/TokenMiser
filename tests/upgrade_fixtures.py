"""Installations that carry another release's manifest.

Releases without a renderer snapshot cannot be installed by their own code, so the tests render the
files with a snapshot renderer and then relabel the ownership manifest. The manifest path checks
files against that manifest only, which is exactly what these installations need to exercise.
"""
import importlib.util
import json

import test_install as helpers

I, BASE = helpers.I, helpers.BASE
SPEC = importlib.util.spec_from_file_location('upgrade_fixtures_module', BASE / 'scripts/upgrade.py')
U = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(U)

CONFIG = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': False, 'legacy_inherit': False}


def write_manifest(root, obj):
    (root / I.STATE).write_text(json.dumps(obj, indent=2, sort_keys=True) + '\n')


def read_manifest(root):
    return json.loads((root / I.STATE).read_bytes())


def relabel(root, version, schema=4, edit=None):
    """Present the installed manifest as ``version`` with the manifest shape of ``schema``."""
    obj = read_manifest(root)
    obj['version'] = version
    if schema == 4:
        obj['release_id'] = version
    else:
        obj['schema'] = schema
        del obj['release_id']
        if obj['agents_md'] is None:
            del obj['agents_md']
    if edit is not None:
        edit(obj)
    write_manifest(root, obj)
    return obj


def install_as(root, version, config=None, roles=('all',), agents_md=False, schema=4, renderer='1.5.7.5', edit=None):
    """Install with a snapshot renderer, then present the manifest as ``version`` and ``schema``."""
    config = dict(CONFIG if config is None else config)
    with U.renderer(BASE, renderer) as old:
        old.apply(root, old.plan(root, 'install', config, None, None, agents_md, list(roles)))
    return relabel(root, version, schema, edit)
