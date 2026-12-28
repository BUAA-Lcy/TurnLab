"""Build a portable teaching archive from project material only. Exclude personal runs and external models."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = ("README.md", "Makefile", "Dockerfile", ".dockerignore", ".gitignore",
         "requirements.txt", "requirements-docs.txt", "start.py", "TurnLab_v3_实验课.html",
         ".github/workflows/check.yml")
FOLDERS = ("course", "docs", "examples", "turnlab", "tools", "tests", "practice", "infra")
EXTENSIONS = {".md", ".py", ".js", ".css", ".json", ".csv", ".html", ".sh", ".cu", ".svg"}


def pack(dest, include_phone=False, include_worksheet=False):
    paths = {ROOT / name for name in FILES}
    # Only the small, reproducible teaching model belongs in the distribution.
    paths.add(ROOT / 'examples/page_model/model.npz')
    if include_worksheet:
        for name in ('综合实验', '矩阵乘法', '旋转位置', '课前自测'):
            paths.add(ROOT / f'output/pdf/TurnLab_{name}学案.pdf')
    for folder in FOLDERS:
        paths.update(p for p in (ROOT / folder).rglob("*")
                     if p.is_file() and p.suffix in EXTENSIONS and not p.name.startswith("."))
    if any(not p.exists() or p.is_symlink() or not p.resolve().is_relative_to(ROOT) for p in paths):
        raise ValueError("check required files and symlinks")
    phone = ROOT.parent / "TurnLab_手机学习版.html"
    if include_phone and (not phone.is_file() or phone.is_symlink()):
        raise ValueError("build the phone edition before packaging")
    with ZipFile(dest, "x", compression=ZIP_DEFLATED, compresslevel=9) as z:
        if include_phone:
            z.write(phone, phone.name)
        for p in sorted(paths):
            z.write(p, "TurnLab_v3/" + p.relative_to(ROOT).as_posix())
    with ZipFile(dest) as z:
        if z.testzip() is not None:
            raise ValueError("archive CRC check failed")
    print(dest, len(paths) + int(include_phone), "files")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path, help="unused ZIP path, e.g. ../TurnLab_v3.zip")
    ap.add_argument("--phone", action="store_true", help="also include the standalone phone HTML")
    ap.add_argument("--worksheet", action="store_true", help="include all printable PDF worksheets")
    args = ap.parse_args()
    if args.out.suffix.lower() != ".zip":
        ap.error("choose a new .zip path")
    try:
        pack(args.out, args.phone, args.worksheet)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
