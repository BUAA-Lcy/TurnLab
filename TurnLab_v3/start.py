"""Local convenience launcher. Does not install packages or download models."""
import argparse
from datetime import datetime
from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import sys
import webbrowser


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("Please use Python 3.11 or 3.12.")
    os.chdir(Path(__file__).resolve().parent)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--open",action="store_true",help="open the finished local report")
    p.add_argument("--no-http",action="store_true",help="skip the loopback HTTP measurement")
    p.add_argument("--doctor",action="store_true",help="only check environment availability")
    view=p.add_mutually_exclusive_group()
    view.add_argument("--study", action="store_true", help="open the offline course without running experiments")
    view.add_argument("--reading", action="store_true", help="open the textbook and lab crosswalk")
    a=p.parse_args()
    if a.study or a.reading:
        if a.doctor or a.open or a.no_http:
            p.error("--study and --reading cannot be combined with report options")
        guide=Path("TurnLab_v3_实验课.html").resolve()
        if not guide.exists():
            p.error("rebuild the course with python tools/build_guide.py")
        print(guide)
        webbrowser.open(guide.as_uri()+("#reading" if a.reading else ""))
        return
    lite=find_spec("numpy") is None
    print("Python",sys.version.split()[0],"| NumPy",("not found" if lite else "present"))
    print("Optional commands:",", ".join(k for k in ["docker","nvidia-smi","vllm","make"]
                                       if shutil.which(k)) or "none")
    print("Full course: TurnLab_v3_实验课.html")
    if a.doctor:
        return
    if lite:
        print("Lite mode. To add the numerical labs, install requirements.txt in a venv.")
    from turnlab.__main__ import make_report
    folder=Path("runs")/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    make_report(folder,lite=lite,no_http=a.no_http)
    report=(folder/"report.html").resolve()
    print("Report:",report)
    if a.open:
        webbrowser.open(report.as_uri())


if __name__ == "__main__":
    main()

