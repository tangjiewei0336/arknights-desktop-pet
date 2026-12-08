"""Publish repository references alongside the Markdown in docs/."""
from pathlib import Path
import posixpath
import re
from shutil import copyfile
from urllib.parse import quote

from mkdocs.structure.files import File


ROOT = Path(__file__).resolve().parents[1]
EXTRA_PAGES = {
    "REFERENCES.md": "REFERENCES.md",
    "THIRD_PARTY.md": "THIRD_PARTY.md",
    "output/pdf/桌宠使用说明.pdf": "manual/desktop-pet-guide.pdf",
}
RELATIVE_LINK = re.compile(r"(?<=\]\()[^\s)]+(?=\))")


def on_files(files, config):
    for source, target in EXTRA_PAGES.items():
        files.append(File.generated(config, target, content=(ROOT / source).read_bytes()))


def on_post_build(config):
    copyfile(ROOT / "packaging/docs_search.js", Path(config.site_dir) / "search/worker.js")


def on_page_markdown(markdown, page, config, **kwargs):
    uri = page.file.src_uri
    docs_dir = Path(config.docs_dir).resolve()
    original = ROOT / uri if uri in EXTRA_PAGES else docs_dir / uri

    def rewrite(link):
        target, fragment, anchor = link[0].partition("#")
        if not target or ":" in target or target.startswith("/"):
            return link[0]
        path = (original.parent / target).resolve()
        if path.is_relative_to(docs_dir):
            relative = posixpath.relpath(path.relative_to(docs_dir).as_posix(), posixpath.dirname(uri) or ".")
            return relative + fragment + anchor
        if not path.is_relative_to(ROOT) or not path.exists():
            return link[0]
        source = path.relative_to(ROOT).as_posix()
        if source in EXTRA_PAGES:
            relative = posixpath.relpath(EXTRA_PAGES[source], posixpath.dirname(uri) or ".")
            return relative + fragment + anchor
        if source == "README.md" and not fragment:
            return config.repo_url
        kind = "tree" if path.is_dir() else "blob"
        return f"{config.repo_url}/{kind}/main/{quote(source)}{fragment}{quote(anchor)}"

    return RELATIVE_LINK.sub(rewrite, markdown)
