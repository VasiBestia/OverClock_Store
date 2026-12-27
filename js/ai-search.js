(() => {
  "use strict";

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function initAiSearch() {
    if (document.getElementById("hardware-search")) return true;
    const nav =
      document.querySelector("#navbar-placeholder .nav-bar") ||
      document.querySelector(".nav-bar");
    if (!nav) return false;

    const scopes = {
      "GPUs & CPUs": "cpu_gpu",
      "Motherboards & RAM": "board_ram",
      "Storage & PSUs": "storage_psu",
      "Custom PCs": "build",
      "IT Service": "service",
    };
    const forms = [];
    const section = element("section", "container my-3");
    section.id = "hardware-search";
    section.lang = "ro";
    section.setAttribute("aria-label", "Căutare hardware");

    const headerInput = document.querySelector(
      'input[data-bs-target="#dropdownToggle123"]',
    );
    const group = headerInput?.closest(".d-flex");
    const headerButton = group?.querySelector("button");
    if (headerButton && !group.closest("form")) {
      const form = element("form");
      group.before(form);
      form.append(group);
      const select = group.querySelector("select");
      if (select?.querySelector('option[value="Pest Control-2"]'))
        select.remove();
      else if (select) {
        select.name = "scope";
        select.setAttribute("aria-label", "Domeniul căutării");
      }
      prepareForm(form, headerInput, headerButton, "desktop");
      form.after(modeLabel());
    }

    const small = element("div", forms.length ? "d-lg-none" : "");
    const mobileForm = element("form");
    const fieldGroup = element("div", "input-group");
    const input = element("input", "form-control");
    const button = element("button", "btn btn-primary", "Caută");
    fieldGroup.append(input, button);
    mobileForm.append(fieldGroup);
    prepareForm(mobileForm, input, button, "mobile");
    small.append(mobileForm, modeLabel());

    const status = element("div");
    status.id = "hardware-search-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.setAttribute("aria-atomic", "true");

    const results = element("div");
    results.id = "hardware-search-results";
    results.setAttribute("aria-label", "Rezultatele căutării");

    section.append(small, status, results);
    nav.after(section);

    function modeLabel() {
      const label = element(
        "small",
        "text-muted",
        "Căutare în catalogul hardware",
      );
      label.lang = "ro";
      label.dataset.searchMode = "";
      return label;
    }

    function prepareForm(form, field, submitButton, variant) {
      form.setAttribute("role", "search");
      form.dataset.hardwareSearch = "";
      form.lang = "ro";
      field.id = "hardware-query-" + variant;
      field.name = "query";
      field.type = "search";
      field.minLength = 3;
      field.maxLength = 500;
      field.required = true;
      if (!field.placeholder || field.placeholder === "Search Looking For?") {
        field.placeholder = "Ex. 32 GB RAM DDR5";
      }
      const label = element(
        "label",
        variant === "desktop" ? "visually-hidden" : "form-label fw-bold",
        "Ce componentă cauți?",
      );
      label.htmlFor = field.id;
      form.prepend(label);
      submitButton.type = "submit";
      submitButton.setAttribute("aria-label", "Caută componente");
      forms.push(form);
    }

    const modeLabels = {
      demo: "Mod demonstrativ · interpretare locală",
      openai: "Mod OpenAI",
      deepseek: "Mod DeepSeek",
    };
    const categories = {
      cpu: "Procesor",
      gpu: "Placă video",
      ram: "Memorie RAM",
      psu: "Sursă",
      motherboard: "Placă de bază",
      case: "Carcasă",
      cooler: "Cooler",
      storage: "Stocare internă",
    };
    const uses = {
      gaming: "gaming",
      video_editing: "editare video",
      office: "birou",
      workstation: "stație de lucru",
    };
    const specs = {
      cores: ["Nuclee", ""],
      base_ghz: ["Frecvență de bază", " GHz"],
      boost_ghz: ["Boost", " GHz"],
      tdp_w: ["TDP", " W"],
      architecture: ["Arhitectură", ""],
      graphics: ["Grafică integrată", ""],
      chipset: ["Chipset", ""],
      chipset_vendor: ["Proiectant GPU", ""],
      memory_gb: ["Memorie", " GB"],
      base_mhz: ["Frecvență de bază", " MHz"],
      boost_mhz: ["Boost", " MHz"],
      length_mm: ["Lungime", " mm"],
      ddr_generation: ["Generație DDR", ""],
      modules: ["Module", ""],
      module_gb: ["Per modul", " GB"],
      speed_mhz: ["Viteză declarată", " MHz"],
      cas_latency: ["Latență CAS", ""],
      first_word_ns: ["Latență inițială", " ns"],
      form_factor: ["Format", ""],
      socket: ["Socket", ""],
      max_memory_gb: ["Memorie maximă", " GB"],
      memory_slots: ["Sloturi RAM", ""],
      wattage_w: ["Putere", " W"],
      efficiency: ["Eficiență", ""],
      modular: ["Modularitate", ""],
      case_type: ["Tip", ""],
      volume_l: ["Volum", " L"],
      included_psu_w: ["Sursă inclusă", " W"],
      bays_35: ["Locașuri de 3,5″", ""],
      side_panel: ["Panou lateral", ""],
      fan_rpm: ["Turație", " RPM"],
      noise_db: ["Zgomot", " dB"],
      radiator_mm: ["Radiator", " mm"],
      capacity_gb: ["Capacitate", " GB"],
      interface: ["Interfață", ""],
      drive_type: ["Tip", ""],
      rpm: ["Turație", " RPM"],
    };

    function setMode() {
  // Păstrează eticheta neutră "Căutare în catalogul hardware"
}

    function apiUrl(path) {
      const configured = document
        .querySelector('meta[name="overclock-api-origin"]')
        ?.content.trim();
      const defaultOrigin =
        window.location.port === "5500"
          ? "http://127.0.0.1:8000"
          : window.location.origin;
      const origin = new URL(configured || defaultOrigin);
      if (
        !["http:", "https:"].includes(origin.protocol) ||
        (configured && configured !== origin.origin)
      ) {
        throw new Error("Origine API invalidă");
      }
      return new URL(path, origin.origin);
    }

    async function api(path, options = {}) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 20000);
      try {
        const response = await fetch(apiUrl(path), {
          ...options,
          credentials: "omit",
          signal: controller.signal,
        });
        const data = await response.json();
        if (!response.ok) {
          setMode(data.mode);
          let message =
          data.error?.message || data.detail || "Cererea nu a putut fi procesată.";
          const seconds = Number(response.headers.get("Retry-After"));
          if (
            response.status === 429 &&
            Number.isSafeInteger(seconds) &&
            seconds > 0
          ) {
            const wait =
              seconds < 60 ? seconds + " s" : Math.ceil(seconds / 60) + " min";
            message += " Timp de așteptare: " + wait + ".";
          }
          return { error: message };
        }
        return data;
      } finally {
        clearTimeout(timer);
      }
    }

    function describe(c) {
      const items = [];
      if (c.intent === "build_request") items.push("PC complet");
      if (c.intent === "compatibility_check")
        items.push("Verificare de compatibilitate");
      if (c.category) items.push(categories[c.category]);
      if (c.brand)
        items.push(
          (c.brand_policy === "preferred" ? "Marcă preferată: " : "Marcă: ") +
            c.brand,
        );
      if (c.family) items.push("Familie/model: " + c.family);
      if (c.min_cores != null) items.push("Minimum " + c.min_cores + " nuclee");
      if (c.min_memory_gb != null)
        items.push("Minimum " + c.min_memory_gb + " GB");
      if (c.memory_gb != null) items.push(c.memory_gb + " GB");
      if (c.ddr_generation != null) items.push("DDR" + c.ddr_generation);
      if (c.module_count != null) items.push(c.module_count + " module");
      if (c.min_wattage_w != null)
        items.push("Minimum " + c.min_wattage_w + " W");
      if (c.budget_max != null) {
        items.push(
          (c.budget_exclusive ? "Buget sub " : "Buget maxim: ") +
            c.budget_max +
            " " +
            (c.currency === "other"
              ? "(altă monedă)"
              : c.currency || "(monedă nespecificată)"),
        );
      }
      if (c.usage) items.push(uses[c.usage]);
      if (c.resolution) items.push(c.resolution);
      return items.join(" · ");
    }

    const FILTER_QUERY_PATTERN =
      /\b(sub|under|below|max|maxim|buget|budget|lei|ron|eur|euro|usd|gbp|nuclee|cores?|ddr[345]|build|configuratie|pc\s+complet|compatibil\w*|fara|pentru\s+(?:gaming|office|birou|editare|workstation))\b|\b\d{3,4}\s*w(?:att|atts|ati)?\b|\b\d+\s*x\s*\d+\s*gb\b|\b\d+\s*tb\b/i;

    function formatRon(value) {
      return `${Number(value || 0).toLocaleString("ro-RO", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })} RON`;
    }

    function stockBadge(qty) {
      const count = Number(qty || 0);
      if (count > 5) return element("span", "badge bg-success", `În stoc (${count})`);
      if (count > 0) return element("span", "badge bg-warning text-dark", `Stoc limitat (${count})`);
      return element("span", "badge bg-danger", "Stoc epuizat");
    }

    function productCard(p) {
      const detailUrl = `/html/single.html?id=${encodeURIComponent(p.product_id)}`;
      const card = element("article", "col");
      const body = element("div", "card h-100 border rounded p-3 d-flex flex-column");

      const imgLink = element(
        "a",
        "d-flex align-items-center justify-content-center bg-white rounded mb-3 p-2",
      );
      imgLink.href = detailUrl;
      imgLink.style.height = "150px";

      const img = element("img", "img-fluid");
      img.src = p.image_url || "/img/categories/case.svg";
      img.alt = p.name;
      img.style.maxHeight = "135px";
      img.style.objectFit = "contain";
      img.onerror = () => {
        img.onerror = null;
        img.src = "/img/categories/case.svg";
      };
      imgLink.append(img);

      const category = element("small", "text-muted mb-1", p.category_name || "");
      const titleLink = element("a", "h6 text-decoration-none fw-semibold mb-1", p.name);
      titleLink.href = detailUrl;

      const subtitleParts = [];
      if (p.subtitle) subtitleParts.push(p.subtitle);
      else if (p.specs?.chipset) subtitleParts.push(p.specs.chipset);
      if (p.specs?.memory_gb != null) subtitleParts.push(`${p.specs.memory_gb} GB`);
      if (p.specs?.core_count != null) subtitleParts.push(`${p.specs.core_count} nuclee`);
      if (p.specs?.socket_code) subtitleParts.push(p.specs.socket_code);
      if (p.specs?.wattage_w != null) subtitleParts.push(`${p.specs.wattage_w} W`);

      const sub = subtitleParts.length
        ? element("div", "small text-muted mb-2", subtitleParts.join(" · "))
        : element("div", "mb-2");

      const footer = element("div", "mt-auto pt-2 border-top");
      const priceRow = element(
        "div",
        "d-flex justify-content-between align-items-center gap-2 mb-2",
      );
      priceRow.append(
        element("span", "fw-bold text-primary fs-6", formatRon(p.price_ron)),
        stockBadge(p.stock_qty),
      );

      const actions = element("div", "d-flex gap-2");
      const addBtn = element("button", "btn btn-primary btn-sm rounded-pill flex-grow-1", "Adaugă în coș");
      addBtn.type = "button";
      const inStock = Number(p.stock_qty || 0) > 0;
      addBtn.disabled = !inStock;
      addBtn.addEventListener("click", () => {
        window.dispatchEvent(
          new CustomEvent("overclock:add-to-cart", {
            detail: { product: p, quantity: 1 },
          }),
        );
        addBtn.textContent = "Adăugat";
        setTimeout(() => {
          addBtn.textContent = "Adaugă în coș";
        }, 1200);
      });

      const viewLink = element("a", "btn btn-outline-secondary btn-sm rounded-pill", "Detalii");
      viewLink.href = detailUrl;
      actions.append(addBtn, viewLink);
      footer.append(priceRow, actions);

      body.append(imgLink, category, titleLink, sub, footer);
      card.append(body);
      return card;
    }

    function render(data, headingText) {
      const content = document.createDocumentFragment();
      if (data.configuration) {
        const list = element("ul", "small");
        for (const check of data.configuration.required_checks) {
          list.append(element("li", "", check));
        }
        content.append(
          element("p", "fw-bold mb-1", "Puncte de verificat pentru configurație"),
          list,
        );
      }
      if (Array.isArray(data.products) && data.products.length) {
        const grid = element(
          "div",
          "row row-cols-1 row-cols-md-2 row-cols-xl-3 g-3 mt-1",
        );
        for (const product of data.products) grid.append(productCard(product));
        content.append(grid);
      }
      results.replaceChildren(content);
      const summary =
        headingText ||
        (data.products?.length
          ? `${data.products.length} produse găsite`
          : "Nu am găsit produsul căutat pe stoc.");
      status.replaceChildren(element("h2", "h5 my-3", summary));
    }

    async function submit(event) {
      event.preventDefault();
      if (results.getAttribute("aria-busy") === "true") return;
      const query = event.currentTarget.elements.query.value.trim();
      const selection = event.currentTarget.elements.scope?.value;
      const scope =
        selection && Object.hasOwn(scopes, selection)
          ? scopes[selection]
          : undefined;
      results.replaceChildren();
      results.setAttribute("aria-busy", "true");
      const spinner = element("span", "spinner-border spinner-border-sm me-2");
      spinner.setAttribute("aria-hidden", "true");
      status.replaceChildren(
        spinner,
        document.createTextNode("Se caută în catalog…"),
      );
      forms.forEach((f) => {
        f.querySelector("button").disabled = true;
      });
      status.scrollIntoView({ block: "nearest" });
      try {
        const useFilteredSearch = FILTER_QUERY_PATTERN.test(query);
        if (!useFilteredSearch) {
          const lookup = await api(
            `/api/catalog/lookup?q=${encodeURIComponent(query)}&limit=12`,
          );
          if (lookup.error) {
            status.replaceChildren(
              element("p", "alert alert-warning mt-2", lookup.error),
            );
            return;
          }
          if (lookup.match_type === "exact" && lookup.redirect_product_id) {
            window.location.href = `/html/single.html?id=${encodeURIComponent(lookup.redirect_product_id)}`;
            return;
          }
          let heading = "Nu am găsit produsul căutat pe stoc.";
          if (lookup.match_type === "exact" && lookup.products?.length) {
            heading = `„${query}” este momentan fără stoc. Detalii produs:`;
          } else if (lookup.match_type === "partial") {
            heading = `Nu am găsit exact „${query}”. Variante apropiate:`;
          } else if (lookup.match_type === "category") {
            heading = `Nu am găsit modelul cerut. Alte produse din această categorie:`;
          }
          render(lookup, heading);
          return;
        }

        const data = await api("/api/ai/search", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query, scope }),
        });
        if (data.error) {
          status.replaceChildren(
            element("p", "alert alert-warning mt-2", data.error),
          );
        } else {
          render(data);
        }
      } catch {
        status.replaceChildren(
          element(
            "p",
            "alert alert-warning mt-2",
            "Catalogul nu răspunde momentan. Încearcă din nou în câteva secunde.",
          ),
        );
      } finally {
        results.setAttribute("aria-busy", "false");
        forms.forEach((f) => {
          f.querySelector("button").disabled = false;
        });
      }
    }

    forms.forEach((form) => form.addEventListener("submit", submit));
    api("/api/ai/health")
      .then((data) => setMode(data.mode))
      .catch(() => {});

    return true;
  }

  if (!initAiSearch()) {
    const target =
      document.getElementById("navbar-placeholder") || document.body;
    const observer = new MutationObserver(() => {
      if (initAiSearch()) observer.disconnect();
    });
    observer.observe(target, { childList: true, subtree: true });
  }
})();
