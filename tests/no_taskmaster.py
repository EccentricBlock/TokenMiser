"""Import from every test module that runs the installer: it must never clone or install taskmaster.

The variable is inherited by installer subprocesses. tests/test_taskmaster_setup.py removes it for the runs that
exercise the step, against fixture sources and a temporary HOME.
"""
import os

os.environ['TOKENMISER_NO_TASKMASTER'] = '1'
