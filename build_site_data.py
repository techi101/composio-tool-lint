"""Build site/data.json for the static proof page from a tool_lint findings file.

Usage
  python build_site_data.py [findings.json] [tools_checked]
  python build_site_data.py test_old/findings.json 16421

Reads the findings rows written by tool_lint.py plus fresh_check.json (the live re-check),
and writes site/data.json: totals, counts per rule and severity, and per toolkit the
breaking findings (deduplicated by tool, param, rule) with a suggested fix.
"""
import ast, collections, datetime, difflib, json, os, re, sys

from tool_lint import RULES

HERE = os.path.dirname(os.path.abspath(__file__))

# Gmail's label palette has no colour names, so map the names used in its own examples
# to the palette entry Gmail's UI shows for that colour. Only used when the hex is allowed.
GMAIL_NAMED = {
    "BLACK": "#000000", "WHITE": "#ffffff", "RED": "#fb4c2f", "YELLOW": "#fad165",
    "GREEN": "#16a766", "BLUE": "#4a86e8", "ROYAL_BLUE": "#285bac", "CARIBBEAN_GREEN": "#2da2bb",
}

# Plain-English hints for regexes seen in the data; anything else is shown raw.
def pattern_hint(pat):
    if "[0-9a-fA-F]{8}-" in pat:
        return "uuid", "a bare UUID (8-4-4-4-12 hex digits, no braces)"
    if pat in (r"^\d+$", r"^[0-9]+$"):
        return "digits", "digits only (a numeric id, not a key name)"
    return None, None


def human_name(slug, toolkit):
    words = slug.split("_")
    tk = (toolkit or "").upper().split("_")
    if words[:len(tk)] == tk:
        words = words[len(tk):]
    return " ".join(words).capitalize() or slug


def unquote_triple(v):
    if isinstance(v, str) and v.startswith("'''") and v.endswith("'''"):
        return v[3:-3]
    return v


def as_json(v):
    """Python-repr-ish text -> the same value as compact JSON text, or None."""
    s = unquote_triple(v)
    for parse in (json.loads, ast.literal_eval):
        try:
            return json.dumps(parse(s), ensure_ascii=False)
        except (ValueError, SyntaxError, TypeError):
            pass
    return None


def show(v):
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


# Same thing under the provider's own name (Zendesk calls a drop-down field "tagger").
KNOWN_SYNONYMS = {("ZENDESK_CREATE_TICKET_FIELD", "dropdown"): ("tagger", "Zendesk's API name for a drop-down field")}


def suggest(row, desc="", allowed=None):
    rule, v = row["rule"], row.get("value")
    allowed = allowed or row.get("allowed") or []
    if rule == "example_not_in_enum":
        if isinstance(v, str) and v.upper() in GMAIL_NAMED and GMAIL_NAMED[v.upper()] in allowed:
            return "Use " + GMAIL_NAMED[v.upper()] + " (Gmail's palette hex for " + v.lower().replace("_", " ") + ")", GMAIL_NAMED[v.upper()]
        if isinstance(v, int) and not isinstance(v, bool) and allowed:
            # e.g. Zoom: "0=Owner, 1=Co-owner, 2=Editor"; the description's number maps to a name.
            m = re.search(r"\b%d\s*=\s*([A-Za-z][\w -]*)" % v, desc or "")
            if m:
                name = m.group(1).strip().lower().replace("-", "_").replace(" ", "_")
                hit = difflib.get_close_matches(name, allowed, n=1, cutoff=0.6)
                if hit:
                    return "Use \"" + hit[0] + "\" (the description's " + str(v) + "=" + m.group(1).strip() + ")", hit[0]
        syn = KNOWN_SYNONYMS.get((row["tool"], v))
        if syn and syn[0] in allowed:
            return "Use \"" + syn[0] + "\" (" + syn[1] + ")", syn[0]
        if isinstance(v, str):
            parts = [a for a in allowed if isinstance(a, str) and v.lower() in re.split(r"[-_]", a.lower())]
            if 1 < len(parts) <= 3:
                return "Use " + " or ".join("\"" + p + "\"" for p in parts), parts[0]
            low = {a.lower(): a for a in allowed if isinstance(a, str)}
            # Same word under a longer name, e.g. room -> microsoft.graph.room
            ends = [a for a in allowed if isinstance(a, str) and re.split(r"[.:/]", a)[-1].lower() == v.lower()]
            if ends:
                return "Use \"" + ends[0] + "\"", ends[0]
            hit = difflib.get_close_matches(v.lower(), list(low), n=1, cutoff=0.75)
            if hit:
                return "Use \"" + low[hit[0]] + "\"", low[hit[0]]
        return "Use one of: " + ", ".join(map(str, allowed[:5])) + (" ..." if len(allowed) > 5 else ""), None
    if rule == "example_fails_pattern":
        pat = row.get("pattern") or ""
        kind, hint = pattern_hint(pat)
        if kind == "uuid" and isinstance(v, str):
            return "Pattern expects " + hint + ": drop the braces", v.strip("{}")
        if hint:
            return "Pattern expects " + hint, None
        return "Make the example match " + pat, None
    if rule in ("example_not_json", "example_wrong_type"):
        exp = row.get("expected")
        if isinstance(v, list) and exp == "string":
            joined = ",".join(map(str, v))
            return "Give a plain string, not a list", joined
        j = as_json(v) if isinstance(v, str) else None
        if j is not None:
            return "Write it as JSON (double quotes, true/false)", j
        return "Give a value of type " + str(exp), None
    if rule == "description_vs_enum":
        return "Make the description list the enum values, or widen the enum", None
    if rule == "default_not_in_enum":
        return "Set the default to one of the allowed values", None
    return RULES.get(rule, ("", ""))[1], None


def raw_descriptions(folder):
    """Full top-level parameter descriptions from a local schema snapshot (fresh_check.json cuts them short)."""
    import glob
    out = {}
    for f in glob.glob(os.path.join(folder, "tools_p*.json")):
        d = json.load(open(f, encoding="utf-8"))
        for t in (d.get("items", []) if isinstance(d, dict) else d):
            if not isinstance(t, dict):
                continue
            for k, p in ((t.get("input_parameters") or {}).get("properties") or {}).items():
                if isinstance(p, dict) and p.get("description"):
                    out[(t.get("slug"), k)] = p["description"]
    return out


# The description itself promises the server coerces the value, so a runtime call may still succeed.
COERCE_RX = re.compile(r"automatically (?:mapped|converted|normali[sz]ed)", re.I)


# Tiers (reviewed by hand on a sample of the findings):
#   blocks   - following the schema's own example or description gives a value the schema rejects
#   misleads - the example is badly written (Python text instead of JSON, wrong type), but a model
#              usually writes a valid value anyway, or the server says it maps the value
#   legacy   - tool version 00000000_00: never regenerated, examples scraped from old vendor docs
LEGACY_VERSION = "00000000_00"


def tier_of(item):
    if item.get("version") == LEGACY_VERSION:
        return "legacy"
    if item.get("caveat") or item.get("type_only") or item["rule"] in ("example_not_json", "example_wrong_type"):
        return "misleads"
    return "blocks"


# Live runs through Composio Connect on 5 Dec 2026 (personal Microsoft account).
_PLACES_RUN = {
    "quote": "Request Composio sent for placeType \"room\": GET https://graph.microsoft.com/v1.0/places/microsoft.graph.room?$top=25 (log_bFWrusAxzjXe)",
    "text": "Live run, 5 Dec 2026: Composio's executor mapped \"room\" to microsoft.graph.room before calling Microsoft Graph, so a direct call works (Graph then answered 400 only because Places is not available on personal accounts). The enum is stricter than the executor: clients that validate arguments against the schema still reject \"room\".",
}
RUNTIME = {
    ("OUTLOOK_LIST_PLACES", "placeType"): _PLACES_RUN,
    ("MICROSOFT_365_LIST_PLACES", "placeType"): {**_PLACES_RUN, "text": "Same definition as Outlook; the Outlook run on 5 Dec 2026 showed Composio maps \"room\" to microsoft.graph.room before calling Graph. Not run separately for Microsoft 365."},
}

# Findings that a live call proved (live/zoom_role_runs.json).
PROVEN = {
    ("ZOOM_ADD_WHITEBOARD_COLLABORATOR", "collaborators[].role"): {
        "date": "5 Dec 2026",
        "sent": "role: 2 (the tool's own example)",
        "got": "Invalid request data provided - Input should be 'owner', 'co_owner', 'editor', 'commenter' or 'viewer' on parameter `collaborators.0.role`",
        "control": "role: \"editor\" passed Composio's validation and reached Zoom.",
        "log_id": "log_AffNCMqBQOmH",
    },
}

# Hand-checked findings shown first, with the plain reason an agent fails.
FEATURED = {
    ("ZOOM_ADD_WHITEBOARD_COLLABORATOR", "collaborators[].role"): "The description says '0=Owner, 1=Co-owner, 2=Editor' and the example is 2, but the enum only accepts words like 'editor'. Proved live on 5 Dec: Composio rejects role 2 with 'Input should be owner, co_owner, editor...'.",
    ("PAYPAL_LIST_WEB_PROFILES", "page_size"): "The example is 25 but the maximum is 20.",
    ("ZENDESK_CREATE_TICKET_FIELD", "type"): "The example 'dropdown' is in neither the enum nor the description's own list (Zendesk calls it 'tagger').",
    ("CONFLUENCE_UPDATE_SPACE_PROPERTY", "propertyId"): "The description says the id is numeric and the pattern requires digits, but the example is a text key.",
    ("BITBUCKET_CREATE_PULL_REQUEST", "reviewers[].uuid"): "The example wraps the UUID in braces, which the parameter's own pattern rejects.",
}


def main(argv):
    src = argv[0] if argv else "findings.json"
    tools_checked = int(argv[1]) if len(argv) > 1 else 16421
    rows = json.load(open(src, encoding="utf-8"))
    fresh = json.load(open(os.path.join(HERE, "fresh_check.json"), encoding="utf-8"))
    fresh_by = {(f["tool"], f["param"]): f for f in fresh}
    raw_desc = raw_descriptions(os.path.join(HERE, "raw"))
    # findings.json keeps only the first 12 allowed values; recover the full list from a live
    # re-check of the same enum (e.g. GOOGLESUPER_CREATE_LABEL shares Gmail's palette).
    enum_by_head = {tuple(f["enum"][:12]): f["enum"] for f in fresh if f.get("enum")}

    counts = collections.Counter((r["rule"], r["severity"]) for r in rows)
    rules = [{"rule": k, "severity": sev, "label": label, "count": counts.get((k, sev), 0)}
             for k, (sev, label) in RULES.items()]

    breaks = [r for r in rows if r["severity"] == "breaks"]
    groups = collections.OrderedDict()
    for r in breaks:
        key = (r["tool"], r["param"], r["rule"])
        groups.setdefault(key, []).append(r)

    toolkits = collections.defaultdict(list)
    for (tool, param, rule), rs in groups.items():
        r0 = rs[0]
        f = fresh_by.get((tool, param))
        desc = raw_desc.get((tool, param)) or (f or {}).get("description", "")
        values = [x.get("value") for x in rs]
        full_enum = (f or {}).get("enum") or enum_by_head.get(tuple(r0.get("allowed") or ())) or None
        fixes = [suggest(x, desc, full_enum) for x in rs]
        item = {
            "tool": tool, "name": human_name(tool, r0["toolkit"]), "param": param, "rule": rule,
            "rule_label": RULES[rule][1], "version": r0.get("version"),
            "examples": [show(v) for v in values],
            "fixed": [fx[1] for fx in fixes],
            "fix": fixes[0][0] if len({fx[0] for fx in fixes}) == 1 or rule != "example_not_in_enum"
                   else "Use the allowed value shown next to each example",
            "accepts": None, "accepts_total": None,
        }
        if rule == "description_vs_enum":
            item["examples"] = [", ".join(map(str, r0["value"]))]
            item["fixed"] = [None]
        if r0.get("allowed"):
            item["accepts"] = [str(a) for a in (full_enum or r0["allowed"])]
            item["accepts_total"] = len(full_enum) if full_enum else None
            item["accepts_truncated"] = not full_enum and len(r0["allowed"]) >= 12
        elif r0.get("pattern"):
            item["accepts"] = ["pattern " + r0["pattern"]]
        elif r0.get("expected"):
            item["accepts"] = ["a JSON " + r0["expected"]] if rule != "example_wrong_type" or r0["expected"] != "string" else ["a string"]
        if desc:
            item["description"] = desc
        if desc and COERCE_RX.search(desc):
            m = COERCE_RX.search(desc)
            start = desc.rfind(".", 0, m.start()) + 1
            end = desc.find(".", m.end())
            item["caveat"] = {"quote": desc[start:end + 1 if end > 0 else None].strip(),
                              "text": "The description says these names are mapped on the server, so a direct call may work. "
                                      "The enum still rejects them, so any client that validates arguments against the schema "
                                      "(for example strict function calling) blocks the call first."}
            item["fix"] = "Add the names to the enum if the server maps them, or switch the examples to palette hex values"
        if f and f.get("still_broken"):
            item["live"] = {"version": f["version"], "still_broken": True}
        if tool.startswith("GOOGLEKEEP_") and rule == "example_fails_pattern":
            # The description says "notes/{id}" is accepted, so the pattern is what is wrong.
            item["fix"] = "The description accepts the notes/ prefix, so relax the pattern to ^(notes/)?[^/]+$"
            item["fixed"] = [None for _ in item["fixed"]]
        allowed_str = {str(a) for a in (full_enum or r0.get("allowed") or [])}
        # '0' where the enum holds 0: a type slip most clients coerce, not a wrong value.
        item["type_only"] = rule == "example_not_in_enum" and bool(allowed_str) and all(
            not isinstance(v, (int, float)) and str(v) in allowed_str for v in values)
        if (tool, param) in RUNTIME:
            item["caveat"] = RUNTIME[(tool, param)]
            item["fix"] = "Composio already maps the short names, so make the schema say so: add room, workspace, room_list... to the enum (or drop the enum) so strict clients accept what the executor accepts"
        if (tool, param) in PROVEN:
            item["proof"] = PROVEN[(tool, param)]
        item["tier"] = tier_of(item)
        if (tool, param) in FEATURED:
            item["why"] = FEATURED[(tool, param)]
        toolkits[r0["toolkit"]].append(item)

    tk_list = []
    for slug, items in toolkits.items():
        order = {"example_not_in_enum": 0, "example_fails_pattern": 1, "description_vs_enum": 2}
        items.sort(key=lambda x: (not x.get("live"), x["tool"], order.get(x["rule"], 3), x["param"]))
        tier_rank = {"blocks": 0, "misleads": 1, "legacy": 2}
        items.sort(key=lambda x: (not x.get("why"), tier_rank[x["tier"]], not x.get("live"), x["tool"], x["param"]))
        tk_list.append({"slug": slug, "tools": len({i["tool"] for i in items}), "findings": len(items),
                        "blocks_tools": len({i["tool"] for i in items if i["tier"] == "blocks"}),
                        "featured": sum(1 for i in items if i.get("why")),
                        "live": sum(1 for i in items if i.get("live")), "items": items})
    tk_list.sort(key=lambda t: (-t["featured"], -t["blocks_tools"], -t["tools"], t["slug"]))
    all_items = [i for t in tk_list for i in t["items"]]
    tiers = {k: {"tools": len({i["tool"] for i in all_items if i["tier"] == k}),
                 "findings": sum(1 for i in all_items if i["tier"] == k)} for k in ("blocks", "misleads", "legacy")}
    featured, seen = [], set()
    for t in tk_list:
        for i in t["items"]:
            if i.get("why") and (i["tool"], i["param"]) not in seen:
                seen.add((i["tool"], i["param"]))
                featured.append({"toolkit": t["slug"], **{k: i[k] for k in ("tool", "name", "param", "why")},
                                 "live": bool(i.get("live"))})

    out = {
        "generated_at": datetime.date.today().isoformat(),
        "live_checked_at": datetime.date.fromtimestamp(os.path.getmtime(os.path.join(HERE, "fresh_check.json"))).isoformat(),
        "source": os.path.relpath(src, HERE).replace("\\", "/"),
        "totals": {
            "tools_checked": tools_checked,
            "catalogue_tools": 120657,  # total reported by the tools API (fetch_log.txt)
            "findings": len(rows),
            "breaking_rows": len(breaks),
            "breaking_unique": len(groups),
            "breaking_tools": len({r["tool"] for r in breaks}),
            "breaking_toolkits": len({r["toolkit"] for r in breaks}),
            "warn_rows": sum(1 for r in rows if r["severity"] == "warn"),
            "live_rechecked": len(fresh),
            "live_still_broken": sum(1 for f in fresh if f.get("still_broken")),
        },
        "tiers": tiers,
        "featured": featured,
        "rules": rules,
        "toolkits": tk_list,
    }
    path = os.path.join(HERE, "site", "data.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    t = out["totals"]
    print(f"wrote {path}: {t['breaking_tools']} tools / {t['breaking_toolkits']} toolkits / "
          f"{t['breaking_unique']} unique breaking findings from {t['tools_checked']} tools")


if __name__ == "__main__":
    main(sys.argv[1:])
