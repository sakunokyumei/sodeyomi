"""Verify package contents and exercise installed distributions outside the checkout."""
import json
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path
from subprocess import run

root = Path(__file__).resolve().parents[1]
version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
for path in ("sdk/package.json", "sdk/package-lock.json"):
    assert json.loads((root / path).read_text())["version"] == version
assert version in (root / "sodeyomi/director.py").read_text(encoding="utf8")
assert version in (root / "sodeyomi/demo.html").read_text(encoding="utf8")
manifest = set()
for line in (root / "MANIFEST.in").read_text().splitlines():
    for pattern in line.split()[1:]:
        manifest.update(p.relative_to(root).as_posix() for p in root.glob(pattern))
package = {p.relative_to(root).as_posix() for p in (root / "sodeyomi").glob("*.py")}
package.update(p for p in manifest if p.startswith("sodeyomi/"))
sources = manifest | package | {"README.md", "LICENSE", "MANIFEST.in", "pyproject.toml"}


def check(members, expected):
    if members.keys() != expected:
        raise ValueError(sorted(members.keys() ^ expected))
    for name, data in members.items():
        if data.replace(b"\r\n", b"\n") != (root / name).read_bytes().replace(b"\r\n", b"\n"):
            raise ValueError(f"source mismatch in {name}")


wheel = root / "dist" / f"sodeyomi-{version}-py3-none-any.whl"
sdist = root / "dist" / f"sodeyomi-{version}.tar.gz"
with zipfile.ZipFile(wheel) as z:
    check({n: z.read(n) for n in z.namelist() if n.startswith("sodeyomi/")}, package)
with tarfile.open(sdist) as z:
    members = {}
    for entry in z:
        name = entry.name.partition("/")[2]
        if entry.isfile() and not name.startswith("sodeyomi.egg-info/") and name not in ("PKG-INFO", "setup.cfg"):
            members[name] = z.extractfile(entry).read()
    check(members, sources)
for dist in (wheel, sdist):
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [sys.executable, "-I", "-m", "pip", "install", "--no-deps", "--target", tmp]
        if "--offline" in sys.argv:
            cmd.append("--no-build-isolation")
        run([*cmd, str(dist)], cwd=tmp, check=True)
        result = run([sys.executable, "-I", "-c",
             "import sys;sys.path.insert(0,sys.argv[1]);import sodeyomi.server as s;"
             "assert s.files('sodeyomi').joinpath('demo.html').read_bytes();"
             "from sodeyomi.__main__ import main;main()", tmp],
            input=(b'{"timing":{"mic":true}}\n'
                   b'{"state":{"contextual":true},"comments":[{"text":"hi?","addressee":"other"}]}\n'),
            cwd=tmp, check=True,
            capture_output=True)
        assert [json.loads(line)["reason"] for line in result.stdout.splitlines()] == ["owner", "empty"]
print("Distribution checks passed")
