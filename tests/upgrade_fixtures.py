"""Installations as another release left them, built without that release's code.

An upgrade knows an older installation only by its manifest, so the tests install with this installer, change the
managed files as an earlier release's text would differ, and record that release in the manifest. Releases that are
in git history can also be run for real, through ``release_source``.
"""
import importlib.util
import io
import json
import subprocess
import zipfile

import test_install as helpers

I, BASE = helpers.I, helpers.BASE
SPEC = importlib.util.spec_from_file_location('upgrade_fixtures_module', BASE / 'scripts/upgrade.py')
U = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(U)

CONFIG = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': False, 'legacy_inherit': False}
OLDER_TEXT = b'\n<!-- text of an earlier release -->\n'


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


def as_release(root, version, schema=4, edit=None):
    """Age every managed file, then relabel the manifest as ``version``."""
    obj = read_manifest(root)
    for rel in obj['files']:
        path = I.safe(root, rel)
        path.write_bytes(path.read_bytes() + OLDER_TEXT)
        obj['files'][rel] = I.digest(path.read_bytes())
    write_manifest(root, obj)
    return relabel(root, version, schema, edit)


def install_as(root, version, config=None, roles=('all',), agents_md=False, schema=4, edit=None):
    """Install ``config`` and present the result as ``version`` and ``schema``."""
    config = dict(CONFIG if config is None else config)
    I.apply(root, I.plan(root, 'install', config, None, None, agents_md, list(roles)))
    return as_release(root, version, schema, edit)


def release_source(case, commit, folder):
    """The sources of a committed release, as its own installer ran them; skips ``case`` where git cannot supply them."""
    try:
        data = subprocess.check_output(['git', '-C', str(BASE), 'archive', '--format=zip', commit, '--', '.',
                                        ':(exclude)skills/taskmaster'], stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        case.skipTest('the release commits are not available in this checkout')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(folder)
    return folder
