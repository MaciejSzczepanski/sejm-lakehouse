"""The API's documentation (OpenAPI): a copy a day in the landing zone, to see what changed.

The answers themselves are not compared with the schemas of the ingestion: a field that is not
in a schema is left out without a word. This comparison is what tells that there is a new one.
"""

import json
from collections.abc import Iterator
from datetime import date
from typing import Any

from sejm.ingestion.client import SejmApiClient
from utils.landing import landing_path, write_landing_file

FOLDER = "sejm/api_documentation"


def fetch_documentation(client: SejmApiClient) -> dict[str, Any]:
    return client.fetch_data("openapi", params={"format": "JSON"}).json()


def save(documentation: dict[str, Any], day: date) -> None:
    content = json.dumps(documentation, ensure_ascii=False, indent=1)
    write_landing_file(f"{FOLDER}/{day}.json", content.encode())


def latest_before(day: date) -> tuple[str, dict[str, Any]] | None:
    """The last copy from before `day` and its date: yesterday's, or older if a day was missed."""
    earlier = [
        path
        for path in sorted((landing_path() / FOLDER).glob("*.json"))
        if path.stem < str(day)
    ]
    return (earlier[-1].stem, json.loads(earlier[-1].read_text())) if earlier else None


def _type(schema: dict[str, Any]) -> str:
    """A type in a few words: "string date", "list of Bill", "one of NO, YES"."""
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "allOf" in schema:
        return " and ".join(_type(part) for part in schema["allOf"])
    if "enum" in schema:
        return "one of " + ", ".join(schema["enum"])
    if "items" in schema:
        return f"list of {_type(schema['items'])}"
    words = [schema.get("type", "anything"), schema.get("format", "")]
    if "maximum" in schema:
        words.append(f"up to {schema['maximum']}")
    return " ".join(word for word in words if word)


def _references(node: Any) -> Iterator[str]:
    """Names of the schemas mentioned anywhere in a part of the documentation."""
    if isinstance(node, dict):
        if "$ref" in node:
            yield _type(node)
        for value in node.values():
            yield from _references(value)
    elif isinstance(node, list):
        for value in node:
            yield from _references(value)


def describe(documentation: dict[str, Any]) -> dict[str, dict[str, str]]:
    """By endpoint, the type of its every parameter and of every field it may answer with."""
    schemas = documentation["components"]["schemas"]
    # Nothing refers to the types of a stage (ProcessStageVoting, ...): they count as used
    # wherever the schema is that their name starts with (ProcessStage).
    unused = schemas.keys() - set(_references(documentation))

    endpoints = {}
    for path, operations in documentation["paths"].items():
        operation = operations["get"]
        types = {
            f"?{parameter['name']}": _type(parameter["schema"])
            for parameter in operation.get("parameters", [])
        }
        names, to_visit = set(), list(_references(operation))
        while to_visit:
            name = to_visit.pop()
            if name in names:
                continue
            names.add(name)
            to_visit += _references(schemas[name])
            to_visit += [variant for variant in unused if variant.startswith(name)]
        for name in names:
            fields = schemas[name].get("properties")
            if fields is None:
                types[name] = _type(schemas[name])
            else:
                types |= {f"{name}.{f}": _type(schema) for f, schema in fields.items()}
        endpoints[path] = types
    return endpoints


def compare(before: dict[str, Any], now: dict[str, Any]) -> dict[str, list[str]]:
    """What changed between two copies, by endpoint."""
    old, new = describe(before), describe(now)
    changes = {}
    for path in sorted(old.keys() | new.keys()):
        if path not in old or path not in new:
            changes[path] = ["new endpoint" if path in new else "endpoint gone"]
            continue
        was, is_ = old[path], new[path]
        lines = [
            f"{name}: new ({is_[name]})"
            if name not in was
            else f"{name}: gone (was {was[name]})"
            if name not in is_
            else f"{name}: {was[name]} -> {is_[name]}"
            for name in sorted(was.keys() | is_.keys())
            if was.get(name) != is_.get(name)
        ]
        if lines:
            changes[path] = lines
    return changes
