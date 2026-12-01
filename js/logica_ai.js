const API_BASE =
        window.location.port === "8000" ? "" : "http://127.0.0.1:8000";

      const state = {
        sort: "price_desc",
        offset: 0,
        category: "",
        search: "",
        productsById: new Map(),
      };

      function escapeHtml(value) {
        return String(value ?? "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      }

      function formatRon(amount) {
        return `${Number(amount || 0).toLocaleString("ro-RO", {
          minimumFractionDigits: 0,
          maximumFractionDigits: 2,
        })} RON`;
      }

      function getCart() {
        try {
          return JSON.parse(localStorage.getItem("overclock_cart") || "[]");
        } catch {
          return [];
        }
      }

      function saveCart(cart) {
        localStorage.setItem("overclock_cart", JSON.stringify(cart));
        updateNavbarCartTotal();
      }

      function updateNavbarCartTotal() {
        const cart = getCart();
        const total = cart.reduce(
          (sum, item) => sum + Number(item.price_ron || 0) * (item.qty || 1),
          0
        );
        const navCartLink = document.querySelector(
          '#navbar-placeholder a[href="cart.html"] span.text-dark'
        );
        if (navCartLink) {
          const nextText = formatRon(total);
          if (navCartLink.textContent !== nextText) {
            navCartLink.textContent = nextText;
          }
        }
      }

      function showToast(message) {
        let toast = document.getElementById("oc-toast");
        if (!toast) {
          toast = document.createElement("div");
          toast.id = "oc-toast";
          toast.className =
            "position-fixed bottom-0 start-50 translate-middle-x mb-4 px-4 py-2 rounded-pill bg-primary text-white border border-secondary shadow";
          toast.style.zIndex = "1080";
          document.body.appendChild(toast);
        }
        toast.textContent = message;
        toast.classList.remove("d-none");
        clearTimeout(toast._timer);
        toast._timer = setTimeout(() => toast.classList.add("d-none"), 2600);
      }

      function addToCart(productId) {
        const product = state.productsById.get(productId);
        if (!product) return;

        const cart = getCart();
        const existing = cart.find(
          (item) => item.product_id === product.product_id
        );
        if (existing) {
          existing.qty += 1;
        } else {
          cart.push({
            product_id: product.product_id,
            name: product.name,
            price_ron: product.price_ron,
            image_url: product.image_url,
            qty: 1,
          });
        }
        saveCart(cart);
        showToast(`Added to cart: ${product.name}`);
      }

      async function apiGet(path) {
        const res = await fetch(`${API_BASE}${path}`);
        if (!res.ok) {
          let detail = `HTTP ${res.status}`;
          try {
            const err = await res.json();
            if (err?.detail) detail = err.detail;
          } catch {}
          throw new Error(detail);
        }
        return res.json();
      }

      function renderApiOffline(container, title) {
        container.innerHTML = `
          <div class="col-12">
            <div class="bg-light border rounded p-4 text-center">
              <i class="fas fa-plug fa-2x text-secondary mb-3"></i>
              <h5 class="mb-2">${escapeHtml(title)}</h5>
              <p class="text-muted mb-3">
                Start the FastAPI backend with
                <code>uvicorn Logica_AI:app --reload</code>
                to load live parts from SQL Server.
              </p>
              <button type="button" class="btn btn-primary rounded-pill px-4" onclick="initHomepage()">
                Retry Connection
              </button>
            </div>
          </div>
        `;
      }

      function renderProductCard(p, badgeLabel = "") {
        state.productsById.set(p.product_id, p);
        const safeName = escapeHtml(p.name);
        const safeCat = escapeHtml(p.category_name);
        const safeImg = escapeHtml(p.image_url);
        const badgeHtml = badgeLabel
          ? `<div class="product-new">${escapeHtml(badgeLabel)}</div>`
          : "";

        return `
          <div class="col-md-6 col-lg-4 col-xl-3">
            <div class="product-item rounded">
              <div class="product-item-inner border rounded">
                <div class="product-item-inner-item">
                  <img src="${safeImg}" class="img-fluid w-100 rounded-top" alt="${safeName}" onerror="this.onerror=null;this.src='img/categories/case.svg';">
                  ${badgeHtml}
                  <div class="product-details">
                    <a href="single.html?id=${p.product_id}" aria-label="View ${safeName}">
                      <i class="fa fa-eye fa-1x"></i>
                    </a>
                  </div>
                </div>
                <div class="text-center rounded-bottom p-4">
                  <a href="shop.html?category=${encodeURIComponent(p.category_slug)}" class="d-block text-secondary mb-2">${safeCat}</a>
                  <a href="single.html?id=${p.product_id}" class="d-block h5 text-truncate" title="${safeName}">${safeName}</a>
                  <del class="me-2 fs-6 text-muted">${formatRon(p.old_price_ron)}</del>
                  <span class="text-primary fs-5 fw-bold">${formatRon(p.price_ron)}</span>
                </div>
              </div>
              <div class="product-item-add border border-top-0 rounded-bottom text-center p-4 pt-0">
                <button type="button" onclick="addToCart(${p.product_id})" class="btn btn-primary border-secondary rounded-pill py-2 px-4 mb-2">
                  <i class="fas fa-shopping-cart me-2"></i>Add To Cart
                </button>
              </div>
            </div>
          </div>
        `;
      }

      function renderMiniCard(p, colClass = "col-md-6 col-lg-6 col-xl-4") {
        state.productsById.set(p.product_id, p);
        const safeName = escapeHtml(p.name);
        const safeCat = escapeHtml(p.category_name);
        const safeImg = escapeHtml(p.image_url);

        return `
          <div class="${colClass}">
            <div class="products-mini-item border">
              <div class="row g-0">
                <div class="col-5">
                  <div class="products-mini-img border-end h-100">
                    <img src="${safeImg}" class="img-fluid w-100 h-100" style="object-fit: contain;" alt="${safeName}">
                    <div class="products-mini-icon rounded-circle bg-primary">
                      <a href="single.html?id=${p.product_id}" aria-label="View ${safeName}">
                        <i class="fa fa-eye fa-1x text-white"></i>
                      </a>
                    </div>
                  </div>
                </div>
                <div class="col-7">
                  <div class="products-mini-content p-3">
                    <a href="shop.html?category=${encodeURIComponent(p.category_slug)}" class="d-block text-secondary mb-2">${safeCat}</a>
                    <a href="single.html?id=${p.product_id}" class="d-block h5 text-truncate" title="${safeName}">${safeName}</a>
                    <del class="me-2 fs-6 text-muted">${formatRon(p.old_price_ron)}</del>
                    <span class="text-primary fs-5 fw-bold">${formatRon(p.price_ron)}</span>
                  </div>
                </div>
              </div>
              <div class="products-mini-add border p-3">
                <button type="button" onclick="addToCart(${p.product_id})" class="btn btn-primary border-secondary rounded-pill py-2 px-4">
                  <i class="fas fa-shopping-cart me-2"></i>Add To Cart
                </button>
                <span class="text-muted small">Stock: ${p.stock_qty}</span>
              </div>
            </div>
          </div>
        `;
      }

      async function loadCategories() {
        const select = document.getElementById("catalog-category-filter");
        if (!select) return;
        try {
          const categories = await apiGet("/api/categories");
          const current = select.value;
          select.innerHTML =
            `<option value="">All Categories</option>` +
            categories
              .map(
                (c) =>
                  `<option value="${escapeHtml(c.slug)}">${escapeHtml(c.display_name)} (${c.product_count})</option>`
              )
              .join("");
          if (current) select.value = current;
        } catch (err) {
          console.warn("Nu s-au putut încărca categoriile:", err);
        }
      }

      async function loadCatalog() {
        const grid = document.getElementById("products-grid");
        const statusEl = document.getElementById("catalog-status");
        const resetBtn = document.getElementById("catalog-reset-btn");
        if (!grid) return;

        const params = new URLSearchParams({
          sort: state.sort,
          offset: String(state.offset),
          limit: "8",
        });
        if (state.category) params.set("category", state.category);
        if (state.search) params.set("search", state.search);

        if (resetBtn) {
          resetBtn.classList.toggle("d-none", !state.category && !state.search);
        }

        if (statusEl) {
          if (state.search) {
            statusEl.className = "mb-3 text-secondary small";
            statusEl.textContent = `Showing API results for "${state.search}"`;
          } else {
            statusEl.className = "mb-3 d-none";
            statusEl.textContent = "";
          }
        }

        try {
          const products = await apiGet(`/api/products?${params.toString()}`);
          if (!products.length) {
            grid.innerHTML = `
              <div class="col-12 text-center py-5">
                <p class="text-muted mb-3">No products matched this filter.</p>
                <button type="button" class="btn btn-secondary rounded-pill px-4" onclick="resetCatalogFilters()">
                  Show All Hardware
                </button>
              </div>
            `;
            return;
          }
          const badge = state.sort === "newest" ? "New" : "";
          grid.innerHTML = products
            .map((p) => renderProductCard(p, badge))
            .join("");
        } catch (err) {
          console.error("Catalog load error:", err);
          renderApiOffline(grid, "Hardware catalog API offline");
        }
      }

      async function loadProductListCarousel() {
        const carousel = document.getElementById("product-list-carousel");
        if (!carousel) return;

        const featuredSlugs = ["video_card", "cpu", "motherboard", "memory"];
        try {
          const groups = await Promise.all(
            featuredSlugs.map((slug) =>
              apiGet(`/api/products?category=${encodeURIComponent(slug)}&limit=4`)
            )
          );

          const slidesHtml = groups
            .filter((items) => items.length > 0)
            .map((items) => {
              const innerCards = items
                .map((p) => {
                  state.productsById.set(p.product_id, p);
                  const safeName = escapeHtml(p.name);
                  const safeCat = escapeHtml(p.category_name);
                  const safeImg = escapeHtml(p.image_url);
                  return `
                    <div class="productImg-item products-mini-item border">
                      <div class="row g-0">
                        <div class="col-5">
                          <div class="products-mini-img border-end h-100">
                            <img src="${safeImg}" class="img-fluid w-100 h-100" style="object-fit: contain;" alt="${safeName}">
                            <div class="products-mini-icon rounded-circle bg-primary">
                              <a href="single.html?id=${p.product_id}">
                                <i class="fa fa-eye fa-1x text-white"></i>
                              </a>
                            </div>
                          </div>
                        </div>
                        <div class="col-7">
                          <div class="products-mini-content p-3">
                            <a href="shop.html?category=${encodeURIComponent(p.category_slug)}" class="d-block text-secondary mb-2">${safeCat}</a>
                            <a href="single.html?id=${p.product_id}" class="d-block h5 text-truncate" title="${safeName}">${safeName}</a>
                            <del class="me-2 fs-6 text-muted">${formatRon(p.old_price_ron)}</del>
                            <span class="text-primary fs-5 fw-bold">${formatRon(p.price_ron)}</span>
                          </div>
                        </div>
                      </div>
                      <div class="products-mini-add border p-3">
                        <button type="button" onclick="addToCart(${p.product_id})" class="btn btn-primary border-secondary rounded-pill py-2 px-4">
                          <i class="fas fa-shopping-cart me-2"></i>Add To Cart
                        </button>
                        <span class="text-muted small">In Stock</span>
                      </div>
                    </div>
                  `;
                })
                .join("");

              return `<div class="productImg-carousel owl-carousel productList-item">${innerCards}</div>`;
            })
            .join("");

          const $list = $(carousel);
          if ($list.hasClass("owl-loaded")) {
            $list.trigger("destroy.owl.carousel");
            $list.removeClass("owl-loaded owl-hidden");
          }
          carousel.innerHTML = slidesHtml;

          $list.owlCarousel({
            autoplay: true,
            smartSpeed: 2000,
            dots: false,
            loop: true,
            margin: 25,
            nav: true,
            navText: [
              '<i class="fas fa-chevron-left"></i>',
              '<i class="fas fa-chevron-right"></i>',
            ],
            responsiveClass: true,
            responsive: {
              0: { items: 1 },
              576: { items: 1 },
              768: { items: 2 },
              992: { items: 2 },
              1200: { items: 3 },
            },
          });

          $list.find(".productImg-carousel").owlCarousel({
            autoplay: true,
            smartSpeed: 1500,
            dots: false,
            loop: true,
            items: 1,
            margin: 25,
            nav: true,
            navText: [
              '<i class="bi bi-arrow-left"></i>',
              '<i class="bi bi-arrow-right"></i>',
            ],
          });
        } catch (err) {
          console.error("Carousel load error:", err);
        }
      }

      async function loadBestsellers() {
        const grid = document.getElementById("bestsellers-grid");
        if (!grid) return;

        try {
          const products = await apiGet(
            "/api/products?sort=popular&offset=2&limit=6"
          );
          grid.innerHTML = products.map((p) => renderMiniCard(p)).join("");
        } catch (err) {
          console.error("Bestsellers load error:", err);
          renderApiOffline(grid, "Bestsellers API offline");
        }
      }

      async function runAiConfigurator(e) {
        if (e) e.preventDefault();
        const resultEl = document.getElementById("ai-config-result");
        const submitBtn = document.getElementById("cfg-submit-btn");
        if (!resultEl) return;

        const budget = Number(
          document.getElementById("cfg-budget").value || 7500
        );
        const useCase = document.getElementById("cfg-use-case").value;
        const socket = document.getElementById("cfg-socket").value;

        submitBtn.disabled = true;
        resultEl.innerHTML = `
          <div class="text-center py-4">
            <div class="spinner-border text-secondary" role="status"></div>
            <p class="text-muted mt-2 mb-0">Matching compatible parts on ${escapeHtml(socket)}...</p>
          </div>
        `;

        try {
          const res = await fetch(`${API_BASE}/api/configure-pc`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              budget_ron: budget,
              use_case: useCase,
              preferred_socket: socket,
            }),
          });
          const data = await res.json();
          if (!res.ok) {
            throw new Error(data?.detail || `HTTP ${res.status}`);
          }

          window._lastAiBuild = data.components || [];
          const rowsHtml = data.components
            .map((c) => {
              state.productsById.set(c.product_id, {
                product_id: c.product_id,
                name: c.name,
                price_ron: c.price_ron,
                image_url: c.image_url,
              });
              return `
                <tr>
                  <td class="fw-semibold text-secondary">${escapeHtml(c.role)}</td>
                  <td>
                    <a href="single.html?id=${c.product_id}" class="fw-semibold">${escapeHtml(c.name)}</a>
                    <div class="small text-muted">${escapeHtml(c.meta)}</div>
                  </td>
                  <td class="text-end fw-bold text-primary">${formatRon(c.price_ron)}</td>
                  <td class="text-end">
                    <button type="button" class="btn btn-sm btn-secondary rounded-pill px-3"
                      onclick="addToCart(${c.product_id})">
                      + Cart
                    </button>
                  </td>
                </tr>
              `;
            })
            .join("");

          resultEl.innerHTML = `
            <div class="table-responsive">
              <table class="table align-middle mb-3">
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Component &amp; Specs</th>
                    <th class="text-end">Price</th>
                    <th class="text-end">Action</th>
                  </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-3 pt-2 border-top">
              <div>
                <span class="me-3">Platform: <strong class="text-secondary">${escapeHtml(data.socket)}</strong></span>
                <span class="me-3">Total: <strong class="text-primary fs-5">${formatRon(data.total_price_ron)}</strong></span>
                <span class="text-muted">Remaining Budget: ${formatRon(data.remaining_budget_ron)}</span>
              </div>
              <button type="button" id="add-all-build-btn" class="btn btn-primary rounded-pill px-4 py-2">
                <i class="fas fa-cart-plus me-2"></i>Add Full Build to Cart
              </button>
            </div>
          `;

          document
            .getElementById("add-all-build-btn")
            ?.addEventListener("click", () => {
              (window._lastAiBuild || []).forEach((c) => addToCart(c.product_id));
              showToast("Full AI build added to cart!");
            });
        } catch (err) {
          resultEl.innerHTML = `
            <div class="border rounded p-3 text-center">
              <p class="text-danger mb-1 fw-semibold">${escapeHtml(err.message)}</p>
              <small class="text-muted">Ensure Logica_AI.py is running on port 8000 and SQL Server is reachable.</small>
            </div>
          `;
        } finally {
          submitBtn.disabled = false;
        }
      }

      function resetCatalogFilters() {
        state.category = "";
        state.search = "";
        const select = document.getElementById("catalog-category-filter");
        if (select) select.value = "";
        loadCatalog();
      }

      function bindNavbarIntegration() {
        const navContainer = document.getElementById("navbar-placeholder");
        if (!navContainer) return;

        let observer = null;
        const hookSearch = () => {
          const searchInput = navContainer.querySelector('input[type="text"]');
          const searchBtn = navContainer.querySelector("button.btn-primary");
          if (!searchInput) return;

          if (observer) {
            observer.disconnect();
            observer = null;
          }

          updateNavbarCartTotal();
          if (searchInput.dataset.bound === "1") return;
          searchInput.dataset.bound = "1";

          const triggerSearch = () => {
            const q = searchInput.value.trim();
            if (q.length > 0 && q.length < 2) return;
            state.search = q;
            state.offset = 0;
            loadCatalog();
            document
              .getElementById("hardware-catalog")
              ?.scrollIntoView({ behavior: "smooth" });
          };

          searchBtn?.addEventListener("click", triggerSearch);
          searchInput.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter") {
              ev.preventDefault();
              triggerSearch();
            }
          });
        };

        hookSearch();
        if (!navContainer.querySelector('input[type="text"]')) {
          observer = new MutationObserver(hookSearch);
          observer.observe(navContainer, { childList: true });
        }
      }

      function initHomepage() {
        loadCategories();
        loadCatalog();
        loadProductListCarousel();
        loadBestsellers();
      }

      document.addEventListener("DOMContentLoaded", () => {
        bindNavbarIntegration();

        document.querySelectorAll(".catalog-tab-btn").forEach((btn) => {
          btn.addEventListener("click", (e) => {
            e.preventDefault();
            document
              .querySelectorAll(".catalog-tab-btn")
              .forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
            state.sort = btn.dataset.sort || "price_desc";
            state.offset = Number(btn.dataset.offset || 0);
            loadCatalog();
          });
        });

        document
          .getElementById("catalog-category-filter")
          ?.addEventListener("change", (e) => {
            state.category = e.target.value;
            state.offset = 0;
            loadCatalog();
          });

        document
          .getElementById("catalog-reset-btn")
          ?.addEventListener("click", resetCatalogFilters);

        document
          .getElementById("ai-config-form")
          ?.addEventListener("submit", runAiConfigurator);

        initHomepage();
      });