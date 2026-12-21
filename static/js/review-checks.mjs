import { reviewVersions } from "./check-rules.mjs?v=3";

const panel = document.getElementById("reviewChecks");
const results = document.getElementById("checksResults");
const summary = document.getElementById("checksSummary");
let controller;

function append(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

function displayFinding({code, title, reasons, linked}) {
  const article = document.createElement("article");
  append(article, "h3", code + " · " + title);
  reasons.forEach(reason => append(article, "p", reason));
  if (linked.length) {
    const list = document.createElement("ul");
    linked.forEach(item => append(list, "li", item));
    article.append(list);
  }
  const button = append(article, "button", "Review requirement →");
  button.type = "button";
  button.dataset.bsDismiss = "offcanvas";
  button.addEventListener("click", () => {
    panel.addEventListener("hidden.bs.offcanvas", () => {
      document.dispatchEvent(new CustomEvent("rti:review", { detail: code }));
    }, { once: true });
  });
  results.append(article);
}

panel.addEventListener("hide.bs.offcanvas", () => controller?.abort());
panel.addEventListener("show.bs.offcanvas", async () => {
  results.replaceChildren();
  panel.querySelector(".offcanvas-body").scrollTop = 0;
  summary.textContent = "Checking saved versions...";
  controller = new AbortController();
  const {signal} = controller;
  try {
    const response = await fetch(panel.dataset.history, {signal, cache: "no-store"});
    if (!response.ok) throw new Error("History unavailable");
    const data = await response.json();
    if (signal.aborted) return;
    const version = "v" + data.current_version;
    if (document.getElementById("versionBadge").textContent.trim() !== version) {
      summary.textContent = "A newer version is available. Keep a copy of any unsaved edits before reloading.";
      return;
    }
    const findings = reviewVersions(data.versions);
    const count = findings.length;
    const label = count ? count + (count === 1 ? " requirement to review" : " requirements to review") : "No issues found by these checks";
    const dirty = document.getElementById("saveBar").classList.contains("has-edits");
    summary.textContent = version + " · " + label + (dirty ? ". Unsaved edits are excluded." : "");
    findings.forEach(displayFinding);
  } catch (error) {
    if (!signal.aborted) summary.textContent = "Could not check saved versions. Close this panel and try again.";
  }
});
