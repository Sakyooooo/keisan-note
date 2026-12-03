"""ブラウザ版で使う Python（backend/ のうちパーサと索引まわり）を public/py/backend.zip にまとめる。"""
import pathlib
import zipfile

here = pathlib.Path(__file__).resolve().parent
backend = here.parent.parent / "backend"
out = here.parent / "public" / "py" / "backend.zip"
out.parent.mkdir(parents=True, exist_ok=True)
SKIP = {"app.py", "cli.py"}
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(backend.rglob("*.py")):
        rel = p.relative_to(backend.parent)
        if "static" in rel.parts or "__pycache__" in rel.parts or p.name in SKIP:
            continue
        z.write(p, rel.as_posix())
print("packed", out, out.stat().st_size, "bytes")
