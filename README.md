# Composio Tool Lint

**Problem:** agents copy the example values in a tool's input schema, and in some Composio tools those examples fail the tool's own schema, so the copied call is invalid.

## Result

All 120,659 tools in Composio's public catalogue, fetched from the tools API on 5 Dec 2026:

- **127 tools in 49 toolkits** show an example their own schema rejects (223 findings after deduplicating by tool, parameter and rule). Most affected: Lark, Stripe, Semrush, Procore.
- Breaking rules: 77 examples of the wrong type, 74 examples outside the parameter's enum (Outlook `placeType`, Zendesk `dropdown`, Zoom role `2`, Gmail label colours), 54 object examples written as Python text instead of JSON (Stripe `created` filters such as `{'gte': 1609459200}`), 7 regex failures (Bitbucket UUID in braces, Confluence key where digits are required, Google Keep `notes/` prefix), 6 out of range (PayPal `page_size` 25 with a max of 20), 4 descriptions that list values the enum rejects, 1 default outside its enum.
- 10 findings were fetched again from the live API on 5 Dec 2026: all 10 still broken, several in versions regenerated that week.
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
