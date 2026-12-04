"""Nxt G2 fillet test cases: fillet_cases.py's cases, curvature continuous.

Run with FreeCAD's command line:
    freecadcmd tests/g2_fillet_cases.py                  # build, check, save
    freecadcmd tests/g2_fillet_cases.py --pass record    # and record volumes

Each round is also checked for the curvature jump where it meets its
faces. Saves tests/models/g2_fillet_cases.FCStd; volumes go to
g2_fillet_cases.json.
"""

import runpy
import sys
from pathlib import Path

sys.argv.append("g2")
runpy.run_path(str(Path(__file__).with_name("fillet_cases.py")),
               run_name="__main__")
