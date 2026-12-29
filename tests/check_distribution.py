"""Inspect the actual candidate archives, including non-code distribution members."""

import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath


def check(directory):
    (wheel,) = directory.glob("*.whl")
    (source,) = directory.glob("*.tar.gz")
    modules = {"nltgrits/" + p.name for p in Path("nltgrits").glob("*.py")}
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert {n for n in names if ".dist-info/" not in n} == modules
        assert any(n.endswith(".dist-info/entry_points.txt") for n in names)
        (license_file,) = (
            n for n in names if n.endswith(".dist-info/licenses/LICENSE")
        )
        assert archive.read(license_file) == Path("LICENSE").read_bytes()
    with tarfile.open(source) as archive:
        notebooks = {
            f"notebooks/{n}.ipynb"
            for n in (
                "01_quality",
                "02_point_series",
                "03_region_series",
                "04_product_comparison",
                "05_trends",
            )
        }
        names = {
            str(PurePosixPath(*PurePosixPath(m.name).parts[1:]))
            for m in archive
            if m.isfile()
        }
        assert (
            modules
            | notebooks
            | {
                "requirements.txt",
                "LICENSE",
                "README.md",
                "README.zh-CN.md",
                "assets/logo.svg",
                "assets/native-series.svg",
                "assets/native-series.zh-CN.svg",
                "assets/native-series-mobile.svg",
                "assets/native-series-mobile.zh-CN.svg",
                "assets/new-york-black-marble.png",
                "assets/nyc-2020-2024.png",
                "assets/nyc-2020-2024.zh-CN.png",
                "assets/nyc-2020-2024-mobile.png",
                "assets/nyc-2020-2024-mobile.zh-CN.png",
                "assets/nyc-monthly-2020-2024.gif",
                "DATA_ACCESS.md",
                "SECURITY.md",
                "pyproject.toml",
                "examples/offline.py",
                "examples/cmr_manifest.py",
                "docs/cmr.md",
                "docs/usage.md",
                "docs/usage.zh-CN.md",
                "examples/small_area.py",
                "docs/small_area.md",
                "docs/annual.md",
                "docs/metadata.md",
                "examples/annual.py",
                "examples/nyc.py",
                "examples/nyc_sites.csv",
                "examples/nyc_viewer.html",
                "docs/nyc.md",
                "examples/nyc_multiyear.py",
                "examples/point_timeseries.py",
                "examples/region_timeseries.py",
                "examples/product_comparison.py",
                "examples/trend_analysis.py",
                "examples/multiyear.html",
                "docs/multiyear.md",
                "docs/events.md",
                "docs/trends.md",
                "examples/annual_viewer.html",
            }
            <= names
        )
        for name in names:
            p = PurePosixPath(name)
            assert not p.is_absolute() and ".." not in p.parts
            if (
                name in modules
                or name in notebooks
                or p.parts[0] == "nltgrits.egg-info"
            ):
                continue
            if p.parts[0] in ("tests", "examples") and p.suffix == ".py":
                continue
            if p.parts[0] == "docs" and p.suffix == ".md":
                continue
            assert name in {
                "examples/multiyear.html",
                "examples/nyc_sites.csv",
                "examples/nyc_viewer.html",
                "examples/annual_viewer.html",
                "README.md",
                "README.zh-CN.md",
                "assets/logo.svg",
                "assets/native-series.svg",
                "assets/native-series.zh-CN.svg",
                "assets/native-series-mobile.svg",
                "assets/native-series-mobile.zh-CN.svg",
                "assets/new-york-black-marble.png",
                "assets/nyc-2020-2024.png",
                "assets/nyc-2020-2024.zh-CN.png",
                "assets/nyc-2020-2024-mobile.png",
                "assets/nyc-2020-2024-mobile.zh-CN.png",
                "assets/nyc-monthly-2020-2024.gif",
                "DATA_ACCESS.md",
                "SECURITY.md",
                "LICENSE",
                "CHANGELOG.md",
                "CONTRIBUTING.md",
                "CITATION.cff",
                "PKG-INFO",
                "pyproject.toml",
                "setup.cfg",
                "MANIFEST.in",
                "requirements.txt",
            }, name
    print("Verified", wheel.name, source.name)


if __name__ == "__main__":
    check(Path(sys.argv[1]))
