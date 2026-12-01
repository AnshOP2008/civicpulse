"""Ward-level land-surface temperature (LST) and vegetation (NDVI) for Hyderabad from Landsat 8/9.

Data: Landsat Collection 2 Level-2 (USGS) from Microsoft Planetary Computer's STAC API (no account needed):
surface temperature band `lwir11` (ST_B10, kelvin = DN × 0.00341802 + 149.0), `red` and `nir08` for NDVI
(reflectance = DN × 0.0000275 − 0.2), and `qa_pixel` to drop cloud, cloud shadow, snow and water pixels.
Scenes: pre-monsoon (1 April – 31 May) 2023–2025, cloud cover < 5 %, path/row 144/048. For every ward polygon
(data/wards.geojson, approximate demo boundaries) we take the per-scene mean of clear pixels, then the median across
scenes. "Hotter than the city" = ward LST minus the median of all wards. Also reports the Pearson correlation
between ward NDVI and ward LST.

Note: LST is how hot the ground surface is at ~10:30 am overpass time, not air temperature.

    .venv/Scripts/python ml/heat/build_ward_lst.py      -> data/climate/ward_lst.json
"""
import json
import statistics
import sys
from datetime import datetime, UTC
from pathlib import Path

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_bounds, transform_geom
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "api"))
from app.refdata import wards_geojson  # noqa: E402

BBOX = [78.29, 17.30, 78.60, 17.56]
SEASONS = ["2023-04-01/2023-05-31", "2024-04-01/2024-05-31", "2025-04-01/2025-05-31"]
MAX_CLOUD = 5
# qa_pixel bits: 1 dilated cloud, 3 cloud, 4 cloud shadow, 5 snow, 7 water
BAD_BITS = (1 << 1) | (1 << 3) | (1 << 4) | (1 << 5) | (1 << 7)


def scenes():
    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=pc.sign_inplace)
    out = []
    for dt in SEASONS:
        out += list(cat.search(collections=["landsat-c2-l2"], bbox=BBOX, datetime=dt,
                               query={"eo:cloud_cover": {"lt": MAX_CLOUD}, "platform": {"in": ["landsat-8", "landsat-9"]}}).items())
    return sorted(out, key=lambda i: i.datetime)


def read(asset_href: str, crs_bounds):
    with rasterio.open(asset_href) as src:
        win = from_bounds(*crs_bounds, transform=src.transform).round_offsets().round_lengths()
        return src.read(1, window=win), src.window_transform(win), src.crs


def main():
    feats = wards_geojson()["features"]
    items = scenes()
    print(f"{len(items)} scenes", flush=True)
    per_ward = {f["properties"]["id"]: {"lst": [], "ndvi": []} for f in feats}
    used = []
    for it in items:
        with rasterio.open(it.assets["lwir11"].href) as src:
            crs = src.crs
        b = transform_bounds("EPSG:4326", crs, *BBOX)
        st, tr, _ = read(it.assets["lwir11"].href, b)
        red, _, _ = read(it.assets["red"].href, b)
        nir, _, _ = read(it.assets["nir08"].href, b)
        qa, _, _ = read(it.assets["qa_pixel"].href, b)
        h = min(a.shape[0] for a in (st, red, nir, qa))
        w = min(a.shape[1] for a in (st, red, nir, qa))
        st, red, nir, qa = (a[:h, :w] for a in (st, red, nir, qa))
        lst = st.astype(float) * 0.00341802 + 149.0 - 273.15
        r = red.astype(float) * 0.0000275 - 0.2
        n = nir.astype(float) * 0.0000275 - 0.2
        ndvi = (n - r) / np.where((n + r) == 0, np.nan, n + r)
        ok = ((qa & BAD_BITS) == 0) & (st > 0) & (qa != 1)
        clear = float(ok.mean())
        if clear < 0.8:
            print("skip (cloudy over the city)", it.id, round(clear, 2))
            continue
        used.append({"id": it.id, "date": it.datetime.date().isoformat(), "platform": it.properties["platform"],
                     "clear_fraction": round(clear, 3)})
        for f in feats:
            g = transform_geom("EPSG:4326", crs, f["geometry"])
            inside = geometry_mask([g], out_shape=(h, w), transform=tr, invert=True) & ok
            if inside.sum() < 50:
                continue
            per_ward[f["properties"]["id"]]["lst"].append(float(np.nanmean(lst[inside])))
            per_ward[f["properties"]["id"]]["ndvi"].append(float(np.nanmean(ndvi[inside])))
        print("ok", it.id, round(clear, 2), flush=True)
    rows = []
    for f in feats:
        p, v = f["properties"], per_ward[f["properties"]["id"]]
        if not v["lst"]:
            continue
        rows.append({"id": p["id"], "name": p["name"], "zone": p["zone"], "lst_c": round(statistics.median(v["lst"]), 2),
                     "ndvi": round(statistics.median(v["ndvi"]), 3), "n_scenes": len(v["lst"])})
    city = statistics.median(r["lst_c"] for r in rows)
    for r in rows:
        r["vs_city_c"] = round(r["lst_c"] - city, 2)
    rows.sort(key=lambda r: -r["lst_c"])
    corr = float(np.corrcoef([r["ndvi"] for r in rows], [r["lst_c"] for r in rows])[0, 1])
    out = {"built_at": datetime.now(UTC).isoformat(timespec="seconds"), "city_median_lst_c": round(city, 2),
           "ndvi_lst_pearson_r": round(corr, 3), "season": "1 April – 31 May, 2023–2025", "scenes": used, "wards": rows,
           "source": "Landsat 8/9 Collection 2 Level-2 (USGS), via Microsoft Planetary Computer",
           "source_url": "https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2",
           "method": "Clear-pixel mean per ward per scene, median across scenes; ST_B10 surface temperature; "
                     "NDVI from red/NIR. Ward boundaries are approximate demo polygons.",
           "caveat": "Ground-surface temperature at the ~10:30 am satellite pass, not air temperature."}
    dest = ROOT / "data" / "climate" / "ward_lst.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {dest}: {len(rows)} wards, {len(used)} scenes, city median {city:.1f} C, NDVI-LST r={corr:.2f}")
    for r in rows[:5] + rows[-3:]:
        print(f"  {r['name']:20s} {r['lst_c']:5.1f} C  ({r['vs_city_c']:+.1f})  NDVI {r['ndvi']:.2f}")


if __name__ == "__main__":
    main()
