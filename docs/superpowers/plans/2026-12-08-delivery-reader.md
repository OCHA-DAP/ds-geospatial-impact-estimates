# Delivery reader and specification: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Slice 1 of the automatic-processing design: a library and a command line that read
one HDX file into a **reading** (facts, proposals, refusals) and turn a provider's answers
into a checked **specification**.

**Architecture:** A new package `gie.delivery` with five small modules, each with one job:
get the file from HDX safely (`hdx`), read what is in it (`facts`), propose answers
(`proposals`), assemble the reading (`reading`), and build the specification
(`specification`). Nothing touches blob storage, the provider site or the existing
pipelines. One command-line script runs it by hand.

**Tech stack:** Python 3.13, the default `uv` environment (no `etl` group): geopandas 1.1,
pyogrio 0.13, pandas 3.0, shapely 2.1, certifi; standard-library `urllib`; pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-automatic-processing-design.md` (sections "The
reader", "What the provider confirms", "The specification", "Build order" slice 1).
Companion: `docs/decisions/0049-provider-files-read-by-a-job-not-in-the-site.md`.

**Where the code goes:** worktree `.claude/worktrees/delivery-reader`, branch
`feat/delivery-reader`, cut from `origin/main`.

## Global Constraints

- Files come from HDX only. A file is accepted only when HDX's record says
  `url_type: upload`.
- A download follows a redirect only to an address that starts with
  `https://s3.us-east-1.amazonaws.com/hdx-production-filestore/resources/<file id>/`.
- The size and the SHA-256 checksum are computed while downloading. No geospatial library is
  imported or opens the file before that.
- A reading is tied to its file's checksum and is never used for another checksum.
- The reader proposes and never decides. Every proposal carries a `rule` that names what
  produced it.
- A refusal is a result with a reason written for the provider, not a crash. An unexpected
  error is a crash, never a refusal.
- The specification holds no person's name or address.
- No provider's file goes into the repository. Tests make their own small files.
- Rasters, areas and grid cells are recognised and refused with "not built yet". No
  `rasterio`: it is not in the default environment.
- Hand runs open only files that were opened before (the 28 inspected ones). The command
  line starts the reading in a separate process with an empty environment.
- Run tests with `uv run pytest tests/delivery -q`. The whole suite does not collect in a
  fresh environment today (modules under `tests/unosat` need other dependency groups); that
  is not part of this work.
- New files pass `uv run ruff check src/gie/delivery tests/delivery pipelines/delivery.py`.
  Line length 100.
- Commit messages carry no AI attribution and no co-author line.

## Review Focus

Inputs the spec implies and a person will meet, each pinned by a test in the task named:

1. **A file that states no coordinate system.** Expected: refused, "the file states no
   coordinate system". Task 2.
2. **A file with no rows.** Expected: refused, "the file holds no rows". Task 2.
3. **Column values that are lists, mixed types or all missing.** Expected: profiled as text,
   no crash, missing counted. Task 2.
4. **Missing, empty or invalid shapes among good ones.** Expected: counted and reported; the
   kind is worked out from the good ones; all missing reads as a table. Task 2.
5. **A zip with an unsafe member name or a member larger than the cap.** Expected: refused
   with the reason, nothing read. Task 2.

---

## File structure

| File | Responsibility |
|---|---|
| `src/gie/delivery/__init__.py` | Package docstring only |
| `src/gie/delivery/hdx.py` | An HDX link to a verified local file: parse the link, check the record, download with the redirect pin, size cap and checksum |
| `src/gie/delivery/facts.py` | A local file to facts: layers, columns, extent, kind of file |
| `src/gie/delivery/proposals.py` | Facts to proposals and refusals. Pure functions, no file access |
| `src/gie/delivery/reading.py` | Puts the three together into the reading (a JSON-ready dict) and its plain-text summary |
| `src/gie/delivery/specification.py` | A reading plus answers to a specification; checks every answer |
| `pipelines/delivery.py` | Command line: `read` and `specify` |
| `pipelines/check_reader_against_inspection.py` | Slice 1's exit test, run by hand against the local inspection record |
| `tests/delivery/conftest.py` | Builders for small synthetic files and a fake HDX |
| `tests/delivery/test_*.py` | One test file per module |

---

### Task 1: `hdx.py`, from a link to a verified file

**Files:**
- Create: `src/gie/delivery/__init__.py`, `src/gie/delivery/hdx.py`
- Test: `tests/delivery/__init__.py`, `tests/delivery/test_hdx.py`

**Interfaces:**
- Produces:

```python
HDX = "https://data.humdata.org"
STORE = "https://s3.us-east-1.amazonaws.com/hdx-production-filestore/resources/"
MAX_BYTES = 500 * 1024 * 1024

class HdxError(ValueError): ...          # message is written for the provider

@dataclass(frozen=True)
class Sibling:
    resource_id: str
    name: str
    format: str
    bytes: int | None
    is_upload: bool

@dataclass(frozen=True)
class HdxFile:
    dataset_id: str
    resource_id: str
    name: str                            # file name, the last part of HDX's download address
    format: str
    bytes: int | None                    # as HDX states it; None when HDX states none
    url: str
    record: dict[str, object]            # keys: organisation, title, licence, method, caveats, period, countries, dataset_name
    siblings: tuple[Sibling, ...]        # the dataset's other files

def parse_link(link: str) -> tuple[str, str]                       # (dataset name or id, file id)
def file_from_record(record: dict, resource_id: str) -> HdxFile    # pure; `record` is package_show's "result"
def lookup(dataset: str, resource_id: str, *, fetch_json=None) -> HdxFile
def download(file: HdxFile, folder: Path, *, open_stream=None, max_bytes: int = MAX_BYTES) -> tuple[Path, str, int]  # path, sha256, bytes
class OnlyTo(urllib.request.HTTPRedirectHandler):                  # OnlyTo(prefix)
```

`fetch_json(url) -> dict` and `open_stream(url, redirect_prefix) -> Iterator[bytes]` are the
two seams tests replace. Their defaults use `urllib` with
`ssl.create_default_context(cafile=certifi.where())`, the header
`User-Agent: delivery-reader/0.1`, and `OnlyTo`.

`record` mapping from HDX's fields: `organisation` from `organization.title`; `title`;
`licence` from `license_title`, else `license_id`; `method` from `methodology`, replaced by
`methodology_other` when `methodology == "Other"`; `caveats`; `period` from `dataset_date`;
`countries` from each `groups[].title`; `dataset_name` from `name`.

When HDX answers 403 or 404 (`urllib.error.HTTPError`), `lookup` and `download` raise
`HdxError`: a mistyped, deleted or private link is a refusal. Any other HTTP error, a
timeout or a network failure is not caught: that is a crash, and the run is retried.

- [ ] **Step 1: Write the failing tests** in `tests/delivery/test_hdx.py`

```python
RID = "1b2c3d4e-0000-4000-8000-000000000001"
DID = "9a8b7c6d-0000-4000-8000-00000000000a"

def record(**over):   # a minimal package_show result
    res = {"id": RID, "name": "Buildings.gpkg", "format": "Geopackage", "size": 11, "url_type": "upload",
           "url": f"{hdx.HDX}/dataset/{DID}/resource/{RID}/download/buildings.gpkg"}
    res.update(over)
    other = {"id": "0000aaaa-0000-4000-8000-000000000002", "name": "aoi.geojson", "format": "GeoJSON",
             "size": 5, "url_type": "upload", "url": f"{hdx.HDX}/dataset/{DID}/resource/0000aaaa-0000-4000-8000-000000000002/download/aoi.geojson"}
    return {"id": DID, "name": "some-dataset", "title": "Some title", "license_title": "CC BY",
            "methodology": "Other", "methodology_other": "Remote sensing", "caveats": "Preliminary",
            "dataset_date": "[2026-06-24T00:00:00 TO 2026-06-27T23:59:59]",
            "organization": {"title": "Some Organisation"}, "groups": [{"title": "Venezuela"}],
            "resources": [res, other]}

def test_parse_link_takes_the_file_page_and_the_download_address():
    for link in (f"{hdx.HDX}/dataset/some-dataset/resource/{RID}",
                 f"{hdx.HDX}/dataset/some-dataset/resource/{RID}/",
                 f"{hdx.HDX}/dataset/some-dataset/resource/{RID}/download/buildings.gpkg?x=1#top"):
        assert hdx.parse_link(link) == ("some-dataset", RID)

def test_parse_link_refuses_anything_else_and_says_why():
    with pytest.raises(hdx.HdxError, match="whole dataset"):
        hdx.parse_link(f"{hdx.HDX}/dataset/some-dataset")
    for bad in ("https://example.org/dataset/x/resource/" + RID, "http://data.humdata.org/dataset/x/resource/" + RID, "not a link"):
        with pytest.raises(hdx.HdxError, match="not a link to a file on HDX"):
            hdx.parse_link(bad)

def test_the_record_gives_the_file_what_hdx_states_and_its_siblings():
    f = hdx.file_from_record(record(), RID)
    assert (f.dataset_id, f.resource_id, f.name, f.bytes) == (DID, RID, "buildings.gpkg", 11)
    assert f.record == {"organisation": "Some Organisation", "title": "Some title", "licence": "CC BY",
                        "method": "Remote sensing", "caveats": "Preliminary",
                        "period": "[2026-06-24T00:00:00 TO 2026-06-27T23:59:59]",
                        "countries": ["Venezuela"], "dataset_name": "some-dataset"}
    assert [(s.name, s.is_upload) for s in f.siblings] == [("aoi.geojson", True)]

def test_only_a_file_uploaded_to_hdx_under_its_own_download_path_is_accepted():
    with pytest.raises(hdx.HdxError, match="not a file stored by HDX"):
        hdx.file_from_record(record(url_type="api"), RID)
    with pytest.raises(hdx.HdxError, match="outside HDX's download path"):
        hdx.file_from_record(record(url="https://example.org/buildings.gpkg"), RID)
    with pytest.raises(hdx.HdxError, match="no file with that id"):
        hdx.file_from_record(record(), "ffffffff-0000-4000-8000-000000000009")

def test_a_missing_size_is_kept_as_missing_not_as_zero():
    assert hdx.file_from_record(record(size=None), RID).bytes is None

def test_download_writes_the_file_and_returns_checksum_and_size(tmp_path):
    f = hdx.file_from_record(record(), RID)
    path, sha, n = hdx.download(f, tmp_path, open_stream=lambda url, prefix: iter([b"hello ", b"world"]))
    assert (path, n) == (tmp_path / "buildings.gpkg", 11)
    assert sha == hashlib.sha256(b"hello world").hexdigest() and path.read_bytes() == b"hello world"

def test_download_asks_for_redirects_only_into_the_files_own_folder(tmp_path):
    seen = {}
    def stream(url, prefix):
        seen["prefix"] = prefix
        return iter([b"hello world"])
    hdx.download(hdx.file_from_record(record(), RID), tmp_path, open_stream=stream)
    assert seen["prefix"] == hdx.STORE + RID + "/"

def test_download_refuses_a_size_that_differs_from_what_hdx_states(tmp_path):
    f = hdx.file_from_record(record(), RID)
    with pytest.raises(hdx.HdxError, match="HDX states 11 bytes"):
        hdx.download(f, tmp_path, open_stream=lambda u, p: iter([b"hello"]))
    with pytest.raises(hdx.HdxError, match="more than the 11 bytes"):
        hdx.download(f, tmp_path, open_stream=lambda u, p: iter([b"hello world", b"!"]))

def test_download_stops_at_the_cap_when_hdx_states_no_size(tmp_path):
    f = hdx.file_from_record(record(size=None), RID)
    with pytest.raises(hdx.HdxError, match="larger than the 8 bytes"):
        hdx.download(f, tmp_path, open_stream=lambda u, p: iter([b"hello", b"world"]), max_bytes=8)

def test_a_link_hdx_answers_403_or_404_for_is_a_refusal_and_a_server_error_is_a_crash(tmp_path):
    def answer(code):
        def fetch(url): raise urllib.error.HTTPError(url, code, "x", {}, None)
        return fetch
    with pytest.raises(hdx.HdxError, match="HDX has no dataset at this link"):
        hdx.lookup("some-dataset", RID, fetch_json=answer(404))
    with pytest.raises(hdx.HdxError, match="HDX does not let this dataset be read"):
        hdx.lookup("some-dataset", RID, fetch_json=answer(403))
    with pytest.raises(urllib.error.HTTPError):
        hdx.lookup("some-dataset", RID, fetch_json=answer(503))
    def gone(url, prefix): raise urllib.error.HTTPError(url, 404, "x", {}, None)
    with pytest.raises(hdx.HdxError, match="HDX did not serve the file"):
        hdx.download(hdx.file_from_record(record(), RID), tmp_path, open_stream=gone)

def test_a_redirect_anywhere_else_is_refused_without_its_query_string():
    pin = hdx.OnlyTo(hdx.STORE + RID + "/")
    with pytest.raises(hdx.HdxError, match=r"refused a redirect to https://example\.org/x$"):
        pin.redirect_request(None, None, 302, "Found", {}, "https://example.org/x?sig=secret")
```

- [ ] **Step 2: Run them and see them fail.** Run: `uv run pytest tests/delivery/test_hdx.py -q`.
  Expected: collection error, `No module named 'gie.delivery'`.

- [ ] **Step 3: Implement `hdx.py`** to the interface above. A partly downloaded file is
  deleted before `download` raises. `parse_link` accepts `https` and host `data.humdata.org`
  only, and requires `/dataset/<name>/resource/<uuid>`.

- [ ] **Step 4: Run them and see them pass.** Run: `uv run pytest tests/delivery/test_hdx.py -q`.
  Expected: `11 passed`.

- [ ] **Step 5: Commit.** `git add src/gie/delivery tests/delivery && git commit -m "Delivery reader: from an HDX link to a verified local file"`

---

### Task 2: `facts.py`, what is in a file

**Files:**
- Create: `src/gie/delivery/facts.py`, `tests/delivery/conftest.py`
- Test: `tests/delivery/test_facts.py`

**Interfaces:**
- Produces:

```python
KINDS = ("building_polygons", "points", "cells", "areas", "table", "raster", "other")
BUILDING_MAX_M2 = 3000.0     # a median shape below this is building-sized
FEW_SHAPES = 50              # at most this many large shapes is "a few large areas"
CELL_TOLERANCE = 0.05        # a shape within 5% of the median area counts as "the same size"
CELL_SHARE = 0.8             # cells when at least this share of shapes is the same size
CELL_MIN_ROWS = 20
FEW_VALUES = 12              # a column with at most this many distinct values lists them
ID_LIKE = re.compile(r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32})$", re.I)

class UnreadableFile(ValueError): ...    # message is written for the provider

@dataclass(frozen=True)
class Column:
    name: str
    dtype: str
    missing: int
    distinct: int
    values: dict[str, int] | None        # value (as text) -> rows, when distinct <= FEW_VALUES
    range: tuple[float, float] | None    # numeric columns with more distinct values
    unique: bool                         # no missing value and no repeat
    id_like_share: float                 # share of values shaped like a reference-building id

@dataclass(frozen=True)
class Layer:
    name: str
    driver: str
    crs: str | None
    rows: int
    extent: tuple[float, float, float, float] | None    # west, south, east, north, in degrees
    geometry: dict[str, int]                            # shape type -> rows; {} for a table
    columns: tuple[Column, ...]
    kind: str                                           # one of KINDS
    kind_rule: str
    shapes: dict[str, float | int]                      # missing, empty, invalid, duplicate, median_m2, same_size_share

def profile(table: pd.DataFrame) -> tuple[Column, ...]
def kind_of(shape_types: set[str], rows: int, areas_m2: np.ndarray | None) -> tuple[str, str]
def read_file(path: Path, *, max_member_bytes: int = hdx.MAX_BYTES) -> tuple[Layer, ...]
```

The kind rules, in this order (evidence: on the inspected files the same-size share is 0.91
to 1.00 for grid cells and 0.04 to 0.06 for buildings and districts):

1. no shapes at all: `table`
2. only points: `points`
3. only polygons, at most `FEW_SHAPES` rows and a median of `BUILDING_MAX_M2` or more: `areas`
4. only polygons, at least `CELL_MIN_ROWS` rows and a same-size share of `CELL_SHARE` or
   more: `cells`
5. only polygons, median below `BUILDING_MAX_M2`: `building_polygons`
6. only polygons, otherwise: `areas`
7. anything else: `other`

Areas are measured in the UTM zone geopandas estimates for the layer.
A table with one longitude and one latitude column (by name, values within range) becomes
`points` with `crs = "EPSG:4326 (taken from the longitude and latitude columns)"`.
A TIFF, by its first four bytes (`II*\0` or `MM\0*`), alone or inside a zip, is one layer of
kind `raster` with no columns. Zips are read in place (`/vsizip/`), never unpacked. In a
zip, members with other extensions (a `.txt`, a `.png`, a `.kmz`) are ignored. A zip with no
member this reader can read is refused and names the extensions it holds.

- Consumes: `hdx.MAX_BYTES`.

- [ ] **Step 1: Write the builders** in `tests/delivery/conftest.py`: fixtures that return
  functions writing small files under `tmp_path` and returning the path.

```python
def buildings(path, n=60, crs="EPSG:32619", columns=None)   # n squares of varied size, 40 to 400 m2
def cells(path, n=100, bigger=5)                            # n equal squares of 1,850 m2 plus `bigger` shapes ten times that
def area(path, km=5.0)                                      # one square of km x km, EPSG:4326
def points(path, n=40)
def lonlat_csv(path, n=30)                                  # columns longitude, latitude, damaged
def plain_csv(path)                                         # columns district, total
def shapefile_zip(path, n=60)
def tif_zip(path)                                           # a zip holding scene.tif (b"II*\x00" + padding), readme.txt and preview.png
```

- [ ] **Step 2: Write the failing tests** in `tests/delivery/test_facts.py`

```python
def one(path):
    layers = facts.read_file(path)
    assert len(layers) == 1
    return layers[0]

def test_building_footprints(make):
    lay = one(make.buildings("b.gpkg", n=60))
    assert (lay.kind, lay.rows, lay.crs, lay.driver) == ("building_polygons", 60, "EPSG:32619", "GPKG")
    assert "median" in lay.kind_rule and -180 <= lay.extent[0] < lay.extent[2] <= 180

def test_grid_cells_are_recognised_even_with_a_few_larger_shapes_mixed_in(make):
    lay = one(make.cells("c.geojson", n=100, bigger=5))
    assert lay.kind == "cells" and lay.shapes["same_size_share"] == pytest.approx(100 / 105, abs=0.01)

def test_a_handful_of_buildings_is_not_an_area(make):
    assert one(make.buildings("few.gpkg", n=12)).kind == "building_polygons"

def test_one_large_shape_is_an_area_and_points_are_points(make):
    assert one(make.area("aoi.geojson")).kind == "areas"
    assert one(make.points("p.geojson")).kind == "points"

def test_a_table_with_longitude_and_latitude_is_points_and_one_without_is_a_table(make):
    lay = one(make.lonlat_csv("pts.csv"))
    assert (lay.kind, lay.geometry) == ("points", {"Point": 30}) and lay.crs.startswith("EPSG:4326 (taken")
    assert one(make.plain_csv("totals.csv")).kind == "table"

def test_a_zip_is_read_in_place_and_a_tiff_is_only_recognised(make):
    assert one(make.shapefile_zip("s.zip")).kind == "building_polygons"
    lay = one(make.tif_zip("r.zip"))
    assert (lay.kind, lay.columns) == ("raster", ()) and "first bytes" in lay.kind_rule

def test_columns_list_few_values_and_give_a_range_for_many(make):
    lay = one(make.buildings("b.gpkg", n=60, columns={"damaged": [0, 1] * 30, "score": [i / 60 for i in range(60)],
                                                      "id": [f"{i:032x}" for i in range(60)]}))
    col = {c.name: c for c in lay.columns}
    assert col["damaged"].values == {"0": 30, "1": 30} and col["damaged"].range is None
    assert col["score"].values is None and col["score"].range == (0.0, pytest.approx(59 / 60))
    assert col["id"].unique and col["id"].id_like_share == 1.0 and not col["damaged"].unique

# Review Focus 3
def test_lists_mixed_types_and_all_missing_columns_are_profiled_as_text(make):
    table = pd.DataFrame({"mixed": [1, "a", None, 2.5], "lists": [[1], [1], [2], None], "empty": [None] * 4})
    col = {c.name: c for c in facts.profile(table)}
    assert col["mixed"].missing == 1 and col["lists"].values == {"[1]": 2, "[2]": 1}
    assert (col["empty"].missing, col["empty"].distinct, col["empty"].values) == (4, 0, {})

# Review Focus 1, 2, 4, 5
def test_no_coordinate_system_is_refused(make):
    with pytest.raises(facts.UnreadableFile, match="states no coordinate system"):
        facts.read_file(make.buildings("nocrs.gpkg", crs=None))

def test_no_rows_is_refused(make):
    with pytest.raises(facts.UnreadableFile, match="holds no rows"):
        facts.read_file(make.buildings("empty.gpkg", n=0))

def test_missing_and_invalid_shapes_are_counted_and_the_kind_comes_from_the_good_ones(make):
    lay = one(make.buildings("holes.gpkg", n=60, missing=5, invalid=3))
    assert (lay.kind, lay.rows, lay.shapes["missing"], lay.shapes["invalid"]) == ("building_polygons", 60, 5, 3)

def test_a_zip_with_an_unsafe_or_oversized_member_is_refused(make, tmp_path):
    with pytest.raises(facts.UnreadableFile, match="unsafe name"):
        facts.read_file(make.zip_with_member("bad.zip", "../evil.geojson", b"{}"))
    with pytest.raises(facts.UnreadableFile, match="larger than"):
        facts.read_file(make.shapefile_zip("big.zip"), max_member_bytes=10)

def test_a_zip_with_nothing_readable_is_refused_and_names_what_it_holds(make):
    with pytest.raises(facts.UnreadableFile, match=r"nothing this reader can read \(\.txt\)"):
        facts.read_file(make.zip_with_member("notes.zip", "readme.txt", b"hello"))

def test_a_format_nobody_reads_is_refused_by_name(tmp_path):
    p = tmp_path / "notes.pdf"; p.write_bytes(b"%PDF-1.7")
    with pytest.raises(facts.UnreadableFile, match="no reader for .pdf"):
        facts.read_file(p)
```

Add `missing` and `invalid` arguments to the `buildings` builder and a `zip_with_member`
builder as these tests need them. `make` is the fixture that bundles the builders.

- [ ] **Step 3: Run them and see them fail.** Run: `uv run pytest tests/delivery/test_facts.py -q`.
  Expected: `AttributeError` or `ModuleNotFoundError` for `facts`.

- [ ] **Step 4: Implement `facts.py`** to the interface and the rules above. Vector files
  are read with `pyogrio.read_dataframe`. Extensions read as vector: `.gpkg .geojson .json
  .shp .fgb .parquet .kml`; as table: `.csv`; as raster: `.tif .tiff`. Missing, empty and
  invalid shapes are left out of the area measurements and counted in `shapes`. A pandas or
  pyogrio read error becomes `UnreadableFile` with the library's own message after "could
  not be read: ".

- [ ] **Step 5: Run them and see them pass.** Run: `uv run pytest tests/delivery/test_facts.py -q`.
  Expected: `14 passed`.

- [ ] **Step 6: Commit.** `git commit -m "Delivery reader: facts about a file, and what kind of file it is"`

---

### Task 3: `proposals.py`, what the reader proposes and refuses

**Files:**
- Create: `src/gie/delivery/proposals.py`
- Test: `tests/delivery/test_proposals.py`

**Interfaces:**
- Consumes: `facts.Layer`, `facts.Column`, `gie.events.Event`.
- Produces:

```python
STRONG = re.compile(r"dam|dmg|destroy|grade", re.I)
WEAK = re.compile(r"class|label|pred|status|score|prob|likel|conf|severity|debris|anomal|z_?score|change|accept|vote", re.I)
NO_DAMAGE = re.compile(r"^(0|0\.0|false|no|none|no[ _-]?(visible[ _-]?)?damage|un-?damaged|not[ _-]?damaged|intact|negligible.*)$", re.I)
NOT_ASSESSED = re.compile(r"^(nan|null|n/?a|unknown|not[ _-]?assessed|not[ _-]?analy[sz]ed|no[ _-]?data|cloud.*)$", re.I)
AREA_NAME = re.compile(r"aoi|analy[sz]ed[_ -]?area|valid[_ -]?area|extent|coverage|mask", re.I)
ID_NAME = re.compile(r"(^|_)(id|gers|fid|uuid|osm|uid)($|_)", re.I)
TAKES_DELIVERIES = ("active", "rehearsal")
MARKS = ("damaged", "not_damaged", "not_assessed")

@dataclass(frozen=True)
class Damage:
    mode: str                       # "values" | "threshold" | "every_row" | "open"
    column: str | None              # None for "every_row" and "open"
    candidates: tuple[str, ...]     # the columns that fit, strongest first
    marks: dict[str, str] | None    # value -> one of MARKS, for "values"
    rule: str

def damage(layer: Layer) -> Damage
def reference_ids(layer: Layer) -> tuple[str | None, str]                         # (column, rule)
def event_for(extent, events: dict[str, Event]) -> tuple[str | None, tuple[str, ...], str]  # (proposed id, ids that take deliveries, rule)
def refusal(layers: tuple[Layer, ...]) -> tuple[str, str] | None                  # (reason, rule), None when the file can go on
def is_area_name(name: str) -> bool
def covers(area_extent, product_extent, slack: float = 0.01) -> bool              # degrees
```

Rules. A column is a damage candidate when its name matches and it either lists its values
or has a numeric range. One strong match is proposed; with no strong match, one weak match
is proposed; several of the winning strength is `open`; none is `every_row`. A proposed
column that lists its values gets `values` with a mark per value (`NO_DAMAGE` to
`not_damaged`, `NOT_ASSESSED` to `not_assessed`, anything else to `damaged`); one with a
range gets `threshold`. A reference-id column is one whose name matches `ID_NAME`, is
`unique`, and has `id_like_share >= 0.95`. Refusals, first that applies: more than one
layer; `raster`; `cells` or `areas`; `other`; a `table` with no reference-id column.

- [ ] **Step 1: Write the failing tests** in `tests/delivery/test_proposals.py`. Build
  layers directly with a helper `layer(kind="building_polygons", columns=[...])` and columns
  with `col(name, values=None, range=None, unique=False, id_like_share=0.0)`.

```python
def test_one_column_that_fits_is_proposed_with_a_mark_for_every_value():
    d = proposals.damage(layer(columns=[col("damaged", values={"0": 9, "1": 3}), col("height", range=(2, 40))]))
    assert (d.mode, d.column, d.marks) == ("values", "damaged", {"0": "not_damaged", "1": "damaged"})
    assert "only column" in d.rule

def test_words_for_no_damage_and_for_not_assessed_are_marked_and_the_rest_is_damaged():
    d = proposals.damage(layer(columns=[col("damage_class", values={"No visible damage": 5, "Destroyed": 2, "Possible": 1, "cloud cover": 4, "unknown": 1})]))
    assert d.marks == {"No visible damage": "not_damaged", "Destroyed": "damaged", "Possible": "damaged",
                       "cloud cover": "not_assessed", "unknown": "not_assessed"}

def test_a_count_of_votes_named_damaged_is_a_score_that_needs_a_threshold():
    d = proposals.damage(layer(columns=[col("damaged", range=(0, 18))]))
    assert (d.mode, d.column, d.marks) == ("threshold", "damaged", None)

def test_three_alternative_flags_leave_the_choice_open():
    flags = [col(n, values={"0": 5, "1": 5}) for n in ("damaged_default", "damaged_high_precision", "damaged_high_recall")]
    d = proposals.damage(layer(columns=flags))
    assert (d.mode, d.column) == ("open", None) and len(d.candidates) == 3

def test_no_column_that_fits_proposes_that_every_row_is_damaged():
    d = proposals.damage(layer(columns=[col("height", range=(2, 40)), col("name", values=None)]))
    assert (d.mode, d.column, d.candidates) == ("every_row", None, ())

def test_a_weak_name_is_used_only_when_no_strong_one_exists():
    cols = [col("label", values={"a": 1, "b": 2}), col("dmg", values={"0": 1, "1": 2})]
    assert proposals.damage(layer(columns=cols)).column == "dmg"
    assert proposals.damage(layer(columns=cols[:1])).column == "label"

def test_reference_ids_need_the_name_the_shape_and_no_repeats():
    good = col("id", unique=True, id_like_share=1.0)
    assert proposals.reference_ids(layer(columns=[good]))[0] == "id"
    for bad in (col("id", unique=False, id_like_share=1.0), col("id", unique=True, id_like_share=0.5), col("note", unique=True, id_like_share=1.0)):
        assert proposals.reference_ids(layer(columns=[bad]))[0] is None

def test_the_event_is_proposed_only_when_exactly_one_that_takes_deliveries_overlaps(events):
    # fixture: "open-a" active bbox [-68,9,-66,11]; "closed-a" closed, same bbox; "open-b" rehearsal bbox [0,0,1,1]
    assert proposals.event_for((-67.0, 10.0, -66.9, 10.1), events)[:2] == ("open-a", ("open-a", "open-b"))
    assert proposals.event_for((50.0, 50.0, 51.0, 51.0), events)[0] is None

def test_refusals_come_with_a_reason_for_the_provider():
    assert proposals.refusal((layer(),)) is None
    assert "not built yet" in proposals.refusal((layer(kind="raster"),))[0]
    assert "grid cells" in proposals.refusal((layer(kind="cells"),))[0]
    assert "2 layers" in proposals.refusal((layer(), layer()))[0]
    assert "neither coordinates nor ids" in proposals.refusal((layer(kind="table", columns=[col("total", range=(0, 9))]),))[0]
    assert proposals.refusal((layer(kind="table", columns=[col("id", unique=True, id_like_share=1.0)]),)) is None

def test_an_area_file_is_known_by_its_name_and_must_cover_the_product():
    assert proposals.is_area_name("valid_area_mask.geojson") and not proposals.is_area_name("buildings.gpkg")
    assert proposals.covers((-67.1, 9.9, -66.8, 10.2), (-67.0, 10.0, -66.9, 10.1))
    assert not proposals.covers((-67.0, 10.0, -66.95, 10.1), (-67.0, 10.0, -66.9, 10.1))
```

- [ ] **Step 2: Run them and see them fail.** Run: `uv run pytest tests/delivery/test_proposals.py -q`.
- [ ] **Step 3: Implement `proposals.py`** to the interface and the rules above.
- [ ] **Step 4: Run them and see them pass.** Expected: `10 passed`.
- [ ] **Step 5: Commit.** `git commit -m "Delivery reader: proposals and refusals from the facts"`

---

### Task 4: `reading.py`, the reading

**Files:**
- Create: `src/gie/delivery/reading.py`
- Test: `tests/delivery/test_reading.py`

**Interfaces:**
- Consumes: Tasks 1 to 3; `gie.events.load_events`.
- Produces:

```python
READING_VERSION = 1
AREA_FILES_TRIED = 3     # at most this many sibling files are fetched as possible analysed areas

def read(link: str, *, events: dict[str, Event] | None = None, lookup=hdx.lookup, download=hdx.download) -> dict
def summary(reading: dict) -> str     # plain text for the command line
```

The reading, a JSON-ready dict:

```
version      1
file         hdx_dataset, hdx_resource, name, format, bytes, sha256      (bytes and sha256 absent when the download did not happen)
hdx          organisation, title, licence, method, caveats, period, countries, dataset_name
refused      null, or {reason, rule}
layers       [ {name, driver, crs, rows, extent, geometry, kind, kind_rule, shapes, columns: [ {name, dtype, missing, distinct, values, range, unique, id_like_share} ]} ]
proposals    null when refused, else:
  event      {value, choices: [ {id, name} ], rule}
  damage     {mode, column, candidates, marks, rule}
  ids        {column, rule}
  analysed   {area_file: null or {hdx_resource, name, bytes, sha256}, candidates: [same], skipped: [ {name, reason} ], rule}
```

`HdxError` and `UnreadableFile` become `refused` (rules `"hdx"` and `"file"`); so does
`proposals.refusal`. Any other exception is not caught. A sibling is tried as an analysed
area when it is an upload, `is_area_name` and has a vector extension; it is a candidate when
it reads as kind `areas` and `covers` the product; otherwise it goes to `skipped` with the
reason. Exactly one candidate is proposed. Downloads go to a `tempfile.TemporaryDirectory`
that is removed before `read` returns. Each file is downloaded into its own subfolder named
after its file id, because two files of one dataset can share a name.

- [ ] **Step 1: Add a fake HDX to `conftest.py`**: `fake_hdx(files)` takes a dict of name to
  path, or a list of `(name, path)` pairs when two files share a name. It returns
  `(link, lookup, download)` where `lookup` builds an `HdxFile` whose first file is the
  product and the rest are siblings, each with its own file id, and `download` copies the
  synthetic file into the folder it is given and returns its real sha256 and size.

- [ ] **Step 2: Write the failing tests** in `tests/delivery/test_reading.py`

```python
def test_a_building_file_with_its_area_beside_it(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30}),
                                       "valid_area_mask.geojson": make.area("valid_area_mask.geojson", around="buildings")})
    r = reading.read(link, events=events, lookup=lookup, download=download)
    assert r["version"] == 1 and r["refused"] is None
    assert r["file"]["sha256"] == sha256_of(make.path("buildings.gpkg")) and r["file"]["bytes"] > 0
    assert r["layers"][0]["kind"] == "building_polygons"
    assert r["proposals"]["damage"]["column"] == "damaged"
    assert r["proposals"]["analysed"]["area_file"]["name"] == "valid_area_mask.geojson"
    assert r["proposals"]["analysed"]["area_file"]["sha256"] == sha256_of(make.path("valid_area_mask.geojson"))
    json.loads(json.dumps(r))    # JSON-ready

def test_every_proposal_names_its_rule(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg")})
    p = reading.read(link, events=events, lookup=lookup, download=download)["proposals"]
    assert all(p[k]["rule"] for k in ("event", "damage", "ids", "analysed"))

def test_an_area_file_that_does_not_cover_the_product_is_listed_as_skipped_with_the_reason(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg"),
                                       "aoi.geojson": make.area("aoi.geojson", around="elsewhere")})
    a = reading.read(link, events=events, lookup=lookup, download=download)["proposals"]["analysed"]
    assert a["area_file"] is None and a["skipped"] == [{"name": "aoi.geojson", "reason": "does not cover the file's extent"}]

def test_two_siblings_with_the_same_name_are_both_read(make, fake_hdx, events):
    link, lookup, download = fake_hdx([("buildings.gpkg", make.buildings("buildings.gpkg")),
                                       ("aoi.geojson", make.area("a/aoi.geojson", around="buildings")),
                                       ("aoi.geojson", make.area("b/aoi.geojson", around="elsewhere"))])
    a = reading.read(link, events=events, lookup=lookup, download=download)["proposals"]["analysed"]
    assert len(a["candidates"]) == 1 and len(a["skipped"]) == 1 and a["area_file"] == a["candidates"][0]

def test_refusals_are_results_with_a_reason_and_no_proposals(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"cells.geojson": make.cells("cells.geojson")})
    r = reading.read(link, events=events, lookup=lookup, download=download)
    assert "grid cells" in r["refused"]["reason"] and r["proposals"] is None and r["layers"][0]["kind"] == "cells"
    def refuse(dataset, resource_id): raise hdx.HdxError("not a file stored by HDX: this one is a link to another site")
    r = reading.read(link, events=events, lookup=refuse, download=download)
    assert (r["refused"]["rule"], r["layers"], "sha256" in r["file"]) == ("hdx", [], False)

def test_an_unexpected_error_is_not_turned_into_a_refusal(make, fake_hdx, events):
    link, lookup, _ = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg")})
    def broken(file, folder): raise RuntimeError("disk full")
    with pytest.raises(RuntimeError, match="disk full"):
        reading.read(link, events=events, lookup=lookup, download=broken)

def test_the_summary_says_what_was_found_and_what_needs_confirming(make, fake_hdx, events):
    link, lookup, download = fake_hdx({"buildings.gpkg": make.buildings("buildings.gpkg", n=60, columns={"damaged": [0, 1] * 30})})
    text = reading.summary(reading.read(link, events=events, lookup=lookup, download=download))
    assert "60 building polygons" in text and "Damage is in: damaged" in text and "What was analysed" in text
```

Add an `around` argument to the `area` builder ("buildings" places the square over the
`buildings` builder's extent; "elsewhere" does not), a `path(name)` accessor, and a
`sha256_of` helper.

- [ ] **Step 3: Run them and see them fail.** Run: `uv run pytest tests/delivery/test_reading.py -q`.
- [ ] **Step 4: Implement `reading.py`.**
- [ ] **Step 5: Run them and see them pass.** Expected: `7 passed`.
- [ ] **Step 6: Commit.** `git commit -m "Delivery reader: the reading"`

---

### Task 5: `specification.py`, answers checked against the reading

**Files:**
- Create: `src/gie/delivery/specification.py`
- Test: `tests/delivery/test_specification.py`

**Interfaces:**
- Consumes: the reading dict of Task 4.
- Produces:

```python
SPEC_VERSION = 1
class SpecificationError(ValueError): ...     # message is written for the provider

def build(reading: dict, answers: dict) -> dict
def check(spec: dict, reading: dict) -> None  # raises SpecificationError when the two do not belong together
```

Answers, as the confirmation page will send them:

```
event      an event id
damage     {mode: "values", column, damaged: [..], not_damaged: [..], not_assessed: [..]}
           | {mode: "threshold", column, threshold: number, damaged_when: "at_least" | "at_most"}
           | {mode: "every_row"}
analysed   {mode: "area_file", hdx_resource} | {mode: "rows"} | {mode: "not_stated"}
replaces   a delivery id, or null
```

The specification: exactly the keys `version`, `event`, `file` (`hdx_dataset`,
`hdx_resource`, `layer`, `bytes`, `sha256`), `kind`, `damage`, `analysed` (an area file
gains `hdx_dataset`, `bytes`, `sha256` from the reading), `replaces`.

A column's listed values leave out rows where the value is missing, so the answers cannot
mark them. The rule is fixed and written into the specification: in the modes `values` and
`threshold`, `damage` gains `"missing": "not_assessed"`. A row with no value in the damage
column is never damaged and never analysed. The generic step reads that key and does not
guess.

Checks in `build`: the reading is version 1 and not refused; the event is one of the
reading's choices; the column exists; `values`: the column lists its values, the three lists
are disjoint, name only listed values, and together name every one; `threshold`: the column
has a range and the threshold is a number; `area_file`: the file is one of the reading's
candidates; `every_row` cannot go with `rows`, because the analysed set would then equal the
damaged set. `check` compares `file.sha256`, `file.hdx_resource`, the layer and the column.

- [ ] **Step 1: Write the failing tests** in `tests/delivery/test_specification.py`, on a
  hand-written reading dict `READING` (one layer `buildings`, kind `building_polygons`,
  columns `damaged` with values `{"0": 30, "1": 28, "unknown": 2}` and `score` with range
  `(0.0, 1.0)`, event choices `open-a` and `open-b`, one area candidate).

```python
ANSWERS = {"event": "open-a",
           "damage": {"mode": "values", "column": "damaged", "damaged": ["1"], "not_damaged": ["0"], "not_assessed": ["unknown"]},
           "analysed": {"mode": "area_file", "hdx_resource": AREA_ID}, "replaces": None}

def test_the_specification_has_exactly_its_keys_and_copies_the_checksums():
    s = specification.build(READING, ANSWERS)
    assert set(s) == {"version", "event", "file", "kind", "damage", "analysed", "replaces"}
    assert s["file"] == {"hdx_dataset": DID, "hdx_resource": RID, "layer": "buildings", "bytes": 1234, "sha256": "ab" * 32}
    assert s["analysed"] == {"mode": "area_file", "hdx_dataset": DID, "hdx_resource": AREA_ID, "bytes": 99, "sha256": "cd" * 32}
    assert s["damage"] == {"mode": "values", "column": "damaged", "damaged": ["1"], "not_damaged": ["0"],
                           "not_assessed": ["unknown"], "missing": "not_assessed"}
    specification.check(s, READING)

@pytest.mark.parametrize("change, message", [
    ({"event": "closed-a"}, "not an event that takes deliveries"),
    ({"damage": {"mode": "values", "column": "nope", "damaged": [], "not_damaged": [], "not_assessed": []}}, "no column named nope"),
    ({"damage": {"mode": "values", "column": "damaged", "damaged": ["1"], "not_damaged": ["0"], "not_assessed": []}}, "unknown is not marked"),
    ({"damage": {"mode": "values", "column": "damaged", "damaged": ["1", "0"], "not_damaged": ["0"], "not_assessed": ["unknown"]}}, "0 is marked twice"),
    ({"damage": {"mode": "values", "column": "damaged", "damaged": ["1", "9"], "not_damaged": ["0"], "not_assessed": ["unknown"]}}, "9 is not a value of damaged"),
    ({"damage": {"mode": "values", "column": "score", "damaged": [], "not_damaged": [], "not_assessed": []}}, "score does not list its values"),
    ({"damage": {"mode": "threshold", "column": "damaged", "threshold": 1, "damaged_when": "at_least"}}, "damaged has no numeric range"),
    ({"damage": {"mode": "threshold", "column": "score", "threshold": "high", "damaged_when": "at_least"}}, "threshold must be a number"),
    ({"analysed": {"mode": "area_file", "hdx_resource": "ffffffff-0000-4000-8000-000000000009"}}, "not one of the area files found"),
    ({"damage": {"mode": "every_row"}, "analysed": {"mode": "rows"}}, "cannot also be the analysed set"),
])
def test_an_answer_that_does_not_fit_the_reading_is_refused_and_says_why(change, message):
    with pytest.raises(specification.SpecificationError, match=message):
        specification.build(READING, {**ANSWERS, **change})

def test_a_refused_reading_or_another_version_cannot_be_specified():
    with pytest.raises(specification.SpecificationError, match="was refused"):
        specification.build({**READING, "refused": {"reason": "x", "rule": "file"}, "proposals": None}, ANSWERS)
    with pytest.raises(specification.SpecificationError, match="version 2"):
        specification.build({**READING, "version": 2}, ANSWERS)

def test_a_specification_does_not_belong_to_a_reading_of_another_file():
    s = specification.build(READING, ANSWERS)
    other = {**READING, "file": {**READING["file"], "sha256": "ef" * 32}}
    with pytest.raises(specification.SpecificationError, match="different file"):
        specification.check(s, other)

def test_a_threshold_and_every_row_are_accepted_in_their_own_shape():
    t = specification.build(READING, {**ANSWERS, "damage": {"mode": "threshold", "column": "score", "threshold": 0.5, "damaged_when": "at_least"}})
    assert t["damage"] == {"mode": "threshold", "column": "score", "threshold": 0.5, "damaged_when": "at_least",
                           "missing": "not_assessed"}
    e = specification.build(READING, {**ANSWERS, "damage": {"mode": "every_row"}, "analysed": {"mode": "not_stated"}})
    assert (e["damage"], e["analysed"]) == ({"mode": "every_row"}, {"mode": "not_stated"})
```

- [ ] **Step 2: Run them and see them fail.** Run: `uv run pytest tests/delivery/test_specification.py -q`.
- [ ] **Step 3: Implement `specification.py`.**
- [ ] **Step 4: Run them and see them pass.** Expected: `14 passed` (10 of them from the parametrised test).
- [ ] **Step 5: Commit.** `git commit -m "Delivery specification: a provider's answers, checked against the reading"`

---

### Task 6: the command line

**Files:**
- Create: `pipelines/delivery.py`
- Modify: `pipelines/README.md` (one entry)
- Test: `tests/delivery/test_cli.py`

**Interfaces:**
- Consumes: `reading.read`, `reading.summary`, `specification.build`.
- Produces:

```
uv run python pipelines/delivery.py read LINK [--out reading.json] [--in-this-process]
uv run python pipelines/delivery.py specify --reading reading.json --answers answers.json [--out specification.json]
```

```python
def main(argv: list[str] | None = None) -> int
def child_command(link: str, out: Path) -> list[str]   # [sys.executable, "-I", <this file>, "read", link, "--in-this-process", "--out", str(out)]
```

`read` without `--in-this-process` runs `child_command` with `env={}` and a 10-minute
timeout, then prints the summary of the reading the child wrote. Exit codes: 0 when a
reading was produced, refused or not; 1 when the child failed, with its last error line;
`specify` exits 1 with the `SpecificationError` text.

- [ ] **Step 1: Write the failing tests** in `tests/delivery/test_cli.py`

```python
def test_read_starts_the_reading_in_a_separate_process_with_an_empty_environment(monkeypatch, tmp_path):
    calls = {}
    def run(cmd, **kw):
        calls.update(cmd=cmd, **kw)
        Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps(REFUSED_READING))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(delivery.subprocess, "run", run)
    assert delivery.main(["read", LINK, "--out", str(tmp_path / "r.json")]) == 0
    assert calls["cmd"][:2] == [sys.executable, "-I"] and calls["env"] == {} and "--in-this-process" in calls["cmd"]

def test_read_in_this_process_writes_the_reading_and_prints_the_summary(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(delivery.reading, "read", lambda link: REFUSED_READING)
    assert delivery.main(["read", LINK, "--in-this-process", "--out", str(tmp_path / "r.json")]) == 0
    assert json.loads((tmp_path / "r.json").read_text()) == REFUSED_READING
    assert "Could not be read" in capsys.readouterr().out

def test_a_failed_child_is_an_error_not_a_refusal(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(delivery.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "Traceback\nRuntimeError: disk full"))
    assert delivery.main(["read", LINK, "--out", str(tmp_path / "r.json")]) == 1
    assert "RuntimeError: disk full" in capsys.readouterr().err

def test_specify_writes_the_specification_or_says_what_does_not_fit(tmp_path, capsys):
    (tmp_path / "r.json").write_text(json.dumps(READING)); (tmp_path / "a.json").write_text(json.dumps(ANSWERS))
    assert delivery.main(["specify", "--reading", str(tmp_path / "r.json"), "--answers", str(tmp_path / "a.json"), "--out", str(tmp_path / "s.json")]) == 0
    assert json.loads((tmp_path / "s.json").read_text())["version"] == 1
    (tmp_path / "a.json").write_text(json.dumps({**ANSWERS, "event": "closed-a"}))
    assert delivery.main(["specify", "--reading", str(tmp_path / "r.json"), "--answers", str(tmp_path / "a.json")]) == 1
    assert "not an event that takes deliveries" in capsys.readouterr().err
```

Import the script in the test with `importlib.util.spec_from_file_location`; share `READING`
and `ANSWERS` with Task 5's tests through `conftest.py`.

- [ ] **Step 2: Run them and see them fail.** Run: `uv run pytest tests/delivery/test_cli.py -q`.
- [ ] **Step 3: Implement `pipelines/delivery.py`** and add its entry to `pipelines/README.md`.
- [ ] **Step 4: Run them and see them pass.** Expected: `4 passed`. Then the whole package:
  `uv run pytest tests/delivery -q`, expected `60 passed`, and
  `uv run ruff check src/gie/delivery tests/delivery pipelines/delivery.py`, expected
  `All checks passed!`.
- [ ] **Step 5: Commit.** `git commit -m "Delivery reader: a command line to read a file and to specify a delivery"`

---

### Task 7: the exit test against the inspection record

**Files:**
- Create: `pipelines/check_reader_against_inspection.py`

**Interfaces:**
- Consumes: `reading.read`; the local record (not in the repository) in the main checkout:
  `docs/provider-sign-in/file-inspection-2026-12-07/downloads.tsv` (tab-separated, no header:
  dataset name, file id, file name, download address) and `report.json` (dataset name, then
  `"<file name> | <first 8 of the file id>"`, then a list of records with `driver`, `crs`,
  `rows`, `columns[].col`, `bbox4326`, `mode`).
- Produces:

```
uv run python pipelines/check_reader_against_inspection.py --inspection DIR --expect-cells ID8 [ID8 ...]
```

Before anything is read, it asks HDX for each dataset's current record and compares every
file's `size` and `last_modified` with the stored copy in `hdx-records/<dataset name>.json`.
On any difference it lists the differing files by number and exits 2 without reading
anything: a file that changed is a file that was not opened before, and hand runs open only
files that were. Each reading then runs through `pipelines/delivery.py read`, so in the
separate process with the empty environment, never in this process.

For each file it compares the reading with the record: rows, the column names, the extent
to three decimals, the kind, and, for files with shapes only, the coordinate system (the
record says "none stated" for tables). The record's `mode` text maps to a kind
by its start: "building-sized polygons" to `building_polygons`; "points" to `points`;
"equal-sized cells" to `cells`; "a few large shapes" and "large polygons" to `areas`; "table
with no coordinates" to `table`; "a coloured picture" and "class raster" and "continuous
raster" to `raster`. For a file whose id starts with one of `--expect-cells`, the expected
kind is `cells` whatever the record says. Rasters are compared on kind only. It prints one
line per file, numbered, with no dataset or file names (`file 07: ok` or `file 07: rows 60
!= 61`), then the totals, and exits 1 when any file differs.

- [ ] **Step 1: Write the script.** It imports nothing from `gie.delivery` that opens a
  file: it compares HDX's records itself and reads through the command line of Task 6. This
  is also the first real run of that child process (its tests replace `subprocess.run`).
- [ ] **Step 2: Run it.** The two ids to pass are the two files of the inspection whose
  record has a median area between 1,800 and 1,900 m2. Expected: `28 files: 28 ok` and exit
  code 0.
- [ ] **Step 3: Where a file differs,** decide whether the record or the reader is right.
  Fix the reader with a failing test first in the task that owns the rule, or record the
  difference and its cause in the pull request's description. Re-run until every difference
  is fixed or explained.
- [ ] **Step 4: Commit.** `git commit -m "Delivery reader: exit test against the 2026-12-07 inspection record"`

---

## After the last task

Open a pull request from `feat/delivery-reader` to `main`. Its description gives the test
count, the exit test's totals (counts only, no provider names) and any explained difference.
Nothing in this slice runs in any workflow or changes any existing module.
