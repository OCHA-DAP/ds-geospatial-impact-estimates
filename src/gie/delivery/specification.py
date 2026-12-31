"""The specification of a delivery: a provider's answers, checked against the reading.

The specification is the whole of what the pipeline needs to know about a delivery, and it takes
the place of the adapter that used to be written per provider. ``build`` makes one from a reading
and the answers the confirmation page sends, and refuses any answer that does not fit the
reading, with a reason written for the provider. It holds no person's name or address.

    specification
      version     1
      event       the event's id
      file        source "hdx": hdx_dataset, hdx_resource | source "stored": path (a copy kept in
                  storage, such as one an adapter reads); then layer, bytes, sha256
      kind        as the reader found it
      ids         {column} the column that holds reference-building ids, or null: the reader's
                  proposal unless the answers name another column or say null. The provider is
                  not asked about it; the rows fall back to their shapes when the ids match too
                  few buildings
      damage      {mode: "values", column, damaged: [..], not_damaged: [..], not_assessed: [..],
                   missing: "not_assessed"}
                  | {mode: "threshold", column, threshold, damaged_when, missing: "not_assessed"}
                  | {mode: "every_row"}
      analysed    {mode: "area_file", source, hdx_dataset and hdx_resource | path, bytes, sha256}
                  | {mode: "rows"} | {mode: "not_stated"}
      relation    {how: "starts"} | {how: "updates" | "replaces", line: <the line's id>}
                  how this delivery relates to the organisation's earlier ones for the event
                  (docs/superpowers/specs/2026-12-08-delivery-versions-design.md). It is the
                  provider's statement; the reviewer's decision is recorded with the review.

``missing`` is a fixed rule, written down so that nothing has to guess: a row with no value in
the damage column is not assessed. It is never damaged and never in the analysed set.
"""

from __future__ import annotations

import math

from gie.delivery.text import value_text

SPEC_VERSION = 1
READING_VERSION = 1  # the version of the reading this code builds from
MARKS = ("damaged", "not_damaged", "not_assessed")
DAMAGE_MODES = ("values", "threshold", "every_row")
ANALYSED_MODES = ("area_file", "rows", "not_stated")
DIRECTIONS = ("at_least", "at_most")
RELATIONS = ("starts", "updates", "replaces")


class SpecificationError(ValueError):
    """An answer does not fit the reading. The message is written for the provider."""


def _column(reading: dict, name: object) -> dict:
    for column in reading["layers"][0]["columns"]:
        if column["name"] == name:
            return column
    raise SpecificationError(f"the file has no column named {name}")


def _damage(reading: dict, answer: object) -> dict:
    if not isinstance(answer, dict):
        raise SpecificationError(f"damage must be given as a set of fields, not as {answer!r}")
    mode = answer.get("mode")
    if mode == "every_row":
        return {"mode": "every_row"}
    if mode == "values":
        column = _column(reading, answer.get("column"))
        listed = column["values"]
        if listed == {}:
            raise SpecificationError(f"every value of {column['name']} is missing")
        if not listed:
            raise SpecificationError(
                f"{column['name']} does not list its values: it holds too many different ones to "
                "mark each. Choose a threshold instead"
            )
        marks = {}
        for mark in MARKS:
            chosen = answer.get(mark, [])
            if not isinstance(chosen, list):
                raise SpecificationError(f"{mark} must be a list of values, not {chosen!r}")
            marks[mark] = [value_text(v) for v in chosen]  # written as the reading writes them
        marked: dict[str, str] = {}
        for mark, chosen in marks.items():
            for value in chosen:
                if value not in listed:
                    raise SpecificationError(f"{value} is not a value of {column['name']}")
                if value in marked:
                    raise SpecificationError(f"{value} is marked twice in {column['name']}")
                marked[value] = mark
        for value in listed:
            if value not in marked:
                raise SpecificationError(
                    f"{value} is not marked: every value of {column['name']} has to be damaged, "
                    "not damaged or not assessed"
                )
        return {"mode": "values", "column": column["name"], **marks, "missing": "not_assessed"}
    if mode == "threshold":
        column = _column(reading, answer.get("column"))
        if not column["range"]:
            raise SpecificationError(
                f"{column['name']} has no numeric range, so a threshold cannot be set on it"
            )
        value = answer.get("threshold")
        is_number = isinstance(value, int | float) and not isinstance(value, bool)
        if not is_number or math.isnan(value) or math.isinf(value):
            raise SpecificationError(f"the threshold must be a number, not {value!r}")
        low, high = column["range"]
        if not low <= value <= high:
            raise SpecificationError(
                f"the threshold {value:g} is outside the range of {column['name']} "
                f"({low:g} to {high:g}): every row, or none, would count as damaged"
            )
        when = answer.get("damaged_when")
        if when not in DIRECTIONS:
            raise SpecificationError(f"damaged_when must be one of {', '.join(DIRECTIONS)}")
        return {
            "mode": "threshold",
            "column": column["name"],
            "threshold": value,
            "damaged_when": when,
            "missing": "not_assessed",
        }
    raise SpecificationError(f"damage mode must be one of {', '.join(DAMAGE_MODES)}")


def _analysed(reading: dict, answer: object, damage: dict) -> dict:
    if not isinstance(answer, dict):
        raise SpecificationError(f"analysed must be given as a set of fields, not as {answer!r}")
    mode = answer.get("mode")
    if mode == "not_stated":
        return {"mode": "not_stated"}
    if mode == "rows":
        # the rows are the analysed set only if some of them are buildings found NOT damaged
        if damage["mode"] == "every_row" or (
            damage["mode"] == "values" and not damage["not_damaged"]
        ):
            raise SpecificationError(
                "when no row is a building found not damaged, the rows cannot also be the "
                "analysed set: every analysed building would be damaged. Choose an area file, or "
                "not stated"
            )
        return {"mode": "rows"}
    if mode == "area_file":
        for found in reading["proposals"]["analysed"]["candidates"]:
            if found.get("source") == "stored":
                if answer.get("path") is not None and found["path"] == answer.get("path"):
                    where = {"source": "stored", "path": found["path"]}
                    return {
                        "mode": "area_file",
                        **where,
                        "bytes": found["bytes"],
                        "sha256": found["sha256"],
                    }
            elif (
                answer.get("hdx_resource") is not None
                and found["hdx_resource"] == answer.get("hdx_resource")
                # and the same layer of it, when the answer names one
                and (found.get("member"), found.get("layer"))
                == (answer.get("member"), answer.get("layer"))
            ):
                where = {
                    "source": "hdx",
                    "hdx_dataset": reading["file"]["hdx_dataset"],
                    "hdx_resource": found["hdx_resource"],
                }
                if found.get("layer") is not None:
                    where |= {"layer": found["layer"]}
                    if found.get("member") is not None:
                        where |= {"member": found["member"]}
                return {
                    "mode": "area_file",
                    **where,
                    "bytes": found["bytes"],
                    "sha256": found["sha256"],
                }
        raise SpecificationError("that file is not one of the area files found beside this file")
    raise SpecificationError(f"analysed mode must be one of {', '.join(ANALYSED_MODES)}")


def _where(file: dict) -> dict:
    """Where the delivery's file is: its two HDX ids, or its path in storage."""
    if file.get("source") == "stored":
        return {"source": "stored", "path": file["path"]}
    return {
        "source": "hdx",
        "hdx_dataset": file["hdx_dataset"],
        "hdx_resource": file["hdx_resource"],
    }


def _ids(reading: dict, answers: dict) -> dict | None:
    if "ids" not in answers:  # the provider is not asked: the reader's proposal stands
        column = reading["proposals"]["ids"]["column"]
        return {"column": column} if column else None
    answer = answers["ids"]
    if answer is None:
        return None
    if not isinstance(answer, str):
        raise SpecificationError(f"ids must name a column, not {answer!r}")
    return {"column": _column(reading, answer)["name"]}


def _relation(answer: object) -> dict:
    how = answer.get("how") if isinstance(answer, dict) else None
    if how not in RELATIONS:
        raise SpecificationError(
            f"relation must say how this delivery relates to earlier ones: {', '.join(RELATIONS)}"
        )
    line = answer.get("line")
    if how == "starts":
        if line is not None:
            raise SpecificationError("a delivery that starts a line cannot name another line")
        return {"how": "starts"}
    if not (isinstance(line, str) and line):
        raise SpecificationError(f"a delivery that {how} a line needs the line it {how}")
    return {"how": how, "line": line}


def build(reading: dict, answers: dict) -> dict:
    """The specification for these answers. Raises SpecificationError for the first answer that
    does not fit the reading. Neither argument is changed."""
    if reading.get("version") != READING_VERSION:
        raise SpecificationError(
            f"this reading is version {reading.get('version')}, and a specification is built "
            f"from version {READING_VERSION}: read the file again"
        )
    if reading.get("refused"):
        raise SpecificationError(
            f"the file was refused: {reading['refused']['reason']}. There is nothing to specify"
        )
    event = answers.get("event")
    if event not in [choice["id"] for choice in reading["proposals"]["event"]["choices"]]:
        raise SpecificationError(f"{event} is not an event that takes deliveries")
    damage = _damage(reading, answers.get("damage"))
    analysed = _analysed(reading, answers.get("analysed"), damage)
    relation = _relation(answers.get("relation"))
    ids = _ids(reading, answers)
    layer = reading["layers"][0]
    # The layer the provider picked, when they picked one: the reading has to be of that layer.
    pick = answers.get("layer")
    if pick is not None:
        named = (pick.get("member"), pick.get("name")) if isinstance(pick, dict) else None
        if named != (reading["file"].get("member"), reading["file"].get("layer")):
            raise SpecificationError(
                "the file was read as another layer than the one that was picked: read it again"
            )
    member = reading["file"].get("member")
    return {
        "version": SPEC_VERSION,
        "event": event,
        "file": {
            **_where(reading["file"]),
            **({} if member is None else {"member": member}),
            "layer": layer["name"],
            "bytes": reading["file"]["bytes"],
            "sha256": reading["file"]["sha256"],
        },
        "kind": layer["kind"],
        "damage": damage,
        "analysed": analysed,
        "relation": relation,
        "ids": ids,
    }


def check(spec: dict, reading: dict) -> None:
    """Raise SpecificationError unless this specification belongs to this reading: the same file,
    by its checksum and where it is, with the layer and the column the specification names."""
    file = reading["file"]  # a refused reading's file can hold no more than its HDX id
    place = {k: v for k, v in spec["file"].items() if k in ("source", "path", "hdx_resource")}
    here = {"source": file.get("source", "hdx"), "path": file.get("path")}
    here["hdx_resource"] = file.get("hdx_resource")
    same = spec["file"]["sha256"] == file.get("sha256") and place == {k: here[k] for k in place}
    if not same:
        raise SpecificationError(
            "this specification was confirmed for a different file: the checksum does not match"
        )
    if spec["file"]["layer"] not in [layer["name"] for layer in reading["layers"]]:
        raise SpecificationError(f"the file has no layer named {spec['file']['layer']}")
    if "column" in spec["damage"]:
        _column(reading, spec["damage"]["column"])
