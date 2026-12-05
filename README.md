# Composio Tool Lint

**Problem:** agents copy the example values in a tool's input schema, and in some Composio tools those examples fail the tool's own schema, so the copied call is invalid.

## Result

All 120,659 tools in Composio's public catalogue, fetched from the tools API on 5 Dec 2026:

- **40 tools tell agents to send a value their own schema rejects**: the example or the description gives a value outside the parameter's enum, pattern or limits. Fix first (checked by hand): Zoom whiteboard `role` (`2` vs `editor`), PayPal `page_size` (25, max 20), Zendesk `dropdown`, Confluence `propertyId`, Bitbucket UUID in braces.
- **Proved live, 5 Dec 2026 (Composio Connect):** Zoom Add Whiteboard Collaborator with its own example `role: 2` is rejected by Composio: "Input should be 'owner', 'co_owner', 'editor', 'commenter' or 'viewer' on parameter `collaborators.0.role`" (`live/zoom_role_runs.json`). With `"editor"` the call passes validation and reaches Zoom.
- **Live run, 5 Dec 2026 (Composio Connect, personal Microsoft account):** Outlook List Places with its own example `room` was accepted; Composio mapped it to `microsoft.graph.room` before calling Graph (`live/run_room.json`). So the enum is stricter than the executor, and Outlook is listed as misleading, not blocking. Graph then returned 400 because Places is not available on personal accounts.
- **62 more tools have misleading examples** that a model usually works around: object examples written as Python text instead of JSON (Stripe `created` filters such as `{'gte': 1609459200}`), wrong types, `'0'` where the enum holds `0`, and Gmail colour names the description says the server maps.
- **28 legacy tools** (version `00000000_00`, never regenerated; mostly Lark) carry examples scraped from old vendor docs. Listed, not counted.
- Google Keep `note_id`: the example is fine; the pattern `^[^/]+$` rejects the `notes/{id}` form the description accepts, so the pattern is what needs fixing.
- 10 findings were fetched again from the live API on 5 Dec 2026: all 10 still broken.
- Not counted as breaking: 2,481 stringified values, 2,051 single-item list examples, 102 number/text mix-ups, 30,767 parameters with no description.

![Tool Lint page](docs/screenshot.png)

## Run it

```
python tool_lint.py --live gmail outlook   # needs COMPOSIO_API_KEY (read access); exit code 1 = breaking finding, so it works as a CI gate
python tool_lint.py raw/                   # lint a local snapshot fetched with fetch_all.py
python build_site_data.py findings.json 120659   # site/data.json for the page (findings file, tools checked)
cd site && python -m http.server            # open http://localhost:8000
python shot.py                              # Playwright check: screenshots, console errors, overflow, fonts
```

## Limits

- It compares each schema with itself. No account is connected and no tool is run, so it does not prove the provider rejects the call at runtime.
- Gmail's colour descriptions say names like `RED` are mapped on the server; the enum still rejects them, so only clients that validate against the schema are blocked. The page marks this.
- Suggested fixes are heuristics (closest allowed value, the same value as JSON) for a human to review.
- Gmail/Google Super and Outlook/Microsoft 365 share tool definitions, so some findings appear twice.
