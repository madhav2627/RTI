/* RTI – Requirement Traceability Intelligence – Vanilla JavaScript for input validation, traceability linking,
 * in-place editing, versioned saving, instant checklist persistence, and clipboard copy.
 */

(function () {
  "use strict";

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function showToast(message, isError) {
    const container = document.getElementById("toastContainer");
    if (!container) return;

    const toastEl = document.createElement("div");
    toastEl.className = "toast align-items-center toast-app" + (isError ? " toast-error" : "");
    toastEl.setAttribute("role", "status");
    toastEl.setAttribute("aria-live", "polite");
    toastEl.setAttribute("aria-atomic", "true");

    const flex = document.createElement("div");
    flex.className = "d-flex";

    const body = document.createElement("div");
    body.className = "toast-body small fw-medium";
    body.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-close btn-close-white me-2 m-auto";
    closeBtn.setAttribute("data-bs-dismiss", "toast");
    closeBtn.setAttribute("aria-label", "Close");

    flex.appendChild(body);
    flex.appendChild(closeBtn);
    toastEl.appendChild(flex);
    container.appendChild(toastEl);

    if (window.bootstrap && window.bootstrap.Toast) {
      const toast = new window.bootstrap.Toast(toastEl, { delay: isError ? 4200 : 2600 });
      toastEl.addEventListener("hidden.bs.toast", () => toastEl.remove());
      toast.show();
    } else {
      toastEl.classList.add("show");
      setTimeout(() => toastEl.remove(), 2800);
    }
  }

  async function copyToClipboard(text, successLabel) {
    const value = text || "";
    if (!value.trim()) {
      showToast("Nothing to copy yet.", true);
      return;
    }

    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(value);
        showToast(successLabel || "Copied to clipboard.");
        return;
      } catch (_err) {
        // Fall through to execCommand fallback
      }
    }

    // Fallback for HTTP / older browsers
    const temp = document.createElement("textarea");
    temp.value = value;
    temp.setAttribute("readonly", "");
    temp.style.position = "fixed";
    temp.style.top = "-9999px";
    temp.style.opacity = "0";
    document.body.appendChild(temp);
    temp.select();
    try {
      const ok = document.execCommand("copy");
      showToast(ok ? successLabel || "Copied to clipboard." : "Could not copy automatically. Please select and copy manually.", !ok);
    } catch (_err) {
      showToast("Could not copy automatically. Please select and copy manually.", true);
    } finally {
      temp.remove();
    }
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  // ---------------------------------------------------------------------------
  // INDEX PAGE: Input validation, example fillers, anti-duplicate submission
  // ---------------------------------------------------------------------------
  function initIndexPage() {
    const form = document.getElementById("analyseForm");
    const textarea = document.getElementById("customerRequest");
    const nameInput = document.getElementById("projectName");
    const counter = document.getElementById("charCounter");
    const btn = document.getElementById("analyseBtn");
    const errorBanner = document.getElementById("formErrorBanner");
    const errorText = document.getElementById("formErrorText");
    const statusHint = document.getElementById("analyseStatusHint");
    const minLen = Number(document.body.dataset.minLen || 15);
    const maxLen = Number(document.body.dataset.maxLen || 15000);
    const progressWrap = document.getElementById("analyseProgressWrap");
    const elapsedTime = document.getElementById("elapsedTime");
    const slowHint = document.getElementById("analyseSlowHint");
    const openSampleBtn = document.getElementById("openSampleBtn");
    const sampleChips = Array.from(document.querySelectorAll("[data-sample-text]"));
    let elapsedTimer = null;
    let slowTimer = null;
    let submitting = false;

    if (!form || !textarea || !btn) return;

    const draftKey = "rti-pending-brief-v1";
    const draftTtl = 30 * 60 * 1000;
    const nonceInput = form.elements.submission_id;
    const draftScope = form.dataset.draftScope;
    let pendingDraft = null;
    let draftExpiryTimer;
    function clearPendingDraft() {
      clearTimeout(draftExpiryTimer);
      pendingDraft = null;
      try { sessionStorage.removeItem(draftKey); } catch {}
    }
    function scheduleDraftExpiry() {
      clearTimeout(draftExpiryTimer);
      if (pendingDraft) draftExpiryTimer = setTimeout(clearPendingDraft,
        Math.max(0, pendingDraft.created + draftTtl - Date.now()));
    }
    function restoreDraft() {
      try {
        const saved = JSON.parse(sessionStorage.getItem(draftKey) || "null");
        if (!saved || saved.scope !== draftScope || Date.now() - saved.created > draftTtl ||
            typeof saved.text !== "string" || saved.text.length > maxLen ||
            typeof saved.name !== "string" || !/^[A-Za-z0-9_-]{16,128}$/.test(saved.nonce)) {
          clearPendingDraft(); return;
        }
        // A server-rendered validation error may already contain the user's text.
        if (!textarea.value || (textarea.value.trim() === saved.text && nameInput.value.trim() === saved.name)) {
          textarea.value = saved.text;
          nameInput.value = saved.name;
          pendingDraft = saved;
          scheduleDraftExpiry();
          nonceInput.value = saved.nonce;
          showError("Your previous request was restored. Retry to resume or open the same brief.");
        }
      } catch { clearPendingDraft(); }
    }
    function beginDraft(mode, name, text) {
      if (!pendingDraft || pendingDraft.mode !== mode || pendingDraft.name !== name || pendingDraft.text !== text) {
        const nonce = crypto.randomUUID ? crypto.randomUUID() : Array.from(crypto.getRandomValues(new Uint8Array(24)), n => n.toString(16).padStart(2, "0")).join("");
        pendingDraft = {mode, name, text, nonce, scope: draftScope, created: Date.now()};
      }
      nonceInput.value = pendingDraft.nonce;
      scheduleDraftExpiry();
      try { sessionStorage.setItem(draftKey, JSON.stringify(pendingDraft)); } catch {}
      return pendingDraft.nonce;
    }

    function updateCounter() {
      const len = textarea.value.length;
      if (counter) {
        counter.textContent = len.toLocaleString() + " / " + maxLen.toLocaleString();
        counter.classList.toggle("text-danger", len > maxLen);
      }
    }

    function showError(msg) {
      if (errorBanner && errorText) {
        errorText.textContent = msg;
        errorBanner.classList.remove("d-none");
        errorBanner.scrollIntoView({ behavior: "smooth", block: "center" });
        errorBanner.focus({ preventScroll: true });
      }
    }

    function hideError() {
      if (errorBanner) errorBanner.classList.add("d-none");
    }

    function stopLoadingTimers() {
      if (elapsedTimer) {
        clearInterval(elapsedTimer);
        elapsedTimer = null;
      }
      if (slowTimer) {
        clearTimeout(slowTimer);
        slowTimer = null;
      }
    }

    function setLoading(loading) {
      submitting = loading;
      document.getElementById("manualBtn").disabled = loading;
      btn.disabled = loading || btn.hidden;
      textarea.disabled = loading;
      if (nameInput) nameInput.disabled = loading;
      if (openSampleBtn) openSampleBtn.disabled = loading;
      sampleChips.forEach((chip) => {
        chip.disabled = loading;
      });

      const lbl = btn.querySelector(".btn-label");
      const spin = btn.querySelector(".btn-loading");
      if (lbl) lbl.classList.toggle("d-none", loading);
      if (spin) spin.classList.toggle("d-none", !loading);
      if (progressWrap) progressWrap.classList.toggle("d-none", !loading);
      if (slowHint) slowHint.classList.add("d-none");

      stopLoadingTimers();
      if (loading) {
        const start = performance.now();
        statusHint.textContent = "Analysing your request...";
        elapsedTime.textContent = "0s";
        elapsedTimer = setInterval(() => {
          elapsedTime.textContent = Math.floor((performance.now() - start) / 1000) + "s";
        }, 1000);
        slowTimer = setTimeout(() => {
          if (slowHint) slowHint.classList.remove("d-none");
        }, 10000);
      }
    }

    // A restored analysis form may still have the loading state from its redirect.
    window.addEventListener("pageshow", event => {
      if (!event.persisted) return;
      if (submitting) setLoading(false);
      updateCounter();
    });

    textarea.addEventListener("input", () => {
      clearPendingDraft();
      updateCounter();
      if (textarea.value.trim().length >= minLen) hideError();
    });
    restoreDraft();
    updateCounter();

    const picker = document.getElementById("textFile");
    const undo = document.getElementById("undoInsert");
    let previous = null;
    let suggestedName = "";
    function insertText(value, title) {
      if (submitting) return;
      previous = { text: textarea.value, name: nameInput.value, suggestion: suggestedName };
      if (!nameInput.value.trim() || nameInput.value === suggestedName) {
        suggestedName = title.slice(0, nameInput.maxLength);
        nameInput.value = suggestedName;
      }
      textarea.value = value;
      clearPendingDraft();
      undo.hidden = false;
      updateCounter();
      hideError();
      textarea.focus();
    }
    function forgetInsert() {
      previous = null;
      undo.hidden = true;
    }
    textarea.addEventListener("input", forgetInsert);
    nameInput.addEventListener("input", () => {
      clearPendingDraft();
      suggestedName = "";
      forgetInsert();
    });
    undo.addEventListener("click", () => {
      if (!previous || submitting) return;
      textarea.value = previous.text;
      clearPendingDraft();
      nameInput.value = previous.name;
      suggestedName = previous.suggestion;
      forgetInsert();
      updateCounter();
      hideError();
      textarea.focus();
    });
    sampleChips.forEach(chip => chip.addEventListener("click", () => {
      insertText(chip.dataset.sampleText, chip.dataset.sampleName);
    }));
    document.getElementById("importText").addEventListener("click", () => {
      if (!submitting) picker.click();
    });
    picker.addEventListener("change", async () => {
      const file = picker.files[0];
      picker.value = "";
      if (!file) return;
      if (!/\.(txt|md)$/i.test(file.name)) return showError("Choose a .txt or .md file.");
      const tooLong = "Choose a file with up to " + maxLen.toLocaleString() + " characters.";
      if (file.size > maxLen * 4) return showError(tooLong);
      try {
        const text = (await file.text()).replace(/\r\n?/g, "\n");
        if (!text.trim() || text.includes("\0")) return showError("Choose a non-empty text file.");
        if (text.length > maxLen) return showError(tooLong);
        insertText(text, file.name.replace(/\.[^.]+$/, ""));
      } catch {
        showError("Could not read this file. Paste the message instead.");
      }
    });

    form.addEventListener("submit", async (e) => {
      const manual = e.submitter?.id === "manualBtn";
      e.preventDefault();
      if (submitting || (!manual && btn.hidden)) return;

      const textVal = textarea.value.trim();
      const nameVal = nameInput ? nameInput.value.trim() : "";

      if (!manual && !textVal) {
        showError("Please paste the customer's project request before analysing.");
        textarea.focus({ preventScroll: true });
        return;
      }
      if (!manual && textVal.length < minLen) {
        showError(
          "The request is too short (" + textVal.length + " characters). Please enter at least " + minLen + " characters."
        );
        textarea.focus({ preventScroll: true });
        return;
      }
      if (textVal.length > maxLen) {
        showError("The request exceeds the maximum allowed length of " + maxLen.toLocaleString() + " characters.");
        return;
      }

      hideError();
      const nonce = beginDraft(manual ? "manual" : "ai", nameVal, textVal);
      setLoading(true);
      if (manual) statusHint.textContent = "Creating your manual brief...";
      const aborter = new AbortController();
      const timeout = setTimeout(() => aborter.abort(), 55000);

      try {
        const resp = await fetch(manual ? document.getElementById("manualBtn").formAction : form.action, {
          signal: aborter.signal,
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
            "X-Requested-With": "fetch",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            project_name: nameVal,
            customer_request: textVal,
            submission_id: nonce,
          }),
        });

        let data = null;
        try {
          data = await resp.json();
        } catch (_parseErr) {
          data = null;
        }

        if (!resp.ok || !data || !data.ok) {
          let msg = (data && data.error) || "Unable to complete the analysis right now. Please try again.";
          const retryAfter = Number(resp.headers.get("Retry-After"));
          if (resp.status === 429 && retryAfter > 0) msg += " Retry in about " + Math.ceil(retryAfter / 60) + " minute(s).";
          setLoading(false);
          showError(msg + (manual ? "" : " You can also create a manual brief using the same input."));
          return;
        }

        clearPendingDraft();
        stopLoadingTimers();
        statusHint.textContent = "Opening your brief...";
        if (slowHint) slowHint.classList.add("d-none");
        window.location.assign(data.redirect_url);
      } catch (_netErr) {
        setLoading(false);
        showError("The request was interrupted. Your input is preserved. Retry to resume the same request rather than create a duplicate.");
      } finally {
        clearTimeout(timeout);
      }
    });
  }

  // ---------------------------------------------------------------------------
  // RESULT WORKSPACE: Editing, saving snapshots, source linking, copying
  // ---------------------------------------------------------------------------
  function initResultPage() {
    const dataNode = document.getElementById("rtiData");
    if (!dataNode) return;

    const appData = JSON.parse(dataNode.textContent || "{}");
    const prefersReduced =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let copyPayload = appData.copyPayload || { brief: "", questions: "", deliverables: "" };
    let reqCodes = Array.isArray(appData.requirementCodes) ? [...appData.requirementCodes] : [];
    let isDirty = false;
    let isSaving = false;
    const statusFilter = document.getElementById("reqFilterBar");
    let highlightTimer = null;

    // Apply initial deliverable progress bar width without inline HTML style attribute (CSP-safe)
    const initialProgressBar = document.getElementById("deliverableProgressBar");
    if (initialProgressBar && initialProgressBar.dataset.progressPct !== undefined) {
      initialProgressBar.style.width = initialProgressBar.dataset.progressPct + "%";
    }

    // Initialize Bootstrap tooltips (e.g., unverified wording labels)
    if (window.bootstrap && window.bootstrap.Tooltip) {
      document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((tipEl) => {
        new window.bootstrap.Tooltip(tipEl, { trigger: "hover focus click" });
      });
    }

    // Mobile toggle button label for Original Customer Request collapse
    const origCollapse = document.getElementById("originalRequestCollapse");
    const origToggleBtn = document.getElementById("toggleOriginalRequestBtn");
    if (origCollapse && origToggleBtn) {
      origCollapse.addEventListener("shown.bs.collapse", () => {
        origToggleBtn.textContent = "Hide original request";
      });
      origCollapse.addEventListener("hidden.bs.collapse", () => {
        origToggleBtn.textContent = "Show original request";
      });
    }

    const projectNameInput = document.getElementById("projectNameInput");
    const projectSummaryInput = document.getElementById("projectSummaryInput");
    const changeSummaryInput = document.getElementById("changeSummaryInput");
    const saveChangesBtn = document.getElementById("saveChangesBtn");
    const saveBar = document.getElementById("saveBar");
    const unsavedBadge = document.getElementById("unsavedBadge");
    const versionBadge = document.getElementById("versionBadge");
    const updatedAtText = document.getElementById("updatedAtText");
    const mainWorkspace = document.querySelector("main");
    const conflictBanner = document.getElementById("saveConflictBanner");
    document.getElementById("reloadLatestBrief")?.addEventListener("click", () => window.location.reload());
    const briefPreviewPre = document.getElementById("briefPreviewPre");
    const briefSyncStatus = document.getElementById("briefSyncStatus");

    const reqsContainer = document.getElementById("requirementsContainer");
    const questionsContainer = document.getElementById("questionsContainer");
    const deliverablesContainer = document.getElementById("deliverablesContainer");
    const reqSearchInput = document.getElementById("reqSearchInput");
    const reqEmptyFilterMsg = document.getElementById("reqEmptyFilterMsg");

    function markDirty() {
      isDirty = true;
      if (unsavedBadge) unsavedBadge.classList.remove("d-none");
      if (saveBar) saveBar.classList.add("has-edits");
      if (briefSyncStatus) briefSyncStatus.textContent = "Unsaved edits — click Save Changes to refresh & version";
    }

    function clearDirty(version) {
      isDirty = false;
      if (unsavedBadge) unsavedBadge.classList.add("d-none");
      if (saveBar) saveBar.classList.remove("has-edits");
      if (briefSyncStatus) briefSyncStatus.textContent = "Synced with saved v" + version;
    }

    window.addEventListener("beforeunload", (e) => {
      if (isDirty || isSaving) {
        e.preventDefault();
        e.returnValue = "";
      }
    });

    function buildReqCodeSelect(className, selectedCode, emptyLabel) {
      const sel = el("select", "form-select form-select-sm form-control-app " + className);
      const blank = el("option", "", emptyLabel);
      blank.value = "";
      sel.appendChild(blank);
      reqCodes.forEach((code) => {
        const opt = el("option", "", code);
        opt.value = code;
        if (code === selectedCode) opt.selected = true;
        sel.appendChild(opt);
      });
      return sel;
    }

    function refreshAllReqDropdowns() {
      const selectors = [
        { sel: ".q-ref-select", empty: "General" },
        { sel: ".d-ref-select", empty: "No link" },
      ];
      selectors.forEach(({ sel, empty }) => {
        document.querySelectorAll(sel).forEach((dropdown) => {
          const prev = dropdown.value;
          dropdown.textContent = "";
          const blank = el("option", "", empty);
          blank.value = "";
          dropdown.appendChild(blank);
          reqCodes.forEach((code) => {
            const opt = el("option", "", code);
            opt.value = code;
            if (code === prev) opt.selected = true;
            dropdown.appendChild(opt);
          });
        });
      });
    }

    function updateDeliverableProgress(doneCount, totalCount) {
      const pct = totalCount > 0 ? Math.round((doneCount * 100) / totalCount) : 0;
      const lbl = document.getElementById("deliverableProgressLabel");
      const bar = document.getElementById("deliverableProgressBar");

      if (lbl) lbl.textContent = doneCount + " of " + totalCount + " completed (" + pct + "%)";
      if (bar) {
        bar.style.width = pct + "%";
        bar.parentElement.setAttribute("aria-valuenow", String(pct));
      }

    }

    function updateTabCounts() {
      const rCount = reqsContainer ? reqsContainer.querySelectorAll(".req-card").length : 0;
      const qCount = questionsContainer ? questionsContainer.querySelectorAll(".q-card").length : 0;
      const dCount = deliverablesContainer ? deliverablesContainer.querySelectorAll(".d-card").length : 0;
      const tr = document.getElementById("tabCountReqs");
      const tq = document.getElementById("tabCountQuestions");
      const td = document.getElementById("tabCountDeliverables");
      refreshReviewCounts();
      if (tr) tr.textContent = String(rCount);
      if (tq) tq.textContent = String(qCount);
      if (td) td.textContent = String(dCount);
    }

    function updateKpis(counts) {
      if (!counts) return;
      refreshReviewCounts();
      updateDeliverableProgress(counts.deliverables_completed, counts.deliverables_total);
    }

    function syncReqCardVisuals(card) {
      const cls = card.querySelector(".req-class-select").value;
      const clar = card.querySelector(".req-clar-select").value;
      const appr = card.querySelector(".req-appr-select").value;

      card.setAttribute("data-classification", cls);
      card.setAttribute("data-approval", appr);
      card.classList.remove("req-border-confirmed", "req-border-unclear", "req-border-missing");
      card.classList.add("req-border-" + cls.toLowerCase());

      const badge = card.querySelector(".req-class-badge");
      if (badge) {
        badge.className = "status-pill req-class-badge pill-" + cls.toLowerCase();
        badge.textContent = appr === "Rejected" ? "Rejected" : cls.charAt(0) + cls.slice(1).toLowerCase();
      }

      const clarChip = card.querySelector(".clar-chip strong");
      if (clarChip) clarChip.textContent = clar;

      const apprChipWrap = card.querySelector(".appr-chip");
      if (apprChipWrap) {
        apprChipWrap.classList.toggle("meta-chip-approved", appr === "Approved");
        const strong = apprChipWrap.querySelector("strong");
        if (strong) strong.textContent = appr;
      }
    }

    // Filter + Search Requirements
    function applyRequirementFilters() {
      if (!reqsContainer) return;
      const q = (reqSearchInput ? reqSearchInput.value : "").trim().toLowerCase();
      const activeFilter = statusFilter.value;
      let visible = 0;

      reqsContainer.querySelectorAll(".req-card").forEach((card) => {
        const cls = card.getAttribute("data-classification");
        const appr = card.getAttribute("data-approval");
        const code = (card.getAttribute("data-req-code") || "").toLowerCase();
        const title = (card.querySelector(".req-title-input")?.value || "").toLowerCase();
        const desc = (card.querySelector(".req-desc-input")?.value || "").toLowerCase();

        let matchFilter = true;
        if (activeFilter === "PENDING_APPROVAL") {
          matchFilter = !["Approved", "Rejected"].includes(appr);
        } else if (activeFilter === "REJECTED") {
          matchFilter = appr === "Rejected";
        } else if (activeFilter !== "ALL") {
          matchFilter = cls === activeFilter;
        }

        const matchSearch = !q || code.includes(q) || title.includes(q) || desc.includes(q);
        const show = matchFilter && matchSearch;
        card.classList.toggle("d-none", !show);
        if (show) visible += 1;
      });

      if (reqEmptyFilterMsg) reqEmptyFilterMsg.classList.toggle("d-none", visible > 0);
    }

    function refreshReviewCounts() {
      const cards = Array.from(reqsContainer.querySelectorAll(".req-card"));
      const approved = cards.filter(card => card.dataset.approval === "Approved").length;
      document.getElementById("kpiApproved").textContent = approved + " / " + cards.length;
      for (const option of statusFilter.options) {
        if (["ALL", "PENDING_APPROVAL", "REJECTED"].includes(option.value)) continue;
        const count = cards.filter(card => card.dataset.classification === option.value).length;
        option.textContent = option.value[0] + option.value.slice(1).toLowerCase() + " (" + count + ")";
      }
    }
    function resetFilters() {
      statusFilter.value = "ALL";
      reqSearchInput.value = "";
      applyRequirementFilters();
    }
    function openRequirement(card) {
      if (card.classList.contains("d-none")) resetFilters();
      const details = card.querySelector(".req-disclosure");
      if (details) details.open = true;
      card.querySelector("summary")?.focus({preventScroll: true});
      card.scrollIntoView({behavior: prefersReduced ? "auto" : "smooth", block: "start"});
    }
    applyRequirementFilters();
    document.addEventListener("impact:open", ({detail}) => {
      const card = document.querySelector('.req-card[data-req-code="' + CSS.escape(detail) + '"]');
      if (card) {
        document.getElementById("tab-requirements").click();
        requestAnimationFrame(() => openRequirement(card));
      }
    });
    statusFilter.addEventListener("change", applyRequirementFilters);
    if (reqSearchInput) {
      reqSearchInput.addEventListener("input", applyRequirementFilters);
    }

    // Bidirectional Source-Quote Highlighting
    function clearHighlights() {
      if (highlightTimer) {
        clearTimeout(highlightTimer);
        highlightTimer = null;
      }
      document.querySelectorAll(".source-mark.active-highlight").forEach((m) => m.classList.remove("active-highlight"));
      document.querySelectorAll(".req-card.active-card").forEach((c) => c.classList.remove("active-card"));
    }

    function ensureOriginalRequestVisible(callback) {
      if (!origCollapse || window.innerWidth >= 992 || origCollapse.classList.contains("show")) {
        callback();
        return;
      }
      if (window.bootstrap && window.bootstrap.Collapse) {
        const onShown = () => {
          origCollapse.removeEventListener("shown.bs.collapse", onShown);
          callback();
        };
        origCollapse.addEventListener("shown.bs.collapse", onShown);
        window.bootstrap.Collapse.getOrCreateInstance(origCollapse, { toggle: false }).show();
      } else {
        origCollapse.classList.add("show");
        callback();
      }
    }

    function highlightRequirementAndSource(code, fromQuoteButton) {
      if (!code) return;
      clearHighlights();

      // Switch to Requirements tab if needed
      const reqTabBtn = document.getElementById("tab-requirements");
      if (reqTabBtn && window.bootstrap && window.bootstrap.Tab) {
        window.bootstrap.Tab.getOrCreateInstance(reqTabBtn).show();
      }

      const scrollBehavior = prefersReduced ? "auto" : "smooth";

      if (fromQuoteButton) {
        ensureOriginalRequestVisible(() => {
          const box = document.getElementById("originalRequestBox");
          const marks = document.querySelectorAll('.source-mark[data-req-code="' + CSS.escape(code) + '"]');
          if (marks.length > 0) {
            marks.forEach((mark) => mark.classList.add("active-highlight"));
            marks[0].scrollIntoView({ behavior: scrollBehavior, block: "center" });
            showToast("Quote verified verbatim");
          } else if (box) {
            box.scrollIntoView({ behavior: scrollBehavior, block: "center" });
          }
          highlightTimer = setTimeout(clearHighlights, 2000);
        });
        return;
      }

      const card = document.querySelector('.req-card[data-req-code="' + CSS.escape(code) + '"]');
      if (card) {
        openRequirement(card);
        card.classList.add("active-card");
      }
      const marks = document.querySelectorAll('.source-mark[data-req-code="' + CSS.escape(code) + '"]');
      marks.forEach((mark) => mark.classList.add("active-highlight"));
      highlightTimer = setTimeout(clearHighlights, 2000);
    }

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        clearHighlights();
      }
    });

    document.querySelectorAll("[data-jump-conflicts='true']").forEach((jumpBtn) => {
      jumpBtn.addEventListener("click", () => {
        clearHighlights();
        const reqTabBtn = document.getElementById("tab-requirements");
        if (reqTabBtn && window.bootstrap && window.bootstrap.Tab) {
          window.bootstrap.Tab.getOrCreateInstance(reqTabBtn).show();
        }
        const conflicts = document.querySelectorAll('.req-card[data-conflict="true"]');
        if (conflicts.length > 0) {
          resetFilters();
          conflicts.forEach((card) => {
            card.classList.add("active-card");
          });
          openRequirement(conflicts[0]);
          highlightTimer = setTimeout(clearHighlights, 3600);
        }
      });
    });

    document.addEventListener("rti:review", event => {
      highlightRequirementAndSource(event.detail, false);
    });

    document.querySelectorAll(".source-mark[data-req-code]").forEach((mark) => {
      const code = mark.getAttribute("data-req-code");
      mark.addEventListener("click", () => highlightRequirementAndSource(code, false));
    });

    if (reqsContainer) {
      reqsContainer.addEventListener("click", (e) => {
        const quoteBtn = e.target.closest("[data-jump-code]");
        if (quoteBtn) {
          highlightRequirementAndSource(quoteBtn.getAttribute("data-jump-code"), true);
        }
      });

      reqsContainer.addEventListener("change", (e) => {
        const card = e.target.closest(".req-card");
        if (!card) return;
        if (e.target.matches(".req-class-select, .req-clar-select, .req-appr-select")) {
          syncReqCardVisuals(card);
          refreshReviewCounts();
          applyRequirementFilters();
        }
        markDirty();
      });

      reqsContainer.addEventListener("input", event => {
        if (event.target.matches(".req-title-input")) {
          const caption = event.target.closest(".req-card").querySelector(".req-caption");
          if (caption) caption.textContent = event.target.value.trim() || "Untitled requirement";
        }
        markDirty();
      });
    }

    // Re-measure after hidden tabs and disclosures become visible.
    if (!CSS.supports("field-sizing", "content")) {
      const wrapFields = ".project-title-input, .req-title-input, .d-desc-input, .d-dep-input";
      function fitField(field) {
        if (!field.clientWidth) return;
        field.style.height = "auto";
        field.style.height = (field.scrollHeight + field.offsetHeight - field.clientHeight) + "px";
      }
      const fitAll = () => document.querySelectorAll(wrapFields).forEach(fitField);
      document.addEventListener("input", event => {
        if (event.target.matches(wrapFields)) fitField(event.target);
      });
      document.addEventListener("toggle", fitAll, true);
      document.addEventListener("shown.bs.tab", fitAll);
      window.addEventListener("resize", fitAll);
      document.fonts.ready.then(fitAll);
    }
    projectNameInput.addEventListener("keydown", event => {
      if (event.key === "Enter" && !event.isComposing) event.preventDefault();
    });
    projectNameInput.addEventListener("input", markDirty);
    if (projectSummaryInput) projectSummaryInput.addEventListener("input", markDirty);
    if (changeSummaryInput) changeSummaryInput.addEventListener("input", markDirty);

    // Questions events
    if (questionsContainer) {
      questionsContainer.addEventListener("input", () => markDirty());
      questionsContainer.addEventListener("change", () => markDirty());
      questionsContainer.addEventListener("click", (e) => {
        if (e.target.closest(".remove-item-btn")) {
          e.target.closest(".q-card")?.remove();
          updateTabCounts();
          markDirty();
        }
      });
    }

    // Deliverables events (instant checkbox persistence via API + full save for text edits)
    if (deliverablesContainer) {
      deliverablesContainer.addEventListener("input", (e) => {
        if (e.target.matches(".d-check-input")) return;
        if (e.target.matches(".d-dep-input")) {
          e.target.classList.toggle("d-dep-has-note", Boolean(e.target.value.trim()));
        }
        markDirty();
      });
      deliverablesContainer.addEventListener("change", async (e) => {
        const card = e.target.closest(".d-card");
        if (!card) return;

        if (e.target.matches(".d-check-input")) {
          const checked = e.target.checked;
          card.classList.toggle("d-card-done", checked);
          const descInput = card.querySelector(".d-desc-input");
          if (descInput) {
            descInput.classList.toggle("text-decoration-line-through", checked);
            descInput.classList.toggle("text-secondary", checked);
          }

          const dId = card.getAttribute("data-d-id");
          if (dId && !isDirty && !isSaving) {
            isSaving = true;
            if (mainWorkspace) { mainWorkspace.inert = true; mainWorkspace.setAttribute("aria-busy", "true"); }
            try {
              const resp = await fetch(appData.deliverablesApiUrl, {
                signal: AbortSignal.timeout(25000),
                method: "POST",
                headers: {
                  "Content-Type": "application/json",
                  Accept: "application/json",
                  "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify({
                  deliverable_id: Number(dId),
                  completed: checked,
                  base_version: Number(versionBadge.textContent.trim().slice(1)),
                }),
              });
              const result = await resp.json();
              if (resp.ok && result.ok) {
                versionBadge.textContent = "v" + result.current_version;
                if (updatedAtText) updatedAtText.textContent = "Updated " + result.updated_at;
                clearDirty(result.current_version);
                if (conflictBanner) conflictBanner.hidden = true;
                document.dispatchEvent(new CustomEvent("impact:update", {detail: result.graph}));
                updateDeliverableProgress(
                  result.counts.deliverables_completed,
                  result.counts.deliverables_total
                );
                if (result.copy_payload) {
                  copyPayload.brief = result.copy_payload.brief;
                  copyPayload.deliverables = result.copy_payload.deliverables;
                  if (briefPreviewPre && !isDirty) briefPreviewPre.textContent = copyPayload.brief;
                }
                showToast(checked ? "Deliverable marked completed." : "Deliverable reopened.");
                return;
              }
              if (resp.status === 409 && conflictBanner) {
                conflictBanner.hidden = false;
                conflictBanner.querySelector("p").textContent = "A newer revision exists. Reload the latest brief before changing deliverable status.";
              }
            } catch (_err) {
              // Fall back to dirty state so user can save manually
            } finally {
              isSaving = false;
              if (mainWorkspace) { mainWorkspace.inert = false; mainWorkspace.removeAttribute("aria-busy"); }
            }
          }
          markDirty();
        } else {
          markDirty();
        }
      });

      deliverablesContainer.addEventListener("click", (e) => {
        if (e.target.closest(".remove-item-btn")) {
          e.target.closest(".d-card")?.remove();
          updateTabCounts();
          markDirty();
        }
      });
    }

    function labelNewControls(card) {
      for (const label of card.querySelectorAll("label")) {
        label.nextElementSibling?.setAttribute("aria-label", label.textContent);
      }
      const names = {
        ".q-ref-select, .d-ref-select": "Linked requirement",
        ".q-priority-select": "Priority", ".q-status-select": "Question status",
        ".d-check-input": "Completed", ".d-desc-input": "Deliverable description",
        ".d-status-select": "Deliverable status", ".d-dep-input": "Dependency note"
      };
      for (const [selector, label] of Object.entries(names)) {
        card.querySelector(selector)?.setAttribute("aria-label", label);
      }
    }

    // Add Requirement
    document.getElementById("addRequirementBtn")?.addEventListener("click", () => {
      const card = el("article", "req-card req-border-unclear");
      card.setAttribute("data-is-new", "true");
      card.setAttribute("data-classification", "UNCLEAR");
      card.setAttribute("data-approval", "Pending Review");

      const header = el("div", "req-card-header d-flex flex-wrap justify-content-between align-items-center gap-2");
      const left = el("div", "d-flex align-items-center gap-2");
      left.appendChild(el("span", "req-code", "NEW"));
      left.appendChild(el("span", "status-pill pill-unclear req-class-badge", "Unclear"));
      header.appendChild(left);

      const right = el("div", "d-flex align-items-center gap-2");
      right.appendChild(el("span", "meta-chip clar-chip", "Manual entry"));
      const removeBtn = el("button", "btn-remove-item remove-new-req-btn", "Remove");
      removeBtn.type = "button";
      removeBtn.addEventListener("click", () => {
        card.remove();
        applyRequirementFilters();
        updateTabCounts();
      });
      right.appendChild(removeBtn);
      header.appendChild(right);

      const body = el("div", "req-card-body");

      const row1 = el("div", "row g-2 mb-2");
      const cTitle = el("div", "col-md-7");
      cTitle.appendChild(el("label", "form-label-xs", "Title"));
      const titleInput = el("textarea", "form-control form-control-sm form-control-app req-title-input");
      titleInput.rows = 1;
      titleInput.maxLength = 180;
      titleInput.placeholder = "Short requirement title";
      cTitle.appendChild(titleInput);

      const cClass = el("div", "col-md-5");
      cClass.appendChild(el("label", "form-label-xs", "Classification"));
      const classSel = el("select", "form-select form-select-sm form-control-app req-class-select");
      [
        ["CONFIRMED", "Confirmed (Green)"],
        ["UNCLEAR", "Unclear (Amber)"],
        ["MISSING", "Missing (Red)"],
      ].forEach(([val, lbl]) => {
        const o = el("option", "", lbl);
        o.value = val;
        if (val === "UNCLEAR") o.selected = true;
        classSel.appendChild(o);
      });
      cClass.appendChild(classSel);
      row1.appendChild(cTitle);
      row1.appendChild(cClass);

      const descWrap = el("div", "mb-2");
      descWrap.appendChild(el("label", "form-label-xs", "Requirement description"));
      const descInput = el("textarea", "form-control form-control-sm form-control-app req-desc-input");
      descInput.rows = 2;
      descInput.placeholder = "Describe the confirmed requirement, uncertainty, or missing decision...";
      descWrap.appendChild(descInput);

      const srcWrap = el("div", "mb-2");
      srcWrap.appendChild(el("label", "form-label-xs", "Optional verbatim quote from original request (verified on save)"));
      const srcInput = el("input", "form-control form-control-sm form-control-app req-source-input");
      srcInput.type = "text";
      srcInput.placeholder = "Exact phrase from customer request, or leave blank";
      srcWrap.appendChild(srcInput);

      const row2 = el("div", "row g-2 pt-2 border-top");
      const cClar = el("div", "col-sm-6 col-md-4");
      cClar.appendChild(el("label", "form-label-xs", "Clarification status"));
      const clarSel = el("select", "form-select form-select-sm form-control-app req-clar-select");
      ["Not Required", "Pending Clarification", "Clarified"].forEach((opt) => {
        const o = el("option", "", opt);
        o.value = opt;
        if (opt === "Pending Clarification") o.selected = true;
        clarSel.appendChild(o);
      });
      cClar.appendChild(clarSel);

      const cAppr = el("div", "col-sm-6 col-md-4");
      cAppr.appendChild(el("label", "form-label-xs", "Approval status (manual)"));
      const apprSel = el("select", "form-select form-select-sm form-control-app req-appr-select");
      ["Pending Review", "Needs Clarification", "Ready for Approval", "Approved", "Rejected"].forEach((opt) => {
        const o = el("option", "", opt);
        o.value = opt;
        if (opt === "Pending Review") o.selected = true;
        apprSel.appendChild(o);
      });
      cAppr.appendChild(apprSel);

      const cApprover = el("div", "col-md-4");
      cApprover.appendChild(el("label", "form-label-xs", "Reviewer name (optional)"));
      const approverInput = el("input", "form-control form-control-sm form-control-app req-approver-input");
      approverInput.type = "text";
      cApprover.appendChild(approverInput);

      row2.appendChild(cClar);
      row2.appendChild(cAppr);
      row2.appendChild(cApprover);

      body.appendChild(row1);
      body.appendChild(descWrap);
      body.appendChild(srcWrap);
      body.appendChild(row2);
      const notes = el("input", "form-control form-control-sm form-control-app mt-2 req-notes");
      notes.maxLength = 500;
      notes.placeholder = "Decision notes (optional)";
      notes.setAttribute("aria-label", "Decision notes");
      body.appendChild(notes);

      card.appendChild(header);
      card.appendChild(body);
      resetFilters();
      labelNewControls(card);
      reqsContainer.appendChild(card);
      applyRequirementFilters();
      resetFilters();
      updateTabCounts();
      markDirty();
      titleInput.focus();
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });

    // Add Question
    document.getElementById("addQuestionBtn")?.addEventListener("click", () => {
      document.getElementById("noQuestionsMsg")?.remove();
      const card = el("div", "sub-card q-card");

      const top = el("div", "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2");
      const controls = el("div", "d-flex flex-wrap align-items-center gap-2");

      const refSel = buildReqCodeSelect("q-ref-select w-auto", "", "General");
      const prioSel = el("select", "form-select form-select-sm form-control-app w-auto q-priority-select");
      ["High", "Medium", "Low"].forEach((opt) => {
        const o = el("option", "", opt + " Priority");
        o.value = opt;
        if (opt === "Medium") o.selected = true;
        prioSel.appendChild(o);
      });
      const statSel = el("select", "form-select form-select-sm form-control-app w-auto q-status-select");
      ["Open", "Asked", "Answered", "Resolved"].forEach((opt) => {
        const o = el("option", "", opt);
        o.value = opt;
        statSel.appendChild(o);
      });
      controls.appendChild(refSel);
      controls.appendChild(prioSel);
      controls.appendChild(statSel);

      const rm = el("button", "btn-remove-item remove-item-btn", "Remove");
      rm.type = "button";
      top.appendChild(controls);
      top.appendChild(rm);

      const qWrap = el("div", "mb-2");
      qWrap.appendChild(el("label", "form-label-xs", "Question"));
      const qInput = el("textarea", "form-control form-control-sm form-control-app q-text-input");
      qInput.rows = 2;
      qInput.placeholder = "Write a clear question to send to the customer...";
      qWrap.appendChild(qInput);

      const row = el("div", "row g-2");
      const cReason = el("div", "col-md-6");
      cReason.appendChild(el("label", "form-label-xs", "Why this is needed"));
      const rInput = el("textarea", "form-control form-control-sm form-control-app q-reason-input");
      rInput.rows = 2;
      cReason.appendChild(rInput);

      const cResp = el("div", "col-md-6");
      cResp.appendChild(el("label", "form-label-xs", "Customer response (optional)"));
      const respInput = el("textarea", "form-control form-control-sm form-control-app q-response-input");
      respInput.rows = 2;
      respInput.placeholder = "Paste customer's answer once received...";
      cResp.appendChild(respInput);
      const recorder = el("input", "form-control form-control-sm form-control-app mt-2 q-recorder");
      recorder.maxLength = 120;
      recorder.placeholder = "Recorded by (optional)";
      recorder.setAttribute("aria-label", "Response recorded by");
      cResp.append(recorder, el("small", "response-date text-secondary"));

      row.appendChild(cReason);
      row.appendChild(cResp);

      card.appendChild(top);
      card.appendChild(qWrap);
      card.appendChild(row);
      labelNewControls(card);
      questionsContainer.appendChild(card);
      updateTabCounts();
      markDirty();
      qInput.focus();
    });

    // Add Deliverable
    document.getElementById("addDeliverableBtn")?.addEventListener("click", () => {
      document.getElementById("noDeliverablesMsg")?.remove();
      const card = el("div", "sub-card d-card");
      const flex = el("div", "d-flex align-items-start gap-2 gap-md-3");

      const checkWrap = el("div", "form-check pt-1 flex-shrink-0");
      const chk = el("input", "form-check-input d-check-input");
      chk.type = "checkbox";
      checkWrap.appendChild(chk);

      const main = el("div", "flex-grow-1 min-w-0");

      const descWrap = el("div", "mb-2");
      const descIn = el("textarea", "form-control form-control-sm form-control-app d-desc-input");
      descIn.rows = 1;
      descIn.maxLength = 500;
      descIn.placeholder = "Deliverable description...";
      descWrap.appendChild(descIn);

      const row = el("div", "row g-2 align-items-center mb-2");

      const cRef = el("div", "col-5 col-sm-3");
      cRef.appendChild(buildReqCodeSelect("d-ref-select", "", "No link"));

      const cStat = el("div", "col-7 col-sm-5");
      const statSel = el("select", "form-select form-select-sm form-control-app d-status-select");
      ["Confirmed Scope", "Pending Clarification", "Blocked by Missing Decision", "Completed"].forEach((opt) => {
        const o = el("option", "", opt);
        o.value = opt;
        statSel.appendChild(o);
      });
      cStat.appendChild(statSel);

      const cRm = el("div", "col-12 col-sm-4 text-sm-end");
      const rm = el("button", "btn-remove-item text-nowrap remove-item-btn", "Remove");
      rm.type = "button";
      cRm.appendChild(rm);

      row.appendChild(cRef);
      row.appendChild(cStat);
      row.appendChild(cRm);

      const depWrap = el("div", "");
      const depIn = el("textarea", "form-control form-control-sm form-control-app d-dep-input");
      depIn.rows = 1;
      depIn.maxLength = 400;
      depIn.placeholder = "Dependency note";
      depWrap.appendChild(depIn);

      main.appendChild(descWrap);
      main.appendChild(row);
      main.appendChild(depWrap);
      flex.appendChild(checkWrap);
      flex.appendChild(main);
      card.appendChild(flex);
      labelNewControls(card);
      deliverablesContainer.appendChild(card);
      updateTabCounts();
      markDirty();
      descIn.focus();
    });

    // Collect full payload from editable controls
    function collectPayload() {
      const requirements = [];
      reqsContainer.querySelectorAll(".req-card").forEach((card) => {
        const isNew = card.getAttribute("data-is-new") === "true";
        const item = {
          title: card.querySelector(".req-title-input").value.trim(),
          description: card.querySelector(".req-desc-input").value.trim(),
          classification: card.querySelector(".req-class-select").value,
          clarification_status: card.querySelector(".req-clar-select").value,
          approval_status: card.querySelector(".req-appr-select").value,
          approval_notes: card.querySelector(".req-notes").value.trim(),
          approver_name: card.querySelector(".req-approver-input").value.trim(),
        };
        if (isNew) {
          item.is_new = true;
          item.source_quote = (card.querySelector(".req-source-input")?.value || "").trim();
        } else {
          item.id = Number(card.getAttribute("data-req-id"));
        }
        requirements.push(item);
      });

      const clarification_questions = [];
      questionsContainer.querySelectorAll(".q-card").forEach((card) => {
        const qText = card.querySelector(".q-text-input").value.trim();
        if (!qText) return;
        clarification_questions.push({
          id: Number(card.dataset.qId) || null,
          recorded_by: card.querySelector(".q-recorder").value.trim(),
          requirement_code: card.querySelector(".q-ref-select").value,
          priority: card.querySelector(".q-priority-select").value,
          status: card.querySelector(".q-status-select").value,
          question: qText,
          reason: card.querySelector(".q-reason-input").value.trim(),
          response: card.querySelector(".q-response-input").value.trim(),
        });
      });

      const deliverables = [];
      deliverablesContainer.querySelectorAll(".d-card").forEach((card) => {
        const desc = card.querySelector(".d-desc-input").value.trim();
        if (!desc) return;
        deliverables.push({
          requirement_code: card.querySelector(".d-ref-select").value,
          description: desc,
          completed: card.querySelector(".d-check-input").checked,
          status: card.querySelector(".d-status-select").value,
          dependency_note: card.querySelector(".d-dep-input").value.trim(),
        });
      });

      return {
        project_name: projectNameInput.value.trim().replace(/[\r\n]+/g, " "),
        project_summary: projectSummaryInput.value.trim(),
        edited_by: document.getElementById("editedBy").value.trim(),
        change_source: document.getElementById("changeSource").value.trim(),
        change_summary: changeSummaryInput.value.trim(),
        requirements,
        clarification_questions,
        deliverables,
      };
    }

    const matrix = document.getElementById("traceMatrix");
    function refreshMatrix() {
      if (!matrix?.open) return;
      const tbody = matrix.querySelector("tbody");
      tbody.replaceChildren();
      const data = collectPayload();
      const cards = [...reqsContainer.querySelectorAll(".req-card")];
      const addRow = (code, title, quote, decision) => {
        const row = tbody.insertRow();
        const match = item => item.requirement_code === code;
        const questions = data.clarification_questions.filter(match)
          .map(q => q.question + " (" + q.status + ")" + (q.response ? " " + q.response : ""));
        const deliveries = data.deliverables.filter(match).map(d => d.description + " (" + d.status + ")");
        const cells = [[title], [quote], questions, deliveries, [decision]];
        for (const items of cells) {
          const cell = row.insertCell();
          for (const item of items.length ? items : ["-"]) cell.appendChild(el("div", "mb-1", item));
        }
      };
      data.requirements.forEach((r, i) => {
        const code = cards[i].dataset.reqCode || "NEW";
        const quote = cards[i].querySelector(".source-quote-btn")?.textContent.trim();
        addRow(code, code + " " + r.title, quote || "No verified quote", r.approval_status);
      });
      if ([...data.deliverables, ...data.clarification_questions].some(item => !item.requirement_code)) {
        addRow("", "Unlinked", "-", "-");
      }
      if (!tbody.rows.length) {
        const empty = tbody.insertRow().insertCell();
        empty.colSpan = 5;
        empty.textContent = "Add a requirement to start tracing links.";
      }
    }
    matrix?.addEventListener("toggle", refreshMatrix);
    document.getElementById("tab-brief")?.addEventListener("shown.bs.tab", refreshMatrix);

    // Save edits -> creates new SQLite version snapshot (zero Gemini calls)
    async function saveEdits() {
      if (isSaving) return;
      const payload = collectPayload();

      if (!payload.project_name) {
        showToast("Project name cannot be empty.", true);
        projectNameInput.focus();
        return;
      }

      const invalidReq = payload.requirements.find((r) => !r.title || !r.description);
      if (invalidReq) {
        document.getElementById("tab-requirements").click();
        const invalidCard = Array.from(reqsContainer.querySelectorAll(".req-card")).find(card =>
          !card.querySelector(".req-title-input").value.trim() || !card.querySelector(".req-desc-input").value.trim()
        );
        if (invalidCard) openRequirement(invalidCard);
        showToast("Every requirement must have both a title and a description.", true);
        return;
      }

      isSaving = true;
      if (mainWorkspace) { mainWorkspace.inert = true; mainWorkspace.setAttribute("aria-busy", "true"); }
      if (conflictBanner) conflictBanner.hidden = true;
      saveChangesBtn.disabled = true;
      saveChangesBtn.querySelector(".save-label")?.classList.add("d-none");
      saveChangesBtn.querySelector(".save-spinner")?.classList.remove("d-none");

      try {
        payload.base_version = Number(versionBadge.textContent.trim().slice(1));
        const resp = await fetch(appData.saveUrl, {
          method: "POST",
          signal: AbortSignal.timeout(25000),
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify(payload),
        });
        const data = await resp.json();

        if (!resp.ok || !data.ok) {
          if (resp.status === 409 && conflictBanner) {
            conflictBanner.hidden = false;
            conflictBanner.querySelector("p").textContent = "Someone saved a newer revision. Your edits are still on screen and have not overwritten their changes. Copy your changes if needed, then reload the latest brief before editing again.";
          }
          showToast(data.error || "Could not save changes.", true);
          return;
        }

        const hadNew = reqsContainer.querySelector('[data-is-new="true"]') !== null;
        const analysis = data.analysis;
        copyPayload = data.copy_payload;
        reqCodes = analysis.requirements.map((r) => r.requirement_code);

        document.querySelector("#miniSummaryBar span").textContent = projectNameInput.value;
        if (versionBadge) versionBadge.textContent = "v" + analysis.current_version;
        if (updatedAtText) updatedAtText.textContent = "Updated " + analysis.updated_at;
        if (changeSummaryInput) changeSummaryInput.value = "";
        if (briefPreviewPre) briefPreviewPre.textContent = copyPayload.brief;

        // Re-sync deliverable row IDs so subsequent checkbox toggles persist directly
        deliverablesContainer.querySelectorAll(".d-card").forEach((card, idx) => {
          if (analysis.deliverables[idx]) {
            card.setAttribute("data-d-id", String(analysis.deliverables[idx].id));
          }
        });

        const notice = document.getElementById("impactNotice");
        document.dispatchEvent(new CustomEvent("impact:update", {detail: data.graph}));
        notice.querySelector("span").textContent = data.impact.join(" ");
        notice.classList.toggle("d-none", !data.impact.length);
        document.getElementById("changeSource").value = "";
        const rows = new Map(analysis.requirements.map(r => [String(r.id), r]));
        reqsContainer.querySelectorAll("[data-req-id]").forEach(card => {
          const r = rows.get(card.dataset.reqId);
          if (!r) return;
          card.querySelector(".req-appr-select").value = r.approval_status;
          card.querySelector(".req-approver-input").value = r.approver_name;
          card.querySelector(".req-notes").value = r.approval_notes;
          card.querySelector(".decision-date").textContent = r.decision_date;
          syncReqCardVisuals(card);
        });
        const questionCards = [...questionsContainer.querySelectorAll(".q-card")]
          .filter(card => card.querySelector(".q-text-input").value.trim());
        questionCards.forEach((card, i) => {
          const q = analysis.clarification_questions[i];
          card.dataset.qId = q.id;
          card.querySelector(".q-status-select").value = q.status;
          card.querySelector(".q-recorder").value = q.recorded_by;
          card.querySelector(".response-date").textContent = q.response_date;
        });
        applyRequirementFilters();
        updateKpis(analysis.counts);
        refreshAllReqDropdowns();
        refreshMatrix();
        clearDirty(analysis.current_version);
        showToast(data.impact.length ? "Saved. Open Team dashboard to review affected items." : "Saved changes as version v" + analysis.current_version + ".");

        if (hadNew) {
          // Refresh once to render server-verified quote evidence for newly added requirement(s)
          setTimeout(() => window.location.reload(), 450);
        }
      } catch (_err) {
        showToast("Network error while saving changes. Your edits are still on screen.", true);
      } finally {
        isSaving = false;
        if (mainWorkspace) { mainWorkspace.inert = false; mainWorkspace.removeAttribute("aria-busy"); }
        saveChangesBtn.disabled = false;
        saveChangesBtn.querySelector(".save-label")?.classList.remove("d-none");
        saveChangesBtn.querySelector(".save-spinner")?.classList.add("d-none");
      }
    }

    if (saveChangesBtn) saveChangesBtn.addEventListener("click", saveEdits);
    document.getElementById("miniSaveBtn")?.addEventListener("click", saveEdits);

    // Copy buttons (build clear message if unsaved edits exist)
    function warnIfDirtyCopy(label) {
      if (isDirty) {
        return label + " Click Save Changes to include unsaved edits.";
      }
      return label;
    }

    document.getElementById("copyBriefBtnTop")?.addEventListener("click", () => {
      copyToClipboard(copyPayload.brief, warnIfDirtyCopy("Full project brief copied."));
    });
    document.getElementById("miniCopyBtn")?.addEventListener("click", () => {
      copyToClipboard(copyPayload.brief, warnIfDirtyCopy("Full project brief copied."));
    });
    document.getElementById("copyFullBriefBtn")?.addEventListener("click", () => {
      copyToClipboard(copyPayload.brief, warnIfDirtyCopy("Full project brief copied."));
    });
    document.getElementById("copyQuestionsBtn")?.addEventListener("click", () => {
      copyToClipboard(copyPayload.questions, warnIfDirtyCopy("Clarification questions copied."));
    });
    document.getElementById("copyQuestionsBtnBrief")?.addEventListener("click", () => {
      copyToClipboard(copyPayload.questions, warnIfDirtyCopy("Clarification questions copied."));
    });
    document.getElementById("copyDeliverablesBtn")?.addEventListener("click", () => {
      copyToClipboard(copyPayload.deliverables, warnIfDirtyCopy("Deliverables checklist copied."));
    });
    document.getElementById("copyDeliverablesBtnBrief")?.addEventListener("click", () => {
      copyToClipboard(copyPayload.deliverables, warnIfDirtyCopy("Deliverables checklist copied."));
    });
  }

  function parseUtcTimestamp(raw) {
    if (!raw) return null;
    const cleaned = raw.trim().replace(" UTC", "Z").replace(" ", "T");
    const parsed = new Date(cleaned);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }

  function formatRelativeTime(date) {
    const diffSec = Math.round((Date.now() - date.getTime()) / 1000);
    if (diffSec < 45) return "just now";
    const diffMin = Math.round(diffSec / 60);
    if (diffMin < 60) return diffMin === 1 ? "1 minute ago" : diffMin + " minutes ago";
    const diffHr = Math.round(diffMin / 60);
    if (diffHr < 24) return diffHr === 1 ? "1 hour ago" : diffHr + " hours ago";
    const diffDay = Math.round(diffHr / 24);
    if (diffDay < 30) return diffDay === 1 ? "1 day ago" : diffDay + " days ago";
    const diffMo = Math.round(diffDay / 30);
    if (diffMo < 12) return diffMo === 1 ? "1 month ago" : diffMo + " months ago";
    const diffYr = Math.round(diffDay / 365);
    return diffYr === 1 ? "1 year ago" : diffYr + " years ago";
  }

  function initSavedPage() {
    document.querySelectorAll(".js-relative-time[data-timestamp]").forEach((node) => {
      const date = parseUtcTimestamp(node.getAttribute("data-timestamp"));
      if (date) {
        node.textContent = formatRelativeTime(date);
      }
    });
  }

  function initHistoryPage() {
    document.querySelectorAll('[data-snapshot-toggle="true"]').forEach((btn) => {
      const targetSel = btn.getAttribute("data-bs-target");
      const targetEl = targetSel ? document.querySelector(targetSel) : null;
      if (!targetEl) return;
      targetEl.addEventListener("shown.bs.collapse", () => {
        btn.textContent = "Hide snapshot details";
      });
      targetEl.addEventListener("hidden.bs.collapse", () => {
        btn.textContent = "Inspect snapshot details";
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    const page = document.body.dataset.page || "";
    if (page === "index") {
      initIndexPage();
    } else if (page === "result") {
      initResultPage();
    } else if (page === "saved") {
      initSavedPage();
    } else if (page === "history") {
      initHistoryPage();
    }
  });
})();
