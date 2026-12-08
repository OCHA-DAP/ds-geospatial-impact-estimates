"""A reading and a set of answers written by hand, shared by the specification tests and the
command-line tests. They are in the reading's stored shape: plain JSON types."""

DID = "9a8b7c6d-0000-4000-8000-00000000000a"
RID = "1b2c3d4e-0000-4000-8000-000000000001"
AREA_ID = "0000aaaa-0000-4000-8000-000000000002"
LINK = f"https://data.humdata.org/dataset/some-dataset/resource/{RID}"

AREA = {
    "hdx_resource": AREA_ID,
    "name": "valid_area_mask.geojson",
    "bytes": 99,
    "sha256": "cd" * 32,
}


def _column(name, dtype, distinct, values=None, range=None):
    return {
        "name": name,
        "dtype": dtype,
        "missing": 0,
        "distinct": distinct,
        "values": values,
        "range": range,
        "unique": False,
        "id_like_share": 0.0,
    }


READING = {
    "version": 1,
    "file": {
        "hdx_dataset": DID,
        "hdx_resource": RID,
        "name": "buildings.gpkg",
        "format": "Geopackage",
        "bytes": 1234,
        "sha256": "ab" * 32,
    },
    "hdx": {"organisation": "Some Organisation", "title": "Some title", "licence": "CC BY"},
    "refused": None,
    "layers": [
        {
            "name": "buildings",
            "driver": "GPKG",
            "crs": "EPSG:32619",
            "rows": 60,
            "extent": [-67.0, 10.0, -66.9, 10.1],
            "geometry": {"Polygon": 60},
            "kind": "building_polygons",
            "kind_rule": "building-sized polygons (median 62 m2)",
            "shapes": {"missing": 0, "empty": 0, "invalid": 0, "duplicate": 0},
            "columns": [
                _column("damaged", "str", 3, values={"0": 30, "1": 28, "unknown": 2}),
                _column("score", "float64", 60, range=[0.0, 1.0]),
                _column("blank", "float64", 0, values={}),
            ],
        }
    ],
    "proposals": {
        "event": {
            "value": "open-a",
            "choices": [{"id": "open-a", "name": "Open-A"}, {"id": "open-b", "name": "Open-B"}],
            "rule": "the only event taking deliveries whose box the file overlaps",
        },
        "damage": {
            "mode": "values",
            "column": "damaged",
            "candidates": ["damaged"],
            "marks": {"0": "not_damaged", "1": "damaged", "unknown": "not_assessed"},
            "rule": "the only column whose name says damage; each value is marked by its wording",
        },
        "ids": {"column": None, "rule": "no column is named like an id"},
        "analysed": {
            "area_file": AREA,
            "candidates": [AREA],
            "skipped": [],
            "rule": "the only file beside this one that is named like an analysed area",
        },
    },
}

REFUSED_READING = {
    "version": 1,
    "file": {"hdx_resource": RID},
    "hdx": {},
    "refused": {"reason": "not a file stored by HDX", "rule": "hdx"},
    "layers": [],
    "proposals": None,
}

ANSWERS = {
    "event": "open-a",
    "damage": {
        "mode": "values",
        "column": "damaged",
        "damaged": ["1"],
        "not_damaged": ["0"],
        "not_assessed": ["unknown"],
    },
    "analysed": {"mode": "area_file", "hdx_resource": AREA_ID},
    "relation": {"how": "starts"},
}
