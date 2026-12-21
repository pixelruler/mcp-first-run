"""Offline release gate for the observed, advertised MCP contract.

This is a directional contract diff (old client, new server), not a general
JSON Schema subsumption solver or a guarantee about execution behavior.
"""

from __future__ import annotations

import math

_TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}
_ANNOTATIONS = {"title", "description", "examples", "$comment"}
_VALIDATORS = {"type", "enum", "required", "properties", "additionalProperties", "items"}
_MAX_FINDINGS = 512


class _Invalid(ValueError):
    pass


def _json_key(value, depth=0):
    """JSON equality, separating booleans from numbers; reject non-JSON."""
    if depth > 64:
        raise _Invalid()
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("boolean", value)
    if isinstance(value, int) or (isinstance(value, float) and math.isfinite(value)):
        return ("number", value)
    if isinstance(value, str):
        return ("string", value)
    if isinstance(value, list):
        return ("array", tuple(_json_key(x, depth + 1) for x in value))
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return ("object", tuple((k, _json_key(value[k], depth + 1)) for k in sorted(value)))
    raise _Invalid()


def _path(base, *parts):
    return base + "".join("/" + str(x).replace("~", "~0").replace("/", "~1") for x in parts)


class _Report:
    def __init__(self):
        self.rows = []
        self.severity = set()
        self.omitted = 0

    def add(self, code, severity, path, message):
        self.severity.add(severity)
        if len(self.rows) >= _MAX_FINDINGS:
            self.omitted += 1
            return
        self.rows.append(dict(code=code, severity=severity, path=path,
                              message=message, evidence="comparison"))

    def result(self):
        if self.omitted:
            self.rows.append(dict(code="findings.truncated", severity="info", path="",
                                  message=f"{self.omitted} more findings omitted.",
                                  evidence="comparison"))
        return dict(schema_version=1, command="compare", evidence="comparison",
                    status=("fail" if "error" in self.severity else
                            "unknown" if "warning" in self.severity else "pass"),
                    findings=sorted(self.rows, key=lambda x: (x["path"], x["code"])))


def _string_set(values, *, nonempty=False):
    if not isinstance(values, list) or (nonempty and not values):
        raise _Invalid()
    if not all(isinstance(v, str) for v in values) or len(set(values)) != len(values):
        raise _Invalid()
    return set(values)


def _types(schema):
    raw = schema.get("type")
    if "type" not in schema:
        return _TYPES
    types = _string_set(raw if isinstance(raw, list) else [raw], nonempty=True)
    if not types <= _TYPES:
        raise _Invalid()
    # JSON Schema numbers include integers, not vice versa.
    return types | ({"integer"} if "number" in types else set())


def _enum(schema):
    if "enum" not in schema:
        return None
    raw = schema["enum"]
    if not isinstance(raw, list) or not raw:
        raise _Invalid()
    values = set(map(_json_key, raw))
    if len(values) != len(raw):
        raise _Invalid()
    return values


def _validate_schema(s, depth=0):
    if depth > 64:
        raise _Invalid()
    if isinstance(s, bool):
        return
    if not isinstance(s, dict):
        raise _Invalid()
    _types(s)
    _enum(s)
    _string_set(s.get("required", []))
    props = s.get("properties", {})
    if not isinstance(props, dict):
        raise _Invalid()
    for child in props.values():
        _validate_schema(child, depth + 1)
    for key in ("additionalProperties", "items"):
        if key in s:
            _validate_schema(s[key], depth + 1)


def _manifest(m):
    _json_key(m)
    if (not isinstance(m, dict) or type(m.get("schema_version")) is not int
            or m["schema_version"] != 1 or m.get("command") != "probe"
            or m.get("evidence") != "observed" or m.get("status") != "pass"
            or not isinstance(m.get("protocol_version"), str) or not m["protocol_version"]
            or not isinstance(m.get("server"), dict)
            or (m["server"] and (not isinstance(m["server"].get("name"), str) or not m["server"]["name"]))
            or (not m["server"] and m["protocol_version"] != "2026-07-28")
            or not isinstance(m.get("counts", {}), dict)
            or any(type(v) is not int or v < 0 for v in m.get("counts", {}).values())
            or not isinstance(m.get("capabilities"), dict)
            or not isinstance(m.get("tools"), list)):
        raise _Invalid()
    by_name = {}
    for tool in m["tools"]:
        if (not isinstance(tool, dict) or not isinstance(tool.get("name"), str)
                or not tool["name"] or tool["name"] in by_name
                or not isinstance(tool.get("inputSchema"), dict)
                or tool["inputSchema"].get("type") != "object"):
            raise _Invalid()
        _validate_schema(tool["inputSchema"])
        by_name[tool["name"]] = tool
    return by_name


def _capabilities(a, b, path, r):
    for key in sorted(a.keys() | b.keys()):
        p = _path(path, key)
        if key not in a:
            r.add("capability.added", "info", p, "Capability field added.")
        elif key not in b:
            r.add("capability.removed", "error", p, "Previously advertised capability field removed.")
        elif _json_key(a[key]) == _json_key(b[key]):
            continue
        elif isinstance(a[key], dict) and isinstance(b[key], dict):
            _capabilities(a[key], b[key], p, r)
        elif a[key] is True and b[key] is False:
            r.add("capability.disabled", "error", p, "Previously enabled capability disabled.")
        elif a[key] is False and b[key] is True:
            r.add("capability.enabled", "info", p, "Capability enabled.")
        else:
            r.add("capability.changed", "warning", p, "Capability changed; review its semantics.")


def _has_indirect_schema(s):
    # An unchanged sibling may point at the changed part through a local or
    # external reference. Short-circuiting identical siblings alone is unsound.
    if isinstance(s, dict):
        if {"$ref", "$dynamicRef", "$recursiveRef"} & set(s):
            return True
        return any(_has_indirect_schema(v) for v in s.values())
    return isinstance(s, list) and any(_has_indirect_schema(v) for v in s)


def _schema(a, b, path, r):
    if _json_key(a) == _json_key(b):
        return
    # Boolean schemas are supported for child schemas, including array items.
    if a is False or b is True:
        r.add("schema.widened", "info", path, "This schema permits at least its previous inputs.")
        return
    if b is False or a is True:
        if a is True and isinstance(b, dict) and not (set(b) - _ANNOTATIONS):
            return
        r.add("schema.constraint.changed", "warning", path, "Unrestricted or never-valid schema changed; review inputs.")
        return
    # Unknown applicators can invert otherwise safe changes (for example 'not',
    # or a local $ref into properties). Do not assert safety in that case.
    unsupported = (set(a) | set(b)) - _VALIDATORS - _ANNOTATIONS
    for k in sorted(unsupported):
        r.add("schema.keyword.review", "warning", _path(path, k),
              "Changed schema uses a keyword outside the supported comparison subset.")

    at, bt = _types(a), _types(b)
    if not at <= bt:
        r.add("schema.type.narrowed", "error", _path(path, "type"), "A previously advertised input type is no longer listed.")
    elif at != bt:
        r.add("schema.type.widened", "info", _path(path, "type"), "Additional input types are allowed.")
    ae, be = _enum(a), _enum(b)
    if be is not None and (ae is None or not ae <= be):
        r.add("schema.enum.narrowed", "error", _path(path, "enum"), "An enum was introduced or previously listed values were removed.")
    elif ae != be:
        r.add("schema.enum.widened", "info", _path(path, "enum"), "An enum was widened or removed.")

    ar, br = set(a.get("required", [])), set(b.get("required", []))
    for k in sorted(br - ar):
        r.add("schema.required.added", "error", _path(path, "properties", k), "Previously non-required input is now required.")
    for k in sorted(ar - br):
        r.add("schema.required.removed", "info", _path(path, "properties", k), "Input is no longer required.")

    ap, bp = a.get("properties", {}), b.get("properties", {})
    aa, ba = a.get("additionalProperties", True), b.get("additionalProperties", True)
    for k in sorted(ap.keys() | bp.keys()):
        p = _path(path, "properties", k)
        if k in ap and k in bp:
            _schema(ap[k], bp[k], p, r)
        elif k in bp:
            if k in br - ar:
                continue
            if aa is False or bp[k] is True or _json_key(aa) == _json_key(bp[k]):
                r.add("schema.property.added", "info", p, "New property accepts at least its previous contract.")
            else:
                # Even an optional declaration can reject values once allowed
                # via additionalProperties. Compare the old effective schema.
                _schema(aa, bp[k], p, r)
        else:
            if ba is False:
                r.add("schema.property.removed", "error", p, "Previously declared input is no longer allowed.")
            else:
                r.add("schema.property.undeclared", "warning", p, "Input is no longer declared; accepting extra keys does not prove it is honored.")

    if _json_key(aa) != _json_key(ba):
        p = _path(path, "additionalProperties")
        if aa is True and ba is False:
            r.add("schema.extras.closed", "error", p, "Previously open object now forbids undeclared keys.")
        else:
            _schema(aa, ba, p, r)
    ai, bi = a.get("items", True), b.get("items", True)
    _schema(ai, bi, _path(path, "items"), r)


def compare(before: dict, after: dict) -> dict:
    """Compare two completed local discovery reports without starting a server."""
    r = _Report()
    tables = []
    for label, data in (("before", before), ("after", after)):
        try:
            tables.append(_manifest(data))
        except (_Invalid, RecursionError):
            tables.append(None)
            r.add("snapshot.invalid", "warning", _path("", label),
                  "Expected a valid, completed schema-v1 observed discovery report.")
    if None in tables:
        return r.result()
    old, new = tables
    if before["protocol_version"] != after["protocol_version"]:
        r.add("protocol.changed", "error", "/protocol_version", "Negotiated protocol version changed; verify clients before updating the baseline.")
    if before["server"].get("name") != after["server"].get("name"):
        r.add("server.identity.changed", "warning", "/server/name", "Server name changed; confirm that the baselines describe the intended server.")
    _capabilities(before["capabilities"], after["capabilities"], "/capabilities", r)
    for kind in ("prompts", "resources"):
        if before.get("counts", {}).get(kind) != after.get("counts", {}).get(kind):
            r.add("inventory.count.changed", "warning", _path("/counts", kind),
                  "Inventory count changed; names are not captured for this kind.")
    for name in sorted(old.keys() | new.keys()):
        p = _path("/tools", name)
        if name not in new:
            r.add("tool.removed", "error", p, "Previously advertised tool removed.")
        elif name not in old:
            r.add("tool.added", "info", p, "New tool advertised.")
        else:
            for key in sorted(old[name].keys() | new[name].keys()):
                if key in {"name", "inputSchema"}:
                    continue
                if (key not in old[name] or key not in new[name]
                        or _json_key(old[name][key]) != _json_key(new[name][key])):
                    r.add("tool.metadata.changed", "warning", _path(p, key),
                          "Tool metadata changed; review client selection and behavior.")
            a, b = old[name]["inputSchema"], new[name]["inputSchema"]
            sp = _path(p, "inputSchema")
            if _json_key(a) != _json_key(b) and (_has_indirect_schema(a) or _has_indirect_schema(b)):
                r.add("schema.keyword.review", "warning", sp,
                      "Changed schema contains references; their effects require review.")
            _schema(a, b, sp, r)
    return r.result()
