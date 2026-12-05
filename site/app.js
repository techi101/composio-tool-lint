(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  // Every node is built here; data only ever reaches the page as text nodes.
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "href") { if (/^https?:\/\//.test(v)) { el.href = v; el.target = "_blank"; el.rel = "noopener"; } }
      else if (k === "style") el.style.cssText = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v);
    }
    for (const kid of kids.flat(3)) if (kid != null && kid !== false) el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    return el;
  }
  const logo = (slug, alt, size) => h("img", { class: "logo", src: "https://logos.composio.dev/api/" + encodeURIComponent(slug), alt: alt, loading: "lazy", width: size || 20, height: size || 20 });
  const fmt = (n) => Number(n).toLocaleString("en-US");
  const plural = (n, w) => fmt(n) + " " + w + (n === 1 ? "" : "s");
  const NAMES = { gmail: "Gmail", googlesuper: "Google Super", microsoft_365: "Microsoft 365", outlook: "Outlook", stripe: "Stripe",
    asana: "Asana", supabase: "Supabase", bitbucket: "Bitbucket", cal: "Cal.com", confluence: "Confluence", zendesk: "Zendesk", zoom: "Zoom" };
  const tkName = (s) => NAMES[s] || s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  const longDate = (iso) => new Date(iso + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const isHex = (v) => /^#[0-9a-f]{6}$/i.test(v);

  fetch("./data.json").then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(start)
    .catch((e) => document.body.prepend(h("div", { class: "err" }, "Could not load the scan data (" + e.message + ").")));

  function start(d) {
    const t = d.totals;
    const tr = d.tiers;
    $("#headline").textContent = fmt(tr.blocks.tools) + " Composio tools tell agents to send a value their own schema rejects";
    $("#lede2").textContent = "Another " + fmt(tr.misleads.tools) + " tools have badly written examples (Python text instead of JSON, wrong types) and " +
      fmt(tr.legacy.tools) + " are legacy tools that were never regenerated. They are listed below but not counted in the headline. " +
      "The check compares each schema with itself. Two findings were also run live on 5 Dec: Composio rejected Zoom's own example role 2, and accepted Outlook's \"room\" by mapping it to microsoft.graph.room, so Outlook is listed as misleading, not blocking.";
    const firstList = $("#first");
    d.featured.forEach((f, i) => firstList.append(h("li", {},
      h("span", { class: "fn" }, String(i + 1)),
      h("div", { style: "min-width:0" }, h("div", { class: "fn" }, tkName(f.toolkit) + ": " + f.name), h("div", { class: "fp" }, f.param)),
      h("div", { class: "fw" }, f.why),
      h("button", { type: "button", onclick: () => { select(f.toolkit, true); $("#main").scrollIntoView({ behavior: "smooth", block: "start" }); } }, "Open"))));
    $("#scan").textContent = "All " + fmt(t.tools_checked) + " Composio tools checked, " + longDate(d.generated_at);

    const items = d.toolkits;
    $("#railcount").textContent = String(items.length);
    const list = $("#list"), pick = $("#pick"), buttons = new Map();
    for (const k of items) {
      const b = h("button", { class: "tk", type: "button", "aria-current": "false", onclick: () => select(k.slug, true) },
        logo(k.slug, ""), h("span", { class: "nm" }, k.live ? h("span", { class: "dot", title: "Re-checked live" }) : null, tkName(k.slug)),
        h("span", { class: "ct" }, k.blocks_tools ? plural(k.blocks_tools, "blocking tool") : plural(k.findings, "finding")));
      buttons.set(k.slug, b); list.append(b);
      pick.append(h("option", { value: k.slug }, tkName(k.slug) + " (" + plural(k.findings, "finding") + ")"));
    }
    pick.addEventListener("change", () => select(pick.value, true));

    function select(slug, push) {
      const k = items.find((x) => x.slug === slug) || items[0];
      buttons.forEach((b, s) => b.setAttribute("aria-current", String(s === k.slug)));
      pick.value = k.slug;
      $("#view").replaceChildren(render(k, d));
      if (push) try { history.replaceState(null, "", "#" + k.slug); } catch (e) {}
    }
    const fromHash = location.hash.slice(1);
    select(items.some((x) => x.slug === fromHash) ? fromHash : (items.find((x) => d.featured.length && x.slug === d.featured[0].toolkit) || items[0]).slug, false);

    renderChecked(d);
    $("#foot").append(
      h("p", {}, "Independent analysis of Composio's public tool schemas. Not affiliated with Composio. Nothing was called on anyone's account."),
      h("p", {}, "Data: site/data.json, built from " + d.source + " (" + fmt(t.findings) + " finding rows) on " + longDate(d.generated_at) + "."));
  }

  function render(k, d) {
    const head = h("div", { class: "mhead" },
      h("div", { class: "ttl" }, logo(k.slug, "", 40), h("div", {}, h("h2", {}, tkName(k.slug)),
        h("p", { class: "sum" }, h("b", {}, plural(k.tools, "tool")), " with ", plural(k.findings, "breaking example"), " (deduplicated by tool, parameter and rule)"))),
      k.live ? h("span", { class: "state live" }, k.live + " of " + k.findings + " still broken on the live API, " + longDate(d.live_checked_at))
             : h("span", { class: "state snap" }, "From the " + longDate(d.generated_at) + " snapshot"));
    return h("div", {}, head, h("div", { class: "finds" }, k.items.map((it) => card(it, d))));
  }

  function chips(values, total, truncated) {
    const LIMIT = 12;
    const box = h("div", { class: "chips" });
    const draw = (all) => {
      box.replaceChildren(...(all ? values : values.slice(0, LIMIT)).map((v) =>
        isHex(v) ? h("span", { class: "chip sw" }, h("i", { style: "background:" + v }), v) : h("span", { class: "chip" }, v)));
      if (!all && values.length > LIMIT) box.append(h("button", { class: "more", type: "button", onclick: () => draw(true) }, "+" + (values.length - LIMIT) + " more"));
    };
    draw(false);
    const out = [box];
    if (truncated) out.push(h("p", { class: "note" }, "First 12 allowed values shown; the full list was not stored."));
    else if (total && total > LIMIT) out.push(h("p", { class: "note" }, fmt(total) + " allowed values in total."));
    return out;
  }

  function accepts(it) {
    const a = it.accepts || [];
    if (a.length === 1 && a[0].startsWith("pattern ")) {
      return [h("span", { class: "v neutral" }, a[0].slice(8)), h("p", { class: "note" }, "Regular expression from the parameter's own schema.")];
    }
    if (it.rule === "example_not_json" || (it.rule === "example_wrong_type" && a.length === 1 && a[0].startsWith("a "))) {
      return [h("span", { class: "v neutral" }, a[0] || "a value of the declared type"),
        h("p", { class: "note" }, it.rule === "example_not_json" ? "Single quotes and True/False are Python, not JSON. A JSON parser rejects the example." : "The declared type does not match the example's type.")];
    }
    return chips(a, it.accepts_total, it.accepts_truncated);
  }

  // Short values sit inline as chips; long ones (JSON bodies) get a full-width block each.
  function values(list, cls) {
    const short = list.every((v) => v.length <= 40);
    return h("ul", { class: "vals" + (short ? " inline" : "") }, list.map((v) => h("li", {}, h("span", { class: "v " + cls }, v))));
  }

  function card(it, d) {
    const isDesc = it.rule === "description_vs_enum";
    const pairs = it.examples.map((ex, i) => [ex, it.fixed[i]]).filter((p) => p[1] != null);
    const desc = it.description ? (it.description.length > 240 ? it.description.slice(0, 237) + "..." : it.description) : null;
    return h("article", { class: "fd" },
      h("div", { class: "fd-h" },
        h("div", { style: "min-width:0" },
          h("div", { class: "nm" }, it.name),
          h("div", { class: "slug id" }, it.tool),
          h("div", { class: "rl" }, "Parameter ", h("span", { class: "pill" }, it.param), " · ", it.rule_label)),
        h("div", { class: "fd-tags" },
          h("span", { class: "tier " + it.tier }, it.tier === "blocks" ? "Blocks a call" : it.tier === "misleads" ? "Misleading example" : "Legacy tool"),
          it.live ? h("span", { class: "live", title: "Fetched from the live tools API on " + d.live_checked_at }, "Re-checked live, version " + it.live.version) : null)),
      h("div", { class: "cmp" },
        h("div", {}, h("h4", {}, isDesc ? "What the description tells the agent" : "Example shown to the agent"),
          isDesc && desc ? h("div", { class: "v bad", style: "font-family:var(--sans);font-size:13.5px" }, "“" + desc + "”") : values(it.examples, "bad"),
          isDesc ? h("p", { class: "note" }, "Values it names that the enum rejects: " + it.examples[0]) : null),
        h("div", {}, h("h4", {}, "What the schema accepts"), accepts(it))),
      it.proof ? h("div", { class: "proof" }, h("b", {}, "Proved by a live call, " + it.proof.date),
        h("p", {}, "Sent " + it.proof.sent + ". Composio answered: ", h("q", {}, it.proof.got)),
        h("p", {}, it.proof.control + " Composio log " + it.proof.log_id + ".")) : null,
      it.caveat ? h("div", { class: "cav" }, h("b", {}, "Runtime caveat"),
        h("p", {}, "Description: ", h("q", {}, it.caveat.quote)), h("p", {}, it.caveat.text))
        : desc && !isDesc && it.rule === "example_not_in_enum" ? h("div", { class: "desc" }, "Description: ", h("q", {}, desc)) : null,
      h("div", { class: "fix" }, h("b", {}, "Suggested fix"),
        h("span", {}, it.fix,
          pairs.length ? values(pairs.map(([ex, fx]) => (it.examples.length > 1 && fx !== ex && ex.length < 24 ? ex + " → " : "") + fx), "ok") : null)));
  }

  function renderChecked(d) {
    const t = d.totals;
    const uniq = {};
    for (const k of d.toolkits) for (const it of k.items) uniq[it.rule] = (uniq[it.rule] || 0) + 1;
    const br = d.rules.filter((r) => r.severity === "breaks" && uniq[r.rule]);
    const wn = d.rules.filter((r) => r.severity === "warn");
    $("#checked").append(
      h("h2", {}, "How it works, and what it cannot tell you"),
      h("p", {}, "Each tool's schema is compared with itself. No account is connected, no tool is run and no model is involved, so the result is the same every time."),
      h("div", { class: "cgrid" },
        h("div", {}, h("h3", {}, "How the check works"), h("ol", {},
          h("li", {}, "Fetch every tool's input schema from Composio's public tools API."),
          h("li", {}, "For each parameter, test its examples and default against its own enum, regex pattern and type."),
          h("li", {}, "Flag object examples written as Python text, and descriptions that list values the enum rejects."),
          h("li", {}, fmt(t.live_rechecked) + " findings were fetched again from the live API on " + longDate(d.live_checked_at) + ": " + fmt(t.live_still_broken) + " of " + fmt(t.live_rechecked) + " still broken."))),
        h("div", {}, h("h3", {}, "Limits"), h("ul", {},
          h("li", {}, "It does not prove the provider rejects the call at runtime. Composio may coerce some values before sending them."),
          h("li", {}, "Severity tiers were set by rule and checked by hand on a sample; 'Fix these first' was checked tool by tool."),
          h("li", {}, "Suggested fixes are heuristics (closest allowed value, the same value as JSON) for a human to review."),
          h("li", {}, "Gmail and Google Super, and Outlook and Microsoft 365, share tool definitions, so some findings appear twice."))),
        h("div", {}, h("h3", {}, "Counts"),
          h("ul", { class: "counts" },
            br.map((r) => h("li", {}, h("span", {}, r.label), h("b", {}, fmt(uniq[r.rule]))))),
          h("p", { class: "csub" }, "Not counted as breaking (example rows flagged)"),
          h("ul", { class: "counts" },
            wn.map((r) => h("li", {}, h("span", {}, r.label), h("b", {}, fmt(r.count))))))),
      h("div", { class: "run" },
        h("div", {}, h("h3", {}, "Run it yourself"),
          h("p", {}, "One Python file, standard library only. Point it at toolkits on the live API, or at a folder of fetched schemas."),
          h("p", {}, "It exits with code 1 when any breaking finding is present, so it can run as a CI gate before a toolkit version ships.")),
        h("div", {}, h("pre", { class: "term" },
          h("span", { class: "c" }, "# needs COMPOSIO_API_KEY with read access\n"),
          h("span", { class: "p" }, "$ "), "python tool_lint.py --live gmail outlook\n",
          h("span", { class: "p" }, "$ "), "echo $?\n1\n",
          h("span", { class: "c" }, "# whole catalogue from a local snapshot\n"),
          h("span", { class: "p" }, "$ "), "python tool_lint.py raw/"))));
  }
})();
