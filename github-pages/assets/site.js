(function () {
  function parsePageData() {
    const element = document.getElementById("page-data");
    if (!element) {
      return {};
    }

    try {
      return JSON.parse(element.textContent || "{}");
    } catch {
      return {};
    }
  }

  const pageData = parsePageData();
  const skillsByName = new Map((pageData.skills || []).map((skill) => [skill.name, skill]));

  function copyText(text, button) {
    if (!navigator.clipboard) {
      return;
    }

    navigator.clipboard.writeText(text).then(() => {
      if (!button || button.classList.contains("is-copied")) {
        return;
      }

      // Icon buttons hold an SVG, so swap child nodes instead of text only.
      const isIconButton = Boolean(button.querySelector("svg"));
      const originalNodes = Array.from(button.childNodes);
      const originalLabel = button.getAttribute("aria-label");
      button.classList.add("is-copied");
      button.replaceChildren(document.createTextNode(isIconButton ? "\u2713" : "Copied"));
      if (isIconButton) {
        button.setAttribute("aria-label", "Copied");
      }

      window.setTimeout(() => {
        button.classList.remove("is-copied");
        button.replaceChildren(...originalNodes);
        if (isIconButton && originalLabel !== null) {
          button.setAttribute("aria-label", originalLabel);
        }
      }, 1400);
    });
  }

  function initCopyButtons() {
    document.querySelectorAll("[data-copy]").forEach((button) => {
      button.addEventListener("click", () => copyText(button.dataset.copy || "", button));
    });
  }

  async function fetchLatestNuGetVersion(packageId) {
    const response = await fetch(`https://api.nuget.org/v3-flatcontainer/${packageId.toLowerCase()}/index.json`);
    if (!response.ok) {
      throw new Error(`NuGet returned ${response.status}`);
    }

    const payload = await response.json();
    const versions = Array.isArray(payload?.versions) ? payload.versions.filter((version) => typeof version === "string" && version) : [];
    return versions.length > 0 ? versions[versions.length - 1] : null;
  }

  function initNuGetVersionBadges() {
    const badges = Array.from(document.querySelectorAll("[data-nuget-package-id]"));
    if (badges.length === 0 || !window.fetch) {
      return;
    }

    const packageIds = Array.from(new Set(
      badges
        .map((badge) => badge.dataset.nugetPackageId || "")
        .filter((packageId) => packageId),
    ));

    packageIds.forEach(async (packageId) => {
      try {
        const version = await fetchLatestNuGetVersion(packageId);
        if (!version) {
          return;
        }

        badges
          .filter((badge) => badge.dataset.nugetPackageId === packageId)
          .forEach((badge) => {
            badge.textContent = `NuGet tool ${version}`;
            badge.href = `https://www.nuget.org/packages/${packageId}/${version}`;
            badge.dataset.nugetVersion = version;
          });
      } catch {
        // Keep the static fallback label when NuGet is unreachable.
      }
    });
  }

  function isInteractiveTarget(target, container) {
    if (!(target instanceof Element)) {
      return false;
    }

    const interactive = target.closest("a, button, input, textarea, select, summary, [role='button'], [role='link']");
    return Boolean(interactive && interactive !== container && container.contains(interactive));
  }

  function catalogUrl(value, local = false) {
    if (typeof value !== "string" || !value.trim()) return null;
    try {
      const url = new URL(value, window.location.href);
      if (url.username || url.password) return null;
      if (local && url.origin !== window.location.origin) return null;
      if (url.protocol === "https:" || (local && url.protocol === "http:")) {
        return url.href;
      }
    } catch {
      // Ignore malformed links from the catalog.
    }
    return null;
  }

  function setCatalogLink(link, value, local = false) {
    const href = catalogUrl(value, local);
    link.hidden = !href;
    if (href) link.href = href;
    else link.removeAttribute("href");
  }

  function initCardLinks() {
    document.querySelectorAll("[data-card-href]").forEach((card) => {
      const href = catalogUrl(card.dataset.cardHref, true);
      if (!href) {
        return;
      }

      card.addEventListener("click", (event) => {
        if (isInteractiveTarget(event.target, card)) {
          return;
        }

        window.location.href = href;
      });

      card.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") {
          return;
        }

        if (isInteractiveTarget(event.target, card)) {
          return;
        }

        event.preventDefault();
        window.location.href = href;
      });
    });
  }

  function initListingFilters() {
    const input = document.getElementById("search-input");
    const select = document.getElementById("filter-select");
    const homeResults = document.getElementById("home-search-results");
    const cards = Array.from((homeResults || document).querySelectorAll(".js-filter-card"));
    const tabs = Array.from(document.querySelectorAll(".filter-tab"));
    const grid = document.getElementById("listing-grid");
    const count = document.getElementById("listing-count");
    const emptyState = document.getElementById("listing-empty");
    const showAll = document.getElementById("show-all");
    const configuredListPath = pageData.querySyncPath || "";
    const listPath = configuredListPath ? new URL(configuredListPath, window.location.origin).pathname : window.location.pathname;

    if (!input && tabs.length === 0) {
      return;
    }

    const defaultCount = count?.textContent || "";
    const titles = new Map(cards.map((card) => [
      card,
      (card.querySelector("h3") || card.querySelector(".nuget-table-skill"))?.textContent.trim().toLowerCase() || "",
    ]));
    const filters = select
      ? Array.from(select.options, (option) => option.value)
      : tabs.map((tab) => tab.dataset.filter || "all");
    let activeFilter = select?.value || tabs.find((tab) => tab.classList.contains("is-active"))?.dataset.filter || "all";
    let isExpanded = !showAll;

    const params = new URLSearchParams(window.location.search);
    if (input && params.get("q")) {
      input.value = params.get("q");
    }
    if (filters.includes(params.get("filter"))) {
      activeFilter = params.get("filter");
    }

    // Matches in the name come before matches in the description.
    function rank(card, query) {
      if (!query) return 0;
      const position = titles.get(card).indexOf(query);
      if (position === 0) return 0;
      return position > 0 ? 1 : 2;
    }

    function applyFilters() {
      const query = (input?.value || "").trim().toLowerCase();
      const isFiltered = Boolean(query) || activeFilter !== "all";
      const limit = isExpanded || isFiltered ? Infinity : Number(showAll.dataset.pageSize);
      let visibleCount = 0;

      cards.forEach((card) => {
        const filterText = (card.dataset.filtertext || "").toLowerCase();
        const filterValue = card.dataset.collection || card.dataset.category || "";
        const matches = (!query || filterText.includes(query))
          && (activeFilter === "all" || filterValue === activeFilter);

        if (matches) {
          visibleCount += 1;
        }
        card.classList.toggle("is-hidden", !matches || visibleCount > limit);
      });

      if (grid) {
        const ordered = cards
          .map((card, index) => ({ card, index, rank: rank(card, query) }))
          .sort((left, right) => left.rank - right.rank || left.index - right.index);
        grid.append(...ordered.map((entry) => entry.card));
      }

      if (select) {
        select.value = activeFilter;
      }
      tabs.forEach((tab) => {
        const isActive = tab.dataset.filter === activeFilter;
        tab.classList.toggle("is-active", isActive);
        tab.setAttribute("aria-pressed", String(isActive));
      });

      if (showAll) {
        showAll.hidden = isFiltered || visibleCount <= limit;
      }
      if (emptyState) {
        emptyState.classList.toggle("is-hidden", visibleCount !== 0);
      }
      if (homeResults) {
        homeResults.hidden = !query;
      }
      if (count) {
        count.textContent = isFiltered
          ? `${visibleCount} ${visibleCount === 1 ? "skill" : "skills"} found`
          : defaultCount;
      }

      const nextParams = new URLSearchParams(window.location.search);
      if (query) {
        nextParams.set("q", query);
      } else {
        nextParams.delete("q");
      }

      if (activeFilter !== "all") {
        nextParams.set("filter", activeFilter);
      } else {
        nextParams.delete("filter");
      }

      const nextQuery = nextParams.toString();
      const nextUrl = `${nextQuery ? `${listPath}?${nextQuery}` : listPath}${window.location.hash}`;
      window.history.replaceState({}, "", nextUrl);
    }

    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        activeFilter = tab.dataset.filter || "all";
        applyFilters();
      });
    });

    select?.addEventListener("change", () => {
      activeFilter = select.value;
      applyFilters();
    });

    showAll?.addEventListener("click", () => {
      isExpanded = true;
      applyFilters();
    });

    document.querySelectorAll("[data-clear-search]").forEach((button) => {
      button.addEventListener("click", () => {
        activeFilter = "all";
        if (input) {
          input.value = "";
          input.focus();
        }
        applyFilters();
      });
    });

    input?.addEventListener("input", applyFilters);

    if (homeResults) {
      input.closest("form").addEventListener("submit", (event) => {
        event.preventDefault();
        applyFilters();
        if (!homeResults.hidden) {
          homeResults.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    }

    applyFilters();
  }

  function initSkillModal() {
    const overlay = document.getElementById("skill-modal-overlay");
    const dialog = overlay?.querySelector(".skill-modal");
    const closeButton = document.getElementById("skill-modal-close");
    const copyButton = document.getElementById("skill-modal-copy");
    const sourceLink = document.getElementById("skill-modal-source");
    const pageLink = document.getElementById("skill-modal-page");

    if (!overlay || !dialog || !closeButton || skillsByName.size === 0) {
      return;
    }

    let currentSkill = null;
    let lastTrigger = null;

    function closeModal() {
      overlay.hidden = true;
      overlay.setAttribute("aria-hidden", "true");
      document.body.style.overflow = "";
      currentSkill = null;
      if (lastTrigger && typeof lastTrigger.focus === "function") {
        lastTrigger.focus();
      }
    }

    function openModal(skillName, trigger) {
      const skill = skillsByName.get(skillName);
      if (!skill) {
        return;
      }

      lastTrigger = trigger || document.activeElement;
      currentSkill = skill;
      document.getElementById("skill-modal-title").textContent = skill.title || skill.name;
      document.getElementById("skill-modal-version").textContent = `v${skill.version}`;
      document.getElementById("skill-modal-collection").textContent = skill.collection;
      document.getElementById("skill-modal-description").textContent = skill.description;
      document.getElementById("skill-modal-compatibility").textContent = skill.compatibility || "Works with current .NET projects.";
      document.getElementById("skill-modal-command").textContent = skill.installCommand;
      setCatalogLink(sourceLink, skill.sourceUrl);
      setCatalogLink(pageLink, skill.detailUrl, true);
      const upstreamCard = document.getElementById("skill-modal-upstream");
      const upstreamLinks = document.getElementById("skill-modal-upstream-links");
      upstreamLinks.replaceChildren();
      for (const { label, url } of skill.upstreamLinks || []) {
        const link = document.createElement("a");
        link.className = "pill-link";
        link.textContent = label;
        const href = catalogUrl(url);
        if (!href) continue;
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        upstreamLinks.append(link);
      }
      upstreamCard.hidden = upstreamLinks.childElementCount === 0;

      overlay.hidden = false;
      overlay.setAttribute("aria-hidden", "false");
      document.body.style.overflow = "hidden";
      closeButton.focus();
    }

    document.querySelectorAll("[data-open-skill]").forEach((button) => {
      button.addEventListener("click", () => openModal(button.dataset.openSkill || "", button));
    });

    overlay.addEventListener("click", (event) => {
      if (event.target === overlay) {
        closeModal();
      }
    });

    dialog.addEventListener("click", (event) => {
      event.stopPropagation();
    });

    closeButton.addEventListener("click", closeModal);

    copyButton.addEventListener("click", () => {
      if (currentSkill) {
        copyText(currentSkill.installCommand, copyButton);
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !overlay.hidden) {
        closeModal();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initCopyButtons();
    initNuGetVersionBadges();
    initCardLinks();
    initListingFilters();
    initSkillModal();
  });
})();
