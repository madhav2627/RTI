(() => {
  let graph, codes;
  const banner = document.getElementById("briefImpact");
  const totals = document.getElementById("riskTotals");
  const select = document.getElementById("focusCode");
  const filters = document.getElementById("riskFilters");
  const network = document.getElementById("network");
  const svgNS = "http://www.w3.org/2000/svg";
  const wires = document.createElementNS(svgNS, "svg");
  wires.setAttribute("aria-hidden", "true");

  function connect() {
    const flow = network.querySelector(".map-flow");
    if (!flow || !flow.offsetWidth) return;
    const focus = flow.querySelector(".selected-node").getBoundingClientRect();
    const bounds = flow.getBoundingClientRect();
    const vertical = getComputedStyle(flow).flexDirection === "column";
    wires.replaceChildren();
    for (const button of flow.querySelectorAll("button")) {
      const rect = button.getBoundingClientRect();
      const [a, b] = button.parentElement === flow.firstElementChild ? [rect, focus] : [focus, rect];
      const x = a.right - bounds.left, y = a.top + a.height / 2 - bounds.top;
      const end = b.left - bounds.left, row = b.top + b.height / 2 - bounds.top;
      const mid = (x + end) / 2;
      const path = document.createElementNS(svgNS, "path");
      path.setAttribute("d", vertical
        ? `M${a.left - bounds.left} ${y} H5 V${row} H${end} m-5 -4 l5 4 -5 4`
        : `M${x} ${y} C${mid} ${y} ${mid} ${row} ${end} ${row} m-5 -4 l5 4 -5 4`);
      wires.append(path);
    }
  }
  new ResizeObserver(connect).observe(network);

  function element(tag, cls, text) {
    const el = document.createElement(tag);
    el.className = cls;
    if (text) el.textContent = text;
    return el;
  }

  function downstream(code) {
    const found = new Set([code]);
    for (const current of found) {
      for (const child of graph[current].children) found.add(child);
    }
    found.delete(code);
    return [...found];
  }

  function card(code, selected = false) {
    const node = graph[code];
    const box = element(selected ? "a" : "button", "map-node" + (selected ? " selected-node" : ""));
    if (selected) {
      box.href = "#" + code;
      if (banner) box.addEventListener("click", event => {
        event.preventDefault();
        document.dispatchEvent(new CustomEvent("impact:open", {detail: code}));
      });
    }
    else {
      box.type = "button";
      box.addEventListener("click", () => {
        filter("All", code);
        network.querySelector(".selected-node").focus({preventScroll:true});
      });
    }
    box.append(element("small", "", code + (node.changed ? " · Changed" : "")),
      element("strong", "", node.title),
      element("span", "risk " + node.risk, node.risk + " risk"));
    if (selected) box.append(element("small", "", "View requirement ↓"));
    return box;
  }

  function column(label, items, empty, selected = false) {
    const col = element("div", "map-column");
    col.append(element("h3", "", label));
    if (!items.length) col.append(element("p", "empty-map", empty));
    for (const id of items) col.append(card(id, selected));
    return col;
  }

  function render() {
    const code = select.value;
    const node = graph[code];
    const reachable = downstream(code);
    const indirect = reachable.filter(id => !node.children.includes(id));
    const affected = [code, ...reachable];
    const tasks = affected.flatMap(id => graph[id].tasks.map(text => id + " · " + text));
    const schedule = affected.flatMap(id => graph[id].schedule.map(text => id + " · " + text));
    const flow = element("div", "map-flow");
    flow.append(column("Depends on", node.parents, "No prerequisites linked"),
      column("Selected", [code], "", true),
      column("Directly affects", node.children, "No dependent requirements"));
    const summary = element("div", "map-summary");
    summary.append(element("strong", "", node.risk + " risk · " + code),
      element("p", "", node.reasons.join(" • ") || "No risk signals detected in saved scope."),
      element("p", "", `A change could affect ${reachable.length} other requirement${reachable.length === 1 ? "" : "s"} and ${tasks.length} deliverable${tasks.length === 1 ? "" : "s"}.`));
    flow.append(wires);
    network.replaceChildren(flow, summary);
    connect();
    if (indirect.length) {
      const chain = element("div", "map-chain");
      chain.append(element("strong", "", "Indirectly affects"));
      for (const id of indirect) chain.append(card(id));
      network.append(chain);
    }
    for (const [title, lines] of [["Linked deliverables", tasks], ["Schedule references", schedule]]) {
      if (!lines.length) continue;
      const detail = element("details", "");
      detail.append(element("summary", "", title + " (" + lines.length + ")"));
      for (const line of lines) detail.append(element("p", "", line));
      network.append(detail);
    }
  }

  function filter(level, preferred) {
    const choices = codes.filter(id => level === "All" || graph[id].risk === level);
    select.replaceChildren(...choices.map(id => new Option(
      id + " · " + graph[id].title + " · " + graph[id].risk + " risk" +
      (graph[id].changed ? " · Changed" : ""), id)));
    if (choices.includes(preferred)) select.value = preferred;
    for (const btn of filters.children) btn.setAttribute("aria-pressed", String(btn.value === level));
    render();
  }

  function update(data) {
    if (!data) return;
    graph = data;
    codes = Object.keys(graph);
    if (banner) banner.hidden = !codes.length;
    filters.replaceChildren();
    totals?.replaceChildren();
    if (!codes.length) return;
    for (const level of ["All", "High", "Medium", "Low"]) {
      const count = codes.filter(id => level === "All" || graph[id].risk === level).length;
      const btn = element("button", "risk " + level, level + " " + count);
      btn.type = "button";
      btn.value = level;
      btn.disabled = !count;
      btn.addEventListener("click", () => filter(level, select.value));
      filters.append(btn);
      if (level !== "All") totals?.append(element("span", "risk " + level, count + " " + level + " risk"));
    }
    filter("All", codes.find(id => graph[id].changed) ||
      codes.find(id => graph[id].children.length && !graph[id].parents.length) ||
      codes.find(id => graph[id].children.length) || codes[0]);
  }
  banner?.addEventListener("toggle", connect);
  document.addEventListener("impact:update", event => update(event.detail));
  select.addEventListener("change", render);
  update(JSON.parse(document.getElementById("graphData").textContent));
})();
