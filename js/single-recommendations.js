(function () {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const productId = Number.parseInt(params.get("id") || "", 10);
  if (!Number.isInteger(productId) || productId <= 0) return;

  const root = document.getElementById("sp-recommendations-root");
  const compGrid = document.getElementById("complementary-parts-grid");
  const tabsEl = document.getElementById("build-presets-tabs");
  const contentEl = document.getElementById("build-presets-content");
  if (!root || !compGrid || !tabsEl || !contentEl) return;

  const apiOrigin = window.location.port === "5500"
    ? "http://127.0.0.1:8000"
    : window.location.origin;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatRon(value) {
    return `${Number(value).toLocaleString("ro-RO", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} RON`;
  }

  function stockBadge(qty) {
    if (qty > 5) return el("span", "badge bg-success", `În stoc (${qty})`);
    if (qty > 0) return el("span", "badge bg-warning text-dark", `Stoc limitat (${qty})`);
    return el("span", "badge bg-danger", "Stoc epuizat");
  }

  function renderAnchorSpecs(specs) {
    const entries = Object.entries(specs || {});
    if (!entries.length) return;
    const stockNode = document.getElementById("sp-stock");
    if (!stockNode || !stockNode.parentElement || !stockNode.parentElement.parentElement) return;
    const existing = document.getElementById("sp-spec-badges");
    if (existing) existing.remove();

    const wrap = el("div", "d-flex flex-wrap gap-2 mb-3");
    wrap.id = "sp-spec-badges";
    for (const [label, value] of entries) {
      wrap.append(el("span", "badge bg-light text-dark border", `${label}: ${value}`));
    }
    stockNode.parentElement.parentElement.insertAdjacentElement("afterend", wrap);
  }

  function buildPartCard(part) {
    const col = el("div", "col");
    const card = el("div", "card h-100 border rounded shadow-sm p-3");
    const imgWrap = el("div", "d-flex align-items-center justify-content-center bg-white rounded mb-3");
    imgWrap.style.height = "120px";

    const img = el("img", "img-fluid");
    img.src = part.image_url;
    img.alt = part.name;
    img.style.maxHeight = "110px";
    img.style.objectFit = "contain";
    imgWrap.append(img);

    const role = el("small", "text-uppercase text-muted fw-semibold", part.role);
    const title = el("a", "fw-semibold text-decoration-none d-block mt-1 mb-1", part.name);
    title.href = `/html/single.html?id=${encodeURIComponent(part.product_id)}`;

    const meta = part.meta ? el("div", "small text-muted mb-2", part.meta) : el("div", "mb-2");
    const footer = el("div", "mt-auto d-flex justify-content-between align-items-center pt-2 border-top");
    footer.append(el("span", "fw-bold text-primary", formatRon(part.price_ron)), stockBadge(part.stock_qty));

    card.append(imgWrap, role, title, meta, footer);
    col.append(card);
    return col;
  }

  function renderBuildPresets(builds) {
    tabsEl.replaceChildren();
    contentEl.replaceChildren();

    builds.forEach((build, idx) => {
      const isActive = build.tier === "gaming" || (idx === 0 && !builds.some((b) => b.tier === "gaming"));
      const tabId = `build-tab-${build.tier}`;
      const paneId = `build-pane-${build.tier}`;

      const li = el("li", "nav-item");
      li.setAttribute("role", "presentation");

      const btn = el("button", `nav-link rounded-pill px-4${isActive ? " active" : ""}`, build.label);
      btn.id = tabId;
      btn.type = "button";
      btn.setAttribute("data-bs-toggle", "pill");
      btn.setAttribute("data-bs-target", `#${paneId}`);
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-controls", paneId);
      btn.setAttribute("aria-selected", isActive ? "true" : "false");
      li.append(btn);
      tabsEl.append(li);

      const pane = el("div", `tab-pane fade${isActive ? " show active" : ""}`);
      pane.id = paneId;
      pane.setAttribute("role", "tabpanel");
      pane.setAttribute("aria-labelledby", tabId);

      const panel = el("div", "border rounded p-3 p-md-4 bg-white shadow-sm");
      const header = el("div", "d-flex flex-wrap justify-content-between align-items-start gap-3 mb-3");
      const info = el("div");
      info.append(
        el("h5", "fw-bold mb-1", `Configurație ${build.label} (${build.socket})`),
        el("p", "text-muted small mb-0", build.description)
      );

      const priceBox = el("div", "text-md-end");
      priceBox.append(
        el("div", "small text-muted", "Preț total estimat"),
        el("div", "h4 fw-bold text-primary mb-2", formatRon(build.total_price_ron))
      );

      const addBtn = el("button", "btn btn-primary btn-sm rounded-pill px-3", "Adaugă configurația în coș");
      addBtn.type = "button";
      addBtn.addEventListener("click", () => {
        const evt = new CustomEvent("overclock:add-build-to-cart", {
          detail: { tier: build.tier, components: build.components },
        });
        window.dispatchEvent(evt);
        addBtn.textContent = "Configurație selectată";
        setTimeout(() => { addBtn.textContent = "Adaugă configurația în coș"; }, 1800);
      });
      priceBox.append(addBtn);
      header.append(info, priceBox);

      const tableWrap = el("div", "table-responsive");
      const table = el("table", "table table-hover align-middle mb-0");
      const tbody = el("tbody");

      for (const comp of build.components) {
        const tr = el("tr", comp.is_anchor ? "table-primary" : "");
        const roleTd = el("td", "text-nowrap fw-semibold small", comp.role);
        const nameTd = el("td");
        const link = el("a", "text-decoration-none fw-semibold", comp.name);
        link.href = `/html/single.html?id=${encodeURIComponent(comp.product_id)}`;
        nameTd.append(link);
        if (comp.is_anchor) {
          nameTd.append(el("span", "badge bg-primary ms-2", "Produs selectat"));
        }
        if (comp.meta) {
          nameTd.append(el("div", "small text-muted", comp.meta));
        }
        const stockTd = el("td", "text-nowrap");
        stockTd.append(stockBadge(comp.stock_qty));
        const priceTd = el("td", "text-end text-nowrap fw-bold", formatRon(comp.price_ron));

        tr.append(roleTd, nameTd, stockTd, priceTd);
        tbody.append(tr);
      }

      table.append(tbody);
      tableWrap.append(table);
      panel.append(header, tableWrap);
      pane.append(panel);
      contentEl.append(pane);
    });
  }

  fetch(`${apiOrigin}/api/products/${encodeURIComponent(productId)}/recommendations`)
    .then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    })
    .then((data) => {
      renderAnchorSpecs(data.product?.specs);

      compGrid.replaceChildren();
      for (const part of data.complementary || []) {
        compGrid.append(buildPartCard(part));
      }

      renderBuildPresets(data.builds || []);
      root.classList.remove("d-none");
    })
    .catch((err) => {
      console.warn("Recomandările produsului nu au putut fi încărcate:", err);
    });
})();