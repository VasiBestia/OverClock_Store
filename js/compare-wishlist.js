(() => {
  "use strict";

  const COMPARE_KEY = "overclock_compare_v1";
  const WISHLIST_KEY = "overclock_wishlist_v1";
  const MAX_COMPARE = 3;

  let isUpdating = false;
  let debounceTimer = null;
  let observer = null;

  function readList(key) {
    try {
      const parsed = JSON.parse(localStorage.getItem(key) || "[]");
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  function writeList(key, items) {
    localStorage.setItem(key, JSON.stringify(items));
    runSafeDomSync();
  }

  function syncBadges() {
    const compareText = String(readList(COMPARE_KEY).length);
    const wishText = String(readList(WISHLIST_KEY).length);

    ["oc-compare-badge", "oc-mobile-compare-badge"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      if (el.textContent !== compareText) el.textContent = compareText;
      const shouldHide = compareText === "0";
      if (el.classList.contains("d-none") !== shouldHide) {
        el.classList.toggle("d-none", shouldHide);
      }
    });

    ["oc-wishlist-badge", "oc-mobile-wishlist-badge"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      if (el.textContent !== wishText) el.textContent = wishText;
      const shouldHide = wishText === "0";
      if (el.classList.contains("d-none") !== shouldHide) {
        el.classList.toggle("d-none", shouldHide);
      }
    });
  }

  function extractProductFromCard(card) {
    const link = card.querySelector('a[href*="/html/single.html"]');
    let id = "";
    if (link) {
      try {
        const url = new URL(link.getAttribute("href"), window.location.origin);
        id = url.searchParams.get("id") || "";
      } catch {
        id = "";
      }
    }

    const titleEl = card.querySelector(
      ".product-item-inner-item a.h4, .product-item-inner-item a.d-block.h4, h5, h6",
    );
    const name = (titleEl ? titleEl.textContent : "Hardware Component")
      .replace(/\s+/g, " ")
      .trim();

    if (!id) {
      id = name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .slice(0, 40);
    }

    const catEl = card.querySelector(
      ".product-item-inner-item a.d-block.mb-2, .text-primary.fs-6",
    );
    const category = catEl ? catEl.textContent.trim() : "Hardware";

    const priceEl = card.querySelector(
      ".text-primary.fs-5, .text-secondary.fw-bold",
    );
    const priceText = priceEl ? priceEl.textContent.trim() : "0.00 RON";

    const imgEl = card.querySelector("img");
    const image = imgEl
      ? imgEl.getAttribute("src") || "/img/product-1.png"
      : "/img/product-1.png";

    return {
      id: String(id),
      name,
      category,
      priceText,
      image,
      url: link ? link.getAttribute("href") : "/html/shop.html",
    };
  }

  function toggleItem(storageKey, product, maxItems = 50) {
    const list = readList(storageKey);
    const existsIdx = list.findIndex(
      (item) => String(item.id) === String(product.id),
    );

    if (existsIdx >= 0) {
      list.splice(existsIdx, 1);
      writeList(storageKey, list);
      return false;
    }

    if (list.length >= maxItems) {
      list.shift();
    }
    list.push(product);
    writeList(storageKey, list);
    return true;
  }

  function injectCardTools() {
    const cards = document.querySelectorAll(
      ".product-item-inner, .product-item",
    );
    cards.forEach((card) => {
      if (card.dataset.ocToolsAttached === "1") return;
      const imgHolder =
        card.querySelector(".product-item-inner-item, .position-relative") ||
        card;
      if (!imgHolder.querySelector("img")) return;

      card.dataset.ocToolsAttached = "1";
      if (getComputedStyle(imgHolder).position === "static") {
        imgHolder.style.position = "relative";
      }

      const product = extractProductFromCard(card);
      const wrap = document.createElement("div");
      wrap.className = "oc-card-quick-tools";
      wrap.innerHTML = `
        <button type="button" class="oc-quick-tool-btn" data-oc-action="compare" data-pid="${product.id}" title="Compare">
          <i class="fas fa-random"></i>
        </button>
        <button type="button" class="oc-quick-tool-btn" data-oc-action="wishlist" data-pid="${product.id}" title="Wishlist">
          <i class="fas fa-heart"></i>
        </button>
      `;

      wrap.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-oc-action]");
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();

        const currentProduct = extractProductFromCard(card);
        if (btn.dataset.ocAction === "compare") {
          toggleItem(COMPARE_KEY, currentProduct, MAX_COMPARE);
        } else {
          toggleItem(WISHLIST_KEY, currentProduct, 40);
        }
      });

      imgHolder.appendChild(wrap);
    });
  }

  function refreshCardButtonStates() {
    const compareIds = new Set(readList(COMPARE_KEY).map((i) => String(i.id)));
    const wishIds = new Set(readList(WISHLIST_KEY).map((i) => String(i.id)));

    document.querySelectorAll(".oc-quick-tool-btn").forEach((btn) => {
      const pid = String(btn.dataset.pid || "");
      const isActive =
        btn.dataset.ocAction === "compare"
          ? compareIds.has(pid)
          : wishIds.has(pid);
      if (btn.classList.contains("is-active") !== isActive) {
        btn.classList.toggle("is-active", isActive);
      }
    });
  }

  function runSafeDomSync() {
    if (isUpdating) return;
    isUpdating = true;
    if (observer) observer.disconnect();

    try {
      syncBadges();
      injectCardTools();
      refreshCardButtonStates();
    } finally {
      isUpdating = false;
      if (observer && document.body) {
        observer.observe(document.body, { childList: true, subtree: true });
      }
    }
  }

  function ensureModal() {
    let modalEl = document.getElementById("oc-tools-modal");
    if (modalEl) return modalEl;

    modalEl = document.createElement("div");
    modalEl.id = "oc-tools-modal";
    modalEl.className = "modal fade oc-drawer-modal";
    modalEl.tabIndex = -1;
    modalEl.setAttribute("aria-hidden", "true");
    modalEl.innerHTML = `
      <div class="modal-dialog modal-lg modal-dialog-centered modal-dialog-scrollable">
        <div class="modal-content">
          <div class="modal-header">
            <h5 class="modal-title d-flex align-items-center gap-2" id="oc-tools-modal-title"></h5>
            <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Close"></button>
          </div>
          <div class="modal-body" id="oc-tools-modal-body"></div>
          <div class="modal-footer justify-content-between">
            <button type="button" class="btn btn-sm btn-outline-danger rounded-pill px-3" id="oc-tools-clear-btn">
              Clear All
            </button>
            <button type="button" class="btn btn-sm btn-primary rounded-pill px-4" data-bs-dismiss="modal">
              Close
            </button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(modalEl);
    return modalEl;
  }

  function openToolsModal(mode) {
    const modalEl = ensureModal();
    const titleEl = modalEl.querySelector("#oc-tools-modal-title");
    const bodyEl = modalEl.querySelector("#oc-tools-modal-body");
    const clearBtn = modalEl.querySelector("#oc-tools-clear-btn");

    const isCompare = mode === "compare";
    const storageKey = isCompare ? COMPARE_KEY : WISHLIST_KEY;
    const items = readList(storageKey);

    titleEl.innerHTML = isCompare
      ? `<i class="fas fa-random text-secondary"></i> Compare Parts (${items.length}/${MAX_COMPARE})`
      : `<i class="fas fa-heart text-secondary"></i> My Wishlist (${items.length})`;

    clearBtn.onclick = () => {
      writeList(storageKey, []);
      openToolsModal(mode);
    };

    if (!items.length) {
      bodyEl.innerHTML = `
        <div class="text-center py-4">
          <p class="text-muted mb-3">
            ${
              isCompare
                ? "No components selected for comparison yet. Click the arrows icon on any product card."
                : "Your wishlist is empty. Click the heart icon on any product card to save it."
            }
          </p>
          <a href="/html/shop.html" class="btn btn-primary rounded-pill px-4">Browse Catalog</a>
        </div>
      `;
    } else if (isCompare) {
      bodyEl.innerHTML = `
        <div class="oc-compare-grid">
          ${items
            .map(
              (item) => `
            <div class="oc-compare-col">
              <div>
                <img src="${item.image}" alt="${item.name}">
                <span class="badge bg-secondary text-dark mb-2">${item.category}</span>
                <h6 class="text-white mb-2">${item.name}</h6>
                <p class="text-secondary fw-bold fs-5 mb-3">${item.priceText}</p>
              </div>
              <div class="d-flex gap-2">
                <a href="${item.url}" class="btn btn-sm btn-primary rounded-pill flex-grow-1">Details</a>
                <button type="button" class="btn btn-sm btn-outline-danger rounded-pill" data-remove-id="${item.id}">
                  <i class="fas fa-trash"></i>
                </button>
              </div>
            </div>
          `,
            )
            .join("")}
        </div>
      `;
    } else {
      bodyEl.innerHTML = `
        <div class="d-flex flex-column gap-2">
          ${items
            .map(
              (item) => `
            <div class="oc-wish-item">
              <div class="d-flex align-items-center gap-3">
                <img src="${item.image}" alt="${item.name}">
                <div>
                  <small class="text-secondary d-block">${item.category}</small>
                  <strong class="text-white d-block">${item.name}</strong>
                  <span class="text-info fw-semibold">${item.priceText}</span>
                </div>
              </div>
              <div class="oc-wish-actions d-flex align-items-center gap-2">
                <a href="${item.url}" class="btn btn-sm btn-primary rounded-pill px-3">View</a>
                <button type="button" class="btn btn-sm btn-outline-danger rounded-pill" data-remove-id="${item.id}">
                  <i class="fas fa-times"></i>
                </button>
              </div>
            </div>
          `,
            )
            .join("")}
        </div>
      `;
    }

    bodyEl.querySelectorAll("[data-remove-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = readList(storageKey).filter(
          (x) => String(x.id) !== String(btn.dataset.removeId),
        );
        writeList(storageKey, next);
        openToolsModal(mode);
      });
    });

    if (window.bootstrap && window.bootstrap.Modal) {
      window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
  }

  document.addEventListener("click", (e) => {
    if (e.target.closest("#oc-nav-compare-btn, #oc-mobile-compare-btn")) {
      e.preventDefault();
      openToolsModal("compare");
      return;
    }

    if (e.target.closest("#oc-nav-wishlist-btn, #oc-mobile-wishlist-btn")) {
      e.preventDefault();
      openToolsModal("wishlist");
    }
  });

  document.addEventListener("DOMContentLoaded", () => {
    observer = new MutationObserver(() => {
      if (isUpdating) return;
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(runSafeDomSync, 150);
    });

    runSafeDomSync();
  });
})();
