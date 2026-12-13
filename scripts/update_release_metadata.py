#!/usr/bin/env python3
"""Update README.md, CHANGELOG.md and the Kodi repository catalog (addons.xml)
for the version declared in src/addon.xml.

Run by the Release workflow after publishing a release; safe to run locally.
Idempotent: running it twice for the same version changes nothing the second time.
"""
import hashlib
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "jimmiepsj/DeezerKodi"
BEGIN = "<!-- deezerkodi-release:begin -->"
END = "<!-- deezerkodi-release:end -->"


def addon_version_and_news():
    tree = ET.parse(ROOT / "src" / "addon.xml")
    root = tree.getroot()
    version = root.get("version")
    news = ""
    for el in root.iter("news"):
        news = (el.text or "").strip()
        break
    return version, news


def release_section(version):
    return (
        f"{BEGIN}\n"
        f"**Latest release: [v{version}](https://github.com/{REPO}/releases/tag/v{version})**\n\n"
        "### Automatic updates (recommended)\n\n"
        "Install the repository addon once and Kodi will update DeezerKodi "
        "automatically on every new release:\n\n"
        f"1. Download [`repository.jimmiepsj.deezerkodi-1.0.0.zip`]"
        f"(https://raw.githubusercontent.com/{REPO}/master/repository.jimmiepsj.deezerkodi/repository.jimmiepsj.deezerkodi-1.0.0.zip) "
        "(also attached to every release).\n"
        "2. In Kodi: Settings -> Add-ons -> Install from zip file -> select the downloaded zip.\n"
        "3. Then: Install from repository -> DeezerKodi Repository -> Music add-ons -> Deezer.\n\n"
        "### Manual install\n\n"
        f"Download [`plugin.audio.deezer-{version}.zip`]"
        f"(https://github.com/{REPO}/releases/download/v{version}/plugin.audio.deezer-{version}.zip) "
        "and install it via Settings -> Add-ons -> Install from zip file.\n"
        f"{END}"
    )


def update_readme(version):
    path = ROOT / "README.md"
    text = path.read_text(encoding="utf-8")
    section = release_section(version)
    if BEGIN in text and END in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), section, text, flags=re.S)
    else:
        # Replace the legacy Installation section (up to the next heading of
        # level <= 3 that is not part of it, or the Compatibility heading).
        pattern = re.compile(r"# Installation\n.*?(?=\n### Compatibility|\n# |\Z)", re.S)
        replacement = "# Installation\n\n" + section + "\n"
        if pattern.search(text):
            text = pattern.sub(replacement, text, count=1)
        else:
            text = text.rstrip() + "\n\n# Installation\n\n" + section + "\n"
    path.write_text(text, encoding="utf-8")


def update_changelog(version, news):
    path = ROOT / "CHANGELOG.md"
    text = path.read_text(encoding="utf-8") if path.exists() else "# Changelog\n"
    if re.search(rf"^## v{re.escape(version)}\b", text, flags=re.M):
        return
    bullets = []
    for line in news.splitlines():
        line = line.strip()
        if not line:
            continue
        # Keep only the entries for this version when they are prefixed.
        m = re.match(r"^-\s*(\d+\.\d+\.\d+):\s*(.*)$", line)
        if m:
            if m.group(1) == version:
                bullets.append("- " + m.group(2))
        elif not bullets:
            bullets.append(line if line.startswith("-") else "- " + line)
    if not bullets:
        bullets = [f"- Release v{version}"]
    entry = f"## v{version}\n\n" + "\n".join(bullets) + "\n\n"
    if text.startswith("# Changelog"):
        head, _, rest = text.partition("\n")
        text = head + "\n\n" + entry + rest.lstrip("\n")
    else:
        text = "# Changelog\n\n" + entry + text
    path.write_text(text, encoding="utf-8")


def update_catalog():
    """addons.xml contains the plugin and the repository addon itself."""
    parts = []
    for rel in ("src/addon.xml", "repository.jimmiepsj.deezerkodi/addon.xml"):
        xml = (ROOT / rel).read_text(encoding="utf-8").strip()
        xml = re.sub(r"^<\?xml[^>]*\?>\s*", "", xml)
        parts.append(xml)
    catalog = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' \
        + "\n".join(parts) + "\n</addons>\n"
    (ROOT / "addons.xml").write_text(catalog, encoding="utf-8")
    md5 = hashlib.md5(catalog.encode("utf-8")).hexdigest()
    (ROOT / "addons.xml.md5").write_text(f"{md5}  addons.xml\n", encoding="utf-8")


def main():
    version, news = addon_version_and_news()
    if len(sys.argv) > 1 and sys.argv[1] != version:
        print(f"warning: argument {sys.argv[1]} != addon.xml version {version}", file=sys.stderr)
    update_readme(version)
    update_changelog(version, news)
    update_catalog()
    print(f"metadata updated for v{version}")


if __name__ == "__main__":
    main()
