import copy
import itertools
import json
import unittest

from mcp_first_run.compare import compare


def snap(schema=None):
    return {
        "schema_version": 1, "command": "probe", "evidence": "observed", "status": "pass",
        "protocol_version": "2025-11-25", "server": {"name": "fixture", "version": "1"},
        "capabilities": {"tools": {"listChanged": True}},
        "tools": [{"name": "lookup", "inputSchema": schema if schema is not None else {"type": "object"}}],
        "findings": [],
    }


def object_with(k, s):
    return {"type": "object", "properties": {k: s}}


def findings(result):
    return {f["code"] for f in result["findings"]}


class CompareTests(unittest.TestCase):
    def checked(self, a, b, expected, code=None):
        a0, b0 = copy.deepcopy(a), copy.deepcopy(b)
        result = compare(a, b)
        self.assertEqual(result["status"], expected, result)
        self.assertEqual(result["command"], "compare")
        self.assertEqual(result["evidence"], "comparison")
        self.assertEqual(result["schema_version"], 1)
        if code:
            self.assertIn(code, findings(result))
        self.assertEqual((a, b), (a0, b0))
        return result

    def test_same_server_version_can_change(self):
        a, b = snap(), snap()
        b["server"]["version"] = "2"
        r = self.checked(a, b, "pass")
        self.assertEqual(r["findings"], [])

    def test_protocol_and_capability(self):
        a, b = snap(), snap()
        b["protocol_version"] = "2025-06-18"
        self.checked(a, b, "fail", "protocol.changed")
        b = snap()
        b["capabilities"] = {}
        self.checked(a, b, "fail", "capability.removed")
        b["capabilities"] = {"tools": {"listChanged": False}}
        self.checked(a, b, "fail", "capability.disabled")

    def test_tools_rename_and_remove(self):
        a, b = snap(), snap()
        b["tools"][0]["name"] = "renamed"
        r = self.checked(a, b, "fail", "tool.removed")
        self.assertIn("tool.added", findings(r))

    def test_new_additive_tool(self):
        a, b = snap(), snap()
        a["tools"] = []
        self.checked(a, b, "pass", "tool.added")

    def test_required_key(self):
        a, b = snap(), snap()
        b["tools"][0]["inputSchema"]["required"] = ["mode"]
        self.checked(a, b, "fail", "schema.required.added")
        self.checked(b, a, "pass", "schema.required.removed")

    def test_optional_key_closed_vs_open(self):
        a, b = snap({"type":"object","additionalProperties":False}), snap()
        b["tools"][0]["inputSchema"] = dict(a["tools"][0]["inputSchema"], properties={"mode":{"type":"string"}})
        self.checked(a, b, "pass", "schema.property.added")
        self.checked(snap(), snap(object_with("mode", {"type":"string"})), "unknown")

    def test_narrowing_in_an_array_and_boolean_logic(self):
        a = snap(object_with("entries", {"type":"array", "items":{"type":["string","integer"]}}))
        b = snap(object_with("entries", {"type":"array", "items":{"type":"string"}}))
        r = self.checked(a,b,"fail","schema.type.narrowed")
        self.assertEqual(r["findings"][0]["path"], "/tools/lookup/inputSchema/properties/entries/items/type")
        self.checked(b, a, "pass", "schema.type.widened")

    def test_numeric_subtyping(self):
        integer = snap(object_with("n", {"type":"integer"}))
        number = snap(object_with("n", {"type":"number"}))
        self.checked(integer, number, "pass", "schema.type.widened")
        self.checked(number, integer, "fail", "schema.type.narrowed")

    def test_enum_json_equality_no_value_leak(self):
        a = snap(object_with("q", {"enum": [1, False, "secret-fixture"]}))
        b = snap(object_with("q", {"enum": [False, 1.0]}))
        r = self.checked(a, b, "fail", "schema.enum.narrowed")
        self.assertNotIn("secret-fixture", json.dumps(r))
        self.checked(b, snap(object_with("q", {"enum": [False, True]})), "fail","schema.enum.narrowed")
        self.checked(b, snap(object_with("q", {"enum": [1, False]})), "pass")

    def test_default_and_unknown_composition_are_not_proven(self):
        a = snap(object_with("s", {"type":"string","default":"A"}))
        b = snap(object_with("s", {"type":"string","default":"B"}))
        self.checked(a, b, "unknown", "schema.keyword.review")
        a, b = snap(), snap()
        b["tools"][0]["inputSchema"]["oneOf"] = [{"required": ["a"]}, {"required":["b"]}]
        self.checked(a, b, "unknown", "schema.keyword.review")

    def test_unchanged_unsupported_sibling_can_reference_a_changed_sibling(self):
        a = snap({"type":"object", "additionalProperties":False, "properties":{
            "left":{"not":{"$ref":"#/properties/right"}}, "right":{"type":"integer"}}})
        b = copy.deepcopy(a)
        b["tools"][0]["inputSchema"]["properties"]["right"]["type"] = "number"
        self.checked(a, b, "unknown", "schema.keyword.review")

    def test_non_contract_annotation_is_not_a_validator(self):
        a = snap({"type":"object","description":"Old"})
        b = snap({"type":"object","description":"New"})
        self.checked(a, b, "pass")

    def test_malformed_duplicate_and_incomplete_snapshots(self):
        a = snap()
        for k, v in [("tools", None), ("tools", a["tools"]*2), ("protocol_version", ""),
                     ("status", "fail"), ("schema_version", True), ("command", "compare"),
                     ("evidence", "inferred"), ("capabilities", [])]:
            with self.subTest(k=k):
                self.checked(a, dict(a, **{k:v}), "unknown", "snapshot.invalid")
        for s in [{"type":"array"}, {"type":"object","required":"x"}, {"type":"object","enum":[]},
                  {"type":"object","properties":{"k":{"type":"tortoise"}}}]:
            self.checked(a, snap(s), "unknown", "snapshot.invalid")

    def test_order_pointer_escaping_error_over_unknown(self):
        a, b = snap(), snap()
        a["tools"] = [dict(a["tools"][0], name=x) for x in ["b~c", "a/b", "keep"]]
        b["tools"][0]["name"] = "keep"
        b["tools"][0]["description"] = "review me"
        expected = self.checked(a, b, "fail", "tool.metadata.changed")
        for perm in itertools.permutations(a["tools"]):
            self.assertEqual(compare(dict(a, tools=list(perm)), b), expected)
        self.assertIn("/tools/a~1b", {f["path"] for f in expected["findings"]})
        self.assertIn("/tools/b~0c", {f["path"] for f in expected["findings"]})

    def test_large_report_bounded_but_final_severity_preserved(self):
        a, b = snap(), snap()
        b["tools"] = [dict(b["tools"][0], name=f"A{i:04d}") for i in range(520)]
        r = self.checked(a, b, "fail", "findings.truncated")
        self.assertLessEqual(len(r["findings"]), 513)

    def test_current_discovery_can_omit_identity(self):
        a = dict(snap(), server={}, protocol_version="2026-07-28")
        self.checked(a, a, "pass")
        self.checked(a, dict(a, server={"name":"new","version":"1"}), "unknown","server.identity.changed")
        self.checked(dict(snap(), server={}), snap(), "unknown", "snapshot.invalid")

    def test_counts_without_names_flag_review(self):
        a = dict(snap(), counts={"prompts": 5})
        self.checked(a, dict(a, counts={"prompts": 4}), "unknown", "inventory.count.changed")

    def test_passes_preserve_acceptance_on_finite_object_domain(self):
        # Independent small acceptance oracle, not a second full schema validator.
        fields = [None, {}, {"type":"integer"}, {"type":"number"}, {"type":"string"}]
        values = [{}, {"extra": 1}, {"q": "s"}, {"q": 1}, {"q": 1.5}, {"q": None}, {"q": True}]
        configs = list(itertools.product(range(len(fields)), (False, True), (False, True)))

        def schema(config):
            field, required, closed = config
            s = dict(type="object", additionalProperties=not closed)
            if field:
                s["properties"] = {"q": fields[field]}
            if required:
                s["required"] = ["q"]
            return s

        def accepts(config, obj):
            field, required, closed = config
            if required and "q" not in obj:
                return False
            if closed and any(k != "q" or not field for k in obj):
                return False
            if "q" not in obj or field < 2:
                return True
            v = obj["q"]
            return (type(v) is int if field == 2 else
                    type(v) in (int,float) if field == 3 else isinstance(v,str))

        for before, after in itertools.product(configs, repeat=2):
            result = compare(snap(schema(before)), snap(schema(after)))
            if result["status"] == "pass":
                for value in values:
                    self.assertFalse(accepts(before,value) and not accepts(after,value),
                                     (before,after,value,result))
