#!/usr/bin/env python3
"""Checkout entry point. The standalone skill owns the canonical implementation."""
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    tools=Path(__file__).resolve().parents[1]/'skills'/'ruxiai'/'scripts'
    sys.path.insert(0, str(tools))
    if len(sys.argv)>1 and sys.argv[1] in ('serve','backup'):
        sys.path.insert(0,str(tools.parents[2]/'site03'))
        from host import main
        sys.exit(main(sys.argv[1:]))
    runpy.run_path(str(tools/'ruxiai.py'),run_name='__main__')
