"""Check common spatial support and rendering of a sparse year."""

from datetime import date

import numpy as np
import pytest

from nltgrits.boroughs import NAMES
from nltgrits.quality import quality_layers
from nltgrits.region_stats import summarize_regions

pytest.importorskip("matplotlib")
from nltgrits.city_plots import _change, draw  # noqa: E402

EXTENT = (-74.30, -73.65, 40.45, 40.95)
CODES = np.arange(6, dtype=np.uint8).reshape(2, 3)


def test_map_matches_rules_and_separates_zero_missing_and_outside():
    maps = np.zeros((2, 12, 2, 3))
    maps[0, 11] = [[900, 0, 3], [-4, 5, 600]]
    maps[1, 11] = [[900, 0, 1], [-3, 9, np.nan]]
    fig = _change(2024, EXTENT, CODES, maps)
    hq, snow = (ax.images[0] for ax in fig.axes[:2])
    assert hq.get_clim() == snow.get_clim() == (-9, 9)
    assert hq.origin == "upper"
    np.testing.assert_array_equal(hq.get_extent(), EXTENT)
    for image in (hq, snow):
        np.testing.assert_array_equal(image.get_alpha(), CODES > 0)
        np.testing.assert_array_equal(
            image.get_array().mask, (CODES == 0) | (CODES == 5)
        )
        assert image.get_array()[0, 1] == 0
    assert hq.get_array()[1, 0] == -4 and snow.get_array()[1, 0] == -3
    fig.clear()


def test_sparse_year_figures(tmp_path):
    from PIL import Image

    days = [date(2024, 1, d) for d in (1, 5, 10, 15, 16)]
    rad = np.broadcast_to(CODES.astype("f4"), (len(days), *CODES.shape))
    flag = np.zeros_like(rad, dtype="u1")
    hq, sf, layers = quality_layers(days, rad, rad, flag, flag, flag.astype("u2"))
    masks = {name: CODES == k for k, name in NAMES.items()}
    masks.update(site=CODES == 1, site_3x3=CODES <= 3, site_5x5=CODES > 0)
    stats = summarize_regions(days, rad, hq, sf, masks)
    sites = [dict(id="site", label="Test center", category="Synthetic")]
    draw(tmp_path, 2024, EXTENT, CODES, layers, stats, sites)
    for name in ("quality", "districts", "change", "sites"):
        with Image.open(tmp_path / f"{name}.png") as img:
            assert img.width >= 1600 and img.height >= 800
            img.verify()
