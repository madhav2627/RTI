/**
 * RTI – Shared UI Effects (Menu Toggle, Cursor Glass Spotlight, Scroll Reveal)
 * Runs cleanly on both `/` landing page and inner workspace pages.
 */

(function () {
  "use strict";

  const prefersReduced =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const hasFinePointer =
    window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  // Re-evaluate on history restores, when the document can come from memory.
  function setPageDirection() {
    const nav = window.navigation;
    const from = nav?.activation?.from;
    const current = nav?.currentEntry;
    const backwards = from && current && from.index > current.index;
    document.documentElement.dataset.direction = backwards ? "back" : "forward";
  }
  setPageDirection();
  window.addEventListener("pagereveal", setPageDirection);

  function initExamples() {
    const demo = document.querySelector(".trace-demo");
    if (!demo) return;
    const tabs = demo.querySelectorAll(".trace-review button");
    const notes = demo.querySelectorAll(".trace-review p");
    const quote = demo.querySelector("blockquote");
    const title = demo.querySelector("#scenarioName");
    const examples = [
      { title: title.textContent, quote: quote.innerHTML, notes: Array.from(notes, p => p.textContent) },
      {
        title: "Online shop",
        quote: '&ldquo;Customers should <span data-quote="0">pay by card</span> and get <span data-quote="1">fast shipping</span>.&rdquo;',
        notes: [
          "The checkout must accept card payments.",
          "Does fast shipping mean next-day delivery or dispatch within 24 hours?",
          "Which countries should the shop ship to? The message leaves this open."
        ]
      },
      {
        title: "Booking site",
        quote: '&ldquo;Let patients <span data-quote="0">book appointments online</span> and <span data-quote="1">send reminders</span>.&rdquo;',
        notes: [
          "Patients must be able to book appointments online.",
          "Should reminders go out by email, text message or both?",
          "Can patients cancel or reschedule online? The message only mentions booking."
        ]
      }
    ];
    let scenario = 0;
    let active = 1;
    function select(index) {
      active = index;
      tabs.forEach((button, i) => {
        button.setAttribute("aria-pressed", String(index === i));
        notes[i].hidden = index !== i;
      });
      quote.querySelectorAll("[data-quote]").forEach((phrase, i) => {
        phrase.classList.toggle("lit", index === i);
      });
      if (!prefersReduced && window.gsap) {
        window.gsap.fromTo(notes[index], { opacity: 0, y: 5 }, {
          opacity: 1, y: 0, duration: .25, overwrite: true
        });
      }
    }
    tabs.forEach((tab, i) => tab.addEventListener("click", () => select(i)));
    demo.querySelectorAll("[data-step]").forEach(button => button.addEventListener("click", () => {
      scenario = (scenario + Number(button.dataset.step) + examples.length) % examples.length;
      const example = examples[scenario];
      title.textContent = example.title;
      quote.innerHTML = example.quote;
      notes.forEach((p, i) => { p.textContent = example.notes[i]; });
      select(active);
    }));
  }

  function initHeaderMenu() {
    const toggle = document.getElementById("rtiMenuToggle");
    const menu = document.getElementById("rtiNavMenu");
    if (!toggle || !menu) return;

    function closeMenu() {
      menu.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
    }

    toggle.addEventListener("click", () => {
      const open = menu.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });

    menu.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", closeMenu);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && menu.classList.contains("is-open")) {
        closeMenu();
        toggle.focus();
      }
    });
  }

  function initSpotlightHover() {
    if (prefersReduced || !hasFinePointer) return;

    let activeCard = null;
    let rafPending = false;
    let nextX = 0;
    let nextY = 0;

    document.addEventListener(
      "pointermove",
      (e) => {
        const card = e.target.closest(".rti-spotlight");
        if (!card) {
          activeCard = null;
          return;
        }
        activeCard = card;
        const rect = card.getBoundingClientRect();
        nextX = e.clientX - rect.left;
        nextY = e.clientY - rect.top;

        if (!rafPending) {
          rafPending = true;
          window.requestAnimationFrame(() => {
            rafPending = false;
            if (activeCard) {
              activeCard.style.setProperty("--mx", nextX.toFixed(1) + "px");
              activeCard.style.setProperty("--my", nextY.toFixed(1) + "px");
            }
          });
        }
      },
      { passive: true }
    );
  }

  function initScrollReveal() {
    const nodes = document.querySelectorAll(".rti-reveal");
    if (!nodes.length) return;

    if (prefersReduced || !("IntersectionObserver" in window)) {
      nodes.forEach((n) => n.classList.add("is-visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -24px 0px" }
    );

    nodes.forEach((node) => observer.observe(node));
  }

  document.addEventListener("DOMContentLoaded", () => {
    initHeaderMenu();
    initExamples();

    if (!prefersReduced && window.gsap) {
      const entrance = document.querySelectorAll(".studio-heading, .editor, .studio-meta, .hero-copy > *");
      if (entrance.length) {
        window.gsap.from(entrance, {
          opacity: 0, y: 12, duration: .48, ease: "power2.out",
          stagger: .055, clearProps: "opacity,transform"
        });
      }
    }

    // Show quick actions once the full brief controls leave the viewport.
    const summary = document.getElementById("miniSummaryBar");
    const header = document.querySelector(".workspace-header");
    const nav = document.querySelector(".rti-header");
    if (summary && header && nav && "IntersectionObserver" in window) {
      const observer = new IntersectionObserver(([entry]) => {
        summary.hidden = entry.isIntersecting || entry.boundingClientRect.top > 0;
      }, { rootMargin: "-" + nav.offsetHeight + "px 0px 0px" });
      observer.observe(header);
    }
    initSpotlightHover();
    initScrollReveal();
  });
})();
