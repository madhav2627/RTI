(() => {
  const exchange = document.getElementById("exchange");
  if (exchange && /^#[A-Za-z0-9_-]{43}$/.test(location.hash)) {
    exchange.elements.token.value = location.hash.slice(1);
    history.replaceState(null, "", location.pathname);
    exchange.submit();
    return;
  }

  const dialog = document.getElementById("shareDialog");
  const open = document.getElementById("openShare");
  const panel = document.getElementById("sharePanel") || document.getElementById("teamShare");

  async function loadPanel(body) {
    panel.textContent = "Checking client access…";
    try {
      const response = await fetch((open || panel).dataset.url, {
        method: body ? "POST" : "GET", body, signal: AbortSignal.timeout(20000)
      });
      if (!response.ok) throw new Error();
      panel.innerHTML = await response.text();
      panel.querySelector("#copyLink, select")?.focus();
    } catch {
      panel.textContent = "Couldn’t confirm access. Refresh this page to check the link status.";
    }
  }

  open?.addEventListener("click", () => {
    dialog.showModal();
    loadPanel();
  });
  dialog?.querySelector(".close-share").addEventListener("click", () => dialog.close());

  document.addEventListener("submit", event => {
    if (event.target.matches(".remove-member") &&
        !confirm("Remove this member’s access and clear their assignments?")) {
      event.preventDefault();
      return;
    }
    if (!event.target.matches(".share-form")) return;
    const button = event.submitter;
    const revoke = button.value === "revoke";
    if ((revoke || button.dataset.active === "1") &&
        !confirm(revoke ? "Stop all client access through this link?" :
          "Replace the link? The current link and open client sessions will stop working.")) {
      event.preventDefault();
      return;
    }
    if (panel) {
      event.preventDefault();
      loadPanel(new FormData(event.target, button));
    }
  });

  const filters = document.querySelectorAll("[data-work]");
  filters.forEach(button => button.addEventListener("click", () => {
    filters.forEach(item => item.setAttribute("aria-pressed", String(item === button)));
    let visible = 0;
    document.querySelectorAll(".work-row").forEach(row => {
      row.hidden = button.dataset.work !== "all" && button.dataset.work !== row.dataset.group;
      if (!row.hidden) visible++;
    });
    document.getElementById("workEmpty").hidden = visible !== 0;
  }));

  document.addEventListener("click", async event => {
    const copy = event.target.closest("#copyLink");
    if (!copy) return;
    const input = document.getElementById("shareLink");
    input.select();
    try {
      await navigator.clipboard.writeText(input.value);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Select and copy manually";
    }
  });

  // Warn about drafts on client and teammate forms as well as the full brief editor.
  const dirtyForms = new Set();
  let sendingForm = false;
  function trackDraft(event) {
    const field = event.target;
    if (!field.matches('textarea[name="response"], textarea[name="comment"], textarea[name="description"]')) return;
    if (field.value !== field.defaultValue) dirtyForms.add(field.form);
    else dirtyForms.delete(field.form);
  }
  document.addEventListener("input", trackDraft);
  document.addEventListener("submit", event => {
    if (event.defaultPrevented || !dirtyForms.size) return;
    if ([...dirtyForms].some(form => form !== event.target) &&
        !confirm("Other unsaved edits or answers will be lost. Submit this form anyway?")) {
      event.preventDefault();
      return;
    }
    sendingForm = true;
  });
  window.addEventListener("beforeunload", event => {
    if (!sendingForm && dirtyForms.size) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  window.addEventListener("pageshow", () => { sendingForm = false; });
})();
