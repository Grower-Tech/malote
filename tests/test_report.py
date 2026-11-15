import json

from malote.report import html


def test_report_renders(tmp_path):
    data = {
        "app": {"name": "demo", "version": "1.0"},
        "adapter": "rust",
        "reference": "debian-12",
        "results": [
            {"target": "debian-12", "package": "demo.deb", "ok": True, "screenshot": "debian-12.png", "visual": None,
             "steps": [{"name": "instalação", "status": "ok", "log": "", "seconds": 1.0}]},
            {"target": "fedora-44", "package": "demo.rpm", "ok": False, "screenshot": "fedora-44.png",
             "visual": {"ssim": 0.8, "phash_distance": 6, "changed_ratio": 0.1, "passed": False,
                        "diff_image": "fedora-44.diff.png", "note": ""},
             "steps": [{"name": "ldd", "status": "fail", "log": "libfoo.so.1 => not found", "seconds": 0.2}]},
        ],
        "packages": ["demo.deb", "demo.rpm"],
        "skipped": {"alpine-3": "musl"},
        "depends": {"deb": ["libc6"]},
        "unresolved": {},
    }
    out = html.write(tmp_path, data)
    page = out.read_text(encoding="utf-8")
    assert "1/2" in page and "fedora-44.diff.png" in page and "libfoo.so.1 =&gt; not found" in page
    assert json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["adapter"] == "rust"
