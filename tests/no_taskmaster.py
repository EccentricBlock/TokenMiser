"""Import from every test module that runs the installer: it must never clone or install taskmaster or git-workflows.

The variables are inherited by installer subprocesses. tests/test_taskmaster_setup.py and
tests/test_git_workflow_setup.py leave one out for the runs that exercise its step, against fixture sources and a
temporary HOME.
"""
import os

os.environ['TOKENMISER_NO_TASKMASTER'] = '1'
os.environ['TOKENMISER_NO_GIT_WORKFLOW'] = '1'
