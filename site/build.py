"""Build the public TurnLab site without rewriting the offline editions."""

from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit


SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
OUTPUT = ROOT / "_site"


class Links(HTMLParser):
    """Check actual static URLs, leaving the readers' hash routes to their own routers."""

    def __init__(self, page, files):
        super().__init__()
        self.page = page
        self.files = files

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name not in ("href", "src") or not value:
                continue
            url = urlsplit(value)
            if url.scheme or url.netloc or not url.path:
                continue
            target = self.page.parent / unquote(url.path)
            if url.path.endswith("/"):
                target /= "index.html"
            if target not in self.files:
                raise ValueError(f"Missing site target in {self.page}: {value}")


def build(work):
    project = work / "TurnLab_v3"
    # build_guide writes its output inside the project. Run both builders in a copy.
    shutil.copytree(ROOT / project.name, project, ignore=shutil.ignore_patterns(
        ".venv*", "venv", "__pycache__", "runs", "models", "*.zip", "TurnLab_v3_实验课.html"
    ))
    # The #weights lesson already embeds the manual referenced by the Markdown source.
    design = project / "docs/architecture.md"
    design.write_text(design.read_text(encoding="utf-8").replace(
        "](权重与逐词元生成实验.md)", "](#weights)"
    ), encoding="utf-8")
    for script in ("build_guide.py", "build_phone.py"):
        subprocess.run([sys.executable, f"tools/{script}"], cwd=project, check=True)

    files = {Path(name): SITE / name for name in ("index.html", "style.css", "cover.svg")}
    files[Path("desktop/index.html")] = project / "TurnLab_v3_实验课.html"
    files[Path("mobile/index.html")] = work / "TurnLab_手机学习版.html"
    files[Path("book/index.html")] = project / "course/textbook.html"
    for topic in ("课前自测", "矩阵乘法", "旋转位置", "综合实验"):
        pdf = project / "output/pdf" / f"TurnLab_{topic}学案.pdf"
        files[Path("worksheets") / pdf.name] = pdf

    for page, source in files.items():
        if not source.stat().st_size:
            raise ValueError(f"Empty asset: {source}")
        if page.suffix == ".html":
            Links(page, files).feed(source.read_text(encoding="utf-8"))

    # Refuse to include unrelated files in the artifact or follow an output symlink.
    if OUTPUT.is_symlink():
        raise ValueError(f"Unexpected symlink: {OUTPUT}")
    for path in OUTPUT.rglob("*"):
        if path.is_symlink() or (not path.is_dir() and path.relative_to(OUTPUT) not in files):
            raise ValueError(f"Unexpected file in site output: {path}")
    for page, source in files.items():
        target = OUTPUT / page
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    print(f"Built {len(files)} files in {OUTPUT}")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        build(Path(tmp))
