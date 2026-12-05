"""tool_lint: find Composio tool schemas whose own examples or defaults break their own rules.

An agent reads a tool's input schema and very often copies the example values. When the
example contradicts the schema (a value outside the enum, a string that fails the pattern,
a number given as text), the agent's call is rejected. These checks need no account and no
model: they only compare a schema with itself.

Usage
  python tool_lint.py raw/                 # lint tool JSON files already fetched (fetch_all.py)
  python tool_lint.py --live gmail outlook # fetch these toolkits now (needs COMPOSIO_API_KEY, read access)

Output: findings.json (one row per finding) and a summary on stdout. Exit code 1 if any
"breaks" finding is present, so it can run as a CI gate.
"""
import glob, json, os, re, sys, collections

# severity "breaks": following the schema's own example/default produces an invalid call.
# severity "warn":   likely to mislead an agent, but a call may still succeed.
RULES = {
    "example_not_in_enum":    ("breaks", "Example value is not one of the allowed values"),
    "default_not_in_enum":    ("breaks", "Default value is not one of the allowed values"),
    "example_fails_pattern":  ("breaks", "Example string does not match the parameter's pattern"),
    "example_wrong_type":     ("breaks", "Example has the wrong type (for example a number given as text)"),
    "example_out_of_range":   ("breaks", "Example is outside the minimum/maximum or length limits"),
    "required_missing":       ("breaks", "A required parameter is not defined in the schema"),
    "description_vs_enum":    ("breaks", "The description lists values the allowed list rejects"),
    "example_not_json":       ("breaks", "Object/list example is not valid JSON (for example Python quotes)"),
    "example_number_vs_text": ("warn",   "Example is a number where text is expected, or the reverse"),
    "example_stringified":    ("warn",   "Example is the right value written as text (for example \"true\" for a boolean)"),
    "array_example_is_item":  ("warn",   "List parameter whose example is a single item, not a list"),
    "no_param_description":   ("warn",   "Parameter has no description"),
}

TYPES = {"string": str, "boolean": bool, "array": list, "object": dict}


def type_ok(ty, v):
    if v is None:
        return False
    if ty == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if ty == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if ty in TYPES:
        return isinstance(v, TYPES[ty])
    return True  # unknown or missing type: don't judge


LIST_RX = re.compile(r"(?:one of|choose from|options are|valid values(?: are)?|allowed values(?: are)?|accepted values(?: are)?)\s*[:\-]?\s*([^.;\n]{3,300})", re.I)


def described_values(desc):
    """Values a description enumerates, e.g. 'Choose from: room, workspace, or desk.'"""
    m = LIST_RX.search(desc)
    if not m:
        return []
    parts = re.split(r",|\bor\b|\band\b|/", m.group(1))
    vals = [p.strip().strip("'\"`()[] ") for p in parts]
    vals = [v for v in vals if v and re.fullmatch(r"[A-Za-z0-9_.:#-]{1,40}", v)]
    return vals if len(vals) >= 2 else []


def lint_param(tool, path, p, out):
    if not isinstance(p, dict):
        return
    ty, en, pat = p.get("type"), p.get("enum"), p.get("pattern")
    nullable = p.get("nullable") is True

    def add(rule, value=None, **extra):
        out.append({"tool": tool["slug"], "toolkit": (tool.get("toolkit") or {}).get("slug"),
                    "version": tool.get("version"), "param": path, "rule": rule,
                    "severity": RULES[rule][0], "value": value, **extra})

    if en and all(isinstance(e, str) for e in en):
        listed = described_values(p.get("description") or "")
        low = [e.lower() for e in en]
        rejected = [v for v in listed if v.lower() not in low]
        # Only flag when the rejected words are clearly the same values under another name
        # (e.g. "room" vs "microsoft.graph.room"); that keeps lists of field names out.
        near = [v for v in rejected if any(e.endswith("." + v.lower()) or e.endswith(":" + v.lower()) for e in low)]
        if listed and len(rejected) * 2 >= len(listed) and len(near) * 2 >= len(rejected):
            add("description_vs_enum", rejected[:8], allowed=en[:12])
    if en and "default" in p and p["default"] is not None and p["default"] not in en:
        add("default_not_in_enum", p["default"], allowed=en[:12])
    for ex in p.get("examples") or []:
        if ex is None:
            continue  # "leave it out" examples are common and harmless
        if ty == "array" and not isinstance(ex, list):
            add("array_example_is_item", ex)
            continue
        if en and ex not in en:
            add("example_not_in_enum", ex, allowed=en[:12])
            continue
        if isinstance(ty, str) and not type_ok(ty, ex):
            parsed = None
            if isinstance(ex, str):
                try:
                    parsed = json.loads(ex)
                except ValueError:
                    pass
            if parsed is not None and type_ok(ty, parsed):
                add("example_stringified", ex, expected=ty)
            elif isinstance(ex, str) and ex[:1] in "{[" and ty in ("object", "array"):
                add("example_not_json", ex, expected=ty)  # e.g. Python repr with single quotes
            elif (ty == "string" and isinstance(ex, (int, float))) or \
                    (ty in ("integer", "number") and isinstance(ex, str) and ex.strip().lstrip("-").replace(".", "", 1).isdigit()):
                add("example_number_vs_text", ex, expected=ty)
            else:
                add("example_wrong_type", ex, expected=ty)
            continue
        if isinstance(ex, str) and pat:
            try:
                if not re.search(pat, ex):
                    add("example_fails_pattern", ex, pattern=pat)
                    continue
            except re.error:
                pass
        if isinstance(ex, (int, float)) and not isinstance(ex, bool):
            if ("minimum" in p and ex < p["minimum"]) or ("maximum" in p and ex > p["maximum"]):
                add("example_out_of_range", ex, minimum=p.get("minimum"), maximum=p.get("maximum"))
        if isinstance(ex, str):
            if ("minLength" in p and len(ex) < p["minLength"]) or ("maxLength" in p and len(ex) > p["maxLength"]):
                add("example_out_of_range", ex, minLength=p.get("minLength"), maxLength=p.get("maxLength"))
    if not (p.get("description") or "").strip() and not any(k in p for k in ("$ref", "anyOf", "allOf", "oneOf")):
        add("no_param_description")
    if ty == "object" or "properties" in p:
        lint_object(tool, path, p, out)
    if ty == "array" and isinstance(p.get("items"), dict):
        it = p["items"]
        if it.get("type") == "object" or "properties" in it:
            lint_object(tool, path + "[]", it, out)
        elif it.get("enum") or it.get("pattern"):
            lint_param(tool, path + "[]", it, out)


def lint_object(tool, path, schema, out):
    props = schema.get("properties") or {}
    for r in schema.get("required") or []:
        if props and r not in props:
            out.append({"tool": tool["slug"], "toolkit": (tool.get("toolkit") or {}).get("slug"),
                        "version": tool.get("version"), "param": (path + "." if path else "") + r,
                        "rule": "required_missing", "severity": "breaks", "value": None})
    for name, p in props.items():
        lint_param(tool, (path + "." if path else "") + name, p, out)


def lint_tool(tool):
    out = []
    lint_object(tool, "", tool.get("input_parameters") or {}, out)
    return out


def load_dir(d):
    tools = {}
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        if os.path.basename(f).startswith("_"):
            continue
        data = json.load(open(f, encoding="utf-8"))
        items = data.get("items", []) if isinstance(data, dict) else data
        for t in items:
            if isinstance(t, dict) and t.get("slug"):
                tools[t["slug"]] = t
    return tools


def load_live(slugs):
    import urllib.parse, urllib.request
    key = os.environ.get("COMPOSIO_API_KEY") or sys.exit("set COMPOSIO_API_KEY")
    tools = {}
    for s in slugs:
        cursor = None
        while True:
            q = {"toolkit_slug": s, "toolkit_versions": "latest", "limit": "1000"}
            if cursor:
                q["cursor"] = cursor
            req = urllib.request.Request("https://backend.composio.dev/api/v3/tools?" + urllib.parse.urlencode(q),
                                         headers={"x-api-key": key})
            d = json.load(urllib.request.urlopen(req, timeout=120))
            for t in d.get("items", []):
                tools[t["slug"]] = t
            cursor = d.get("next_cursor")
            if not cursor or not d.get("items"):
                break
    return tools


def main(argv):
    tools = load_live(argv[1:]) if argv and argv[0] == "--live" else load_dir(argv[0] if argv else "raw")
    findings = [f for t in tools.values() if not t.get("is_deprecated") for f in lint_tool(t)]
    json.dump(findings, open("findings.json", "w", encoding="utf-8"), indent=1, default=str)
    by_rule = collections.Counter(f["rule"] for f in findings)
    breaks = [f for f in findings if f["severity"] == "breaks"]
    print(f"tools checked: {len(tools)}")
    for rule, (sev, label) in RULES.items():
        print(f"  {sev:6} {rule:24} {by_rule.get(rule, 0):6}  {label}")
    print(f"tools with a breaking finding: {len({f['tool'] for f in breaks})}"
          f" in {len({f['toolkit'] for f in breaks})} toolkits")
    return 1 if breaks else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
