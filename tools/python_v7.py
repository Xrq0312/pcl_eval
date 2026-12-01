"""Run research tools with this installation's explicit Windows DLL directory."""
import os,runpy,sys
from pathlib import Path
_dll = os.add_dll_directory(str(Path(sys.executable).parent/'Library/bin')) if os.name=='nt' else None
script=sys.argv.pop(1)
sys.path.insert(0,str(Path(script).resolve().parent))
runpy.run_path(script,run_name='__main__')
