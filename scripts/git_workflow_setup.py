"""The git-workflows skill, installed by every install; install.py calls run() after its own work.

It comes from the skills/git-workflow submodule and is copied by skill_setup.py. Nothing in it is run: not its
scripts/install.sh, and no dependency is installed.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_spec = spec_from_file_location('tokenmiser_skill_setup', Path(__file__).with_name('skill_setup.py'))
shared = module_from_spec(_spec)
_spec.loader.exec_module(shared)

# The directory follows the name in the skill's frontmatter, which is not the submodule's.
SKILL = shared.Skill(label='Git workflow', name='git-workflow', product='git-workflows', folder='git-workflows',
                     record='.claude/tokenmiser-git-workflow.json', files=('SKILL.md', 'LICENSE'),
                     trees=('references', 'scripts', 'template', 'assets'), lost='the git-workflows skill was not installed')
DEST, RECORD = SKILL.dest, SKILL.record


def run(api, base, root, action, dry_run, layout):
    """Set up (action install), check or remove (uninstall).

    Return 'ok', 'drift' (check only) or 'incomplete'. Its own failures are reported, not raised: TokenMiser's
    installation has already been written when this runs.
    """
    try:
        raw, owned = SKILL.load_record(api, root)
        if action == 'check':
            status = SKILL.compare(api, base, root, raw, owned, True)
            SKILL.report_source(api, base)
            return status if (root / DEST / 'SKILL.md').is_file() else 'drift'
        if action == 'uninstall':
            if raw is not None:
                SKILL.remove(api, root, raw, owned, layout, dry_run)
            return 'ok'
        if SKILL.clone(api, base, dry_run):
            SKILL.pin_notice(api, base)
            return 'ok' if SKILL.copy(api, base, root, raw, owned, layout, dry_run) else 'incomplete'
        if dry_run:
            SKILL.say(api, f'the skill copy into {DEST} would follow the clone')
            return 'ok'
        return 'incomplete'
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        SKILL.say(api, f'ERROR: {exc}')
        return 'incomplete'
