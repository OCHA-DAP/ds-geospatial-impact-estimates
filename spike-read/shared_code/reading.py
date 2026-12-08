"""THROWAWAY test, never merged. The reading itself: one fixed public HDX file per case.

Runs as a separate process, in the site (started by parent.py with an empty environment) and
in the job:   python -I reading.py CASE [--packages DIR]

The order is the safeguard. The file is looked up on HDX, downloaded, and its checksum compared
with the copy inspected on 2026-12-07 BEFORE any geospatial library is imported or opens it.
Prints one line of JSON: seconds per step, peak memory and a few counts. It never prints a
download address.
"""
import hashlib
import json
import os
import pathlib
import resource
import ssl
import sys
import tempfile
import time
import urllib.request
import zipfile

T0 = time.perf_counter()

HDX = "https://data.humdata.org"
STORE = "https://s3.us-east-1.amazonaws.com/hdx-production-filestore/resources/"  # where HDX keeps uploads

# case: (HDX dataset id, HDX file id, bytes, sha256) of the copy inspected on 2026-12-07
CASES = {
    # building polygons, GeoPackage, 2.4 MB: the typical delivery
    "small": ("1a77bd9c-5170-4651-92c2-0dd42cdc303e", "d82d36cf-e728-4f03-b8a8-7615d05a8374", 2555904,
              "9a46985c25ea664ddb60a8da6852b740f56eb87d3ee0bfd4164882b7ee1bf759"),
    # GeoJSON, 50.5 MB: the largest file seen so far, in the slowest format to parse
    "large": ("0b707cfd-f4b8-440f-8cbd-049bd43cb64b", "fe7c50d2-385a-415b-864e-2277ec0868d2", 52986126,
              "904d648ce648937da6e2e0d5d804cc50ca2c61a26995e8c1682351cdc6ba9971"),
    # GeoTIFF inside a zip, 18.9 MB
    "raster": ("2d66c728-5352-40da-80f8-81ec3479ad7c", "576b7d5c-04fd-4314-91e1-bd4a8a3f59f1", 19841351,
               "c1bf81c770450b40af5fae0e16dbc65e3815285d17b8cbd8b0aac309a5cb9247"),
}


class OnlyTo(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to an address that starts with `prefix`; refuse any other."""

    def __init__(self, prefix):
        self.prefix = prefix

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(self.prefix):
            raise RuntimeError("refused a redirect to " + newurl.split("?")[0])
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def opener(redirect_prefix):
    import certifi  # the list of trusted certificates; installed with the libraries, opens no data file

    https = urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where()))
    o = urllib.request.build_opener(https, OnlyTo(redirect_prefix))
    o.addheaders = [("User-Agent", "file-reading-timing-test/0.1")]
    return o


def lookup(dataset, file_id, size):
    """Ask HDX for the dataset's record; return the file's download address once the record
    says it is a file uploaded to HDX, of the expected size, under HDX's own download path."""
    with opener(HDX + "/").open(f"{HDX}/api/3/action/package_show?id={dataset}", timeout=30) as r:
        record = json.load(r)["result"]
    found = [x for x in record["resources"] if x["id"] == file_id]
    if len(found) != 1:
        raise RuntimeError(f"HDX lists {len(found)} files with id {file_id}; expected exactly 1")
    res = found[0]
    if res.get("url_type") != "upload":
        raise RuntimeError(f"not a file uploaded to HDX: url_type is {res.get('url_type')!r}")
    if res.get("size") != size:
        raise RuntimeError(f"HDX now states {res.get('size')} bytes; the inspected copy had {size}")
    if not res["url"].startswith(f"{HDX}/dataset/{dataset}/resource/{file_id}/download/"):
        raise RuntimeError("HDX gives a download address outside its own download path")
    return res["url"]


def download(url, file_id, size, sha256, folder):
    """Stream the file into `folder`. Stop if more bytes arrive than expected, and raise unless
    the size and checksum match the inspected copy."""
    path = folder / pathlib.PurePosixPath(url.split("?")[0]).name
    digest = hashlib.sha256()
    got = 0
    with opener(STORE + file_id + "/").open(url, timeout=60) as r, open(path, "wb") as out:
        while chunk := r.read(1 << 20):
            got += len(chunk)
            if got > size:
                raise RuntimeError(f"the download is larger than the {size} bytes expected; stopped")
            digest.update(chunk)
            out.write(chunk)
    if got != size or digest.hexdigest() != sha256:
        raise RuntimeError(f"the file differs from the inspected copy: {got} bytes, sha256 {digest.hexdigest()[:12]}")
    return path


def read_vector(path):
    """The same facts the 2026-12-07 inspection worked out for a vector file."""
    t = time.perf_counter()
    import geopandas  # noqa: F401  pyogrio builds its table of shapes with it
    import pandas as pd
    import pyogrio

    seconds = {"import_libraries": time.perf_counter() - t}

    t = time.perf_counter()
    layers = pyogrio.list_layers(path)
    layer = layers[0][0]
    info = pyogrio.read_info(path, layer=layer)
    gdf = pyogrio.read_dataframe(path, layer=layer)
    seconds["parse_file"] = time.perf_counter() - t

    t = time.perf_counter()
    attrs = pd.DataFrame(gdf.drop(columns=gdf.geometry.name))
    few = 0  # columns with 12 or fewer distinct values: the ones a form would offer as choices
    for c in attrs.columns:
        s = attrs[c]
        if s.dtype == object:
            s = s.where(s.isna(), s.astype(str))
        if s.nunique(dropna=True) <= 12:
            s.value_counts(dropna=True)
            few += 1
    kinds = {str(k): int(v) for k, v in gdf.geom_type.value_counts(dropna=False).items()}
    invalid = int((~gdf.geometry.is_valid).sum())
    duplicates = int(gdf.geometry.to_wkb().duplicated().sum())
    bbox = [round(float(x), 3) for x in gdf.to_crs(4326).total_bounds]
    median_m2 = None  # only polygons have an area
    if set(kinds) <= {"Polygon", "MultiPolygon"}:
        median_m2 = round(float(gdf.to_crs(gdf.estimate_utm_crs()).area.median()), 1)
    seconds["work_out_facts"] = time.perf_counter() - t

    facts = {"layers": len(layers), "rows": len(gdf), "columns": len(attrs.columns), "columns_with_few_values": few,
             "crs": str(info.get("crs")), "geometry": kinds, "invalid_shapes": invalid, "duplicate_shapes": duplicates,
             "bbox": bbox, "median_area_m2": median_m2}
    return seconds, facts


def read_raster(path):
    """The same facts the 2026-12-07 inspection worked out for a raster in a zip. The zip is
    listed and read in place, never unpacked."""
    t = time.perf_counter()
    import numpy as np
    import rasterio
    from rasterio.enums import Resampling

    seconds = {"import_libraries": time.perf_counter() - t}

    t = time.perf_counter()
    with zipfile.ZipFile(path) as z:
        tifs = [n for n in z.namelist() if n.lower().endswith((".tif", ".tiff"))]
    if not tifs:
        raise RuntimeError("the zip holds no .tif file")
    rasters = []
    for member in tifs:
        with rasterio.open(f"/vsizip/{path}/{member}") as ds:
            k = max(1, max(ds.width, ds.height) // 1500)  # read a thinned copy, at most about 1500 pixels a side
            a = ds.read(1, out_shape=(ds.height // k, ds.width // k), resampling=Resampling.nearest, masked=True)
            rasters.append({"pixels": [ds.width, ds.height], "bands": ds.count, "type": ds.dtypes[0], "crs": str(ds.crs),
                            "nodata": str(ds.nodatavals[0]), "distinct_values_in_sample": int(np.unique(a.compressed()).size),
                            "masked_share": round(float(np.ma.getmaskarray(a).mean()), 3)})
    seconds["parse_file"] = time.perf_counter() - t
    return seconds, {"tifs_in_zip": len(tifs), "rasters": rasters}


def main(argv):
    if not argv or argv[0] not in CASES:
        raise SystemExit("usage: reading.py {%s} [--packages DIR]" % "|".join(CASES))
    case = argv[0]
    if "--packages" in argv:  # the site keeps installed libraries in a folder a fresh process does not know
        sys.path.insert(0, argv[argv.index("--packages") + 1])
    dataset, file_id, size, sha256 = CASES[case]
    seconds = {}

    t = time.perf_counter()
    url = lookup(dataset, file_id, size)
    seconds["hdx_lookup"] = time.perf_counter() - t

    with tempfile.TemporaryDirectory() as folder:  # a new empty folder holding nothing but the download
        t = time.perf_counter()
        path = download(url, file_id, size, sha256, pathlib.Path(folder))
        seconds["download_and_checksum"] = time.perf_counter() - t
        more, facts = (read_raster if case == "raster" else read_vector)(str(path))
    seconds.update(more)

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # bytes on macOS, kilobytes on Linux
    print(json.dumps({
        "case": case,
        "file": path.name,
        "megabytes": round(size / 1048576, 1),
        "seconds": {k: round(v, 2) for k, v in seconds.items()},
        "seconds_inside_process": round(time.perf_counter() - T0, 2),
        "peak_memory_mb": round(peak / 1048576 if sys.platform == "darwin" else peak / 1024),
        "python": sys.version.split()[0],
        "process_user": os.getuid(),
        # A permission check only: the file is never opened. True means this process could read the
        # environment (in the site: the settings) of the process that started it.
        "may_read_parent_environment": os.access(f"/proc/{os.getppid()}/environ", os.R_OK),
        "facts": facts,
    }))


if __name__ == "__main__":
    main(sys.argv[1:])
