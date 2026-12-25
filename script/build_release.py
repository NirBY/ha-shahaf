"""Build the Marketplace asset from the committed integration, without local files."""

import json
import subprocess
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "shahaf"


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args], cwd=ROOT)


def main() -> None:
    """Use the same revision for the store metadata and every file in the ZIP."""
    revision = git("rev-parse", "HEAD").decode().strip()
    store = json.loads(git("show", f"{revision}:hacs.json"))
    if store.get("zip_release") is not True or store.get("filename") != f"{DOMAIN}.zip":
        raise ValueError("Expected a shahaf.zip release in hacs.json")

    data = git("archive", "--format=zip", f"{revision}:custom_components/{DOMAIN}")
    with ZipFile(BytesIO(data)) as archive:
        if bad_file := archive.testzip():
            raise ValueError(f"Corrupt ZIP member {bad_file}")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest["domain"] != DOMAIN or manifest["name"] != store["name"]:
            raise ValueError("Unexpected integration domain or Marketplace name")
        for filename in ("__init__.py", "config_flow.py", "translations/he.json", "brand/icon.png"):
            archive.getinfo(filename)

    output = ROOT / "dist" / store["filename"]
    output.parent.mkdir(exist_ok=True)
    output.write_bytes(data)
    print(f"Built {output.name} for v{manifest['version']} from {revision}")


if __name__ == "__main__":
    main()
