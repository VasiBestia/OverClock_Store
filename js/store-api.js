(() => {
    "use strict";

    const API_BASE = window.location.port === "8000" ? "" : "http://127.0.0.1:8000";
    const PAGE_SIZE = 9;

    const state = {
        category: new URLSearchParams(window.location.search).get("category") || "",
        search: new URLSearchParams(window.location.search).get("search") || "",
        maxPrice: 20000,
        sort: "price_desc",
        page: 1,
        totalItems: 0,
    };

    function formatRon(value) {
        return `${Number(value || 0).toLocaleString("ro-RO", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        })} RON`;
    }

    function escapeHtml(str) {
        return String(str ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    async function fetchJson(url) {
        const res = await fetch(`${API_BASE}${url}`);
        if (!res.ok) {
            throw new Error(`HTTP ${res.status} la ${url}`);
        }
        const totalHeader = res.headers.get("X-Total-Count");
        const data = await res.json();
        return {
            data,
            totalCount: totalHeader ? parseInt(totalHeader, 10) : data.length,
        };
    }

    // 1. Populează lista de categorii din sidebar (comună în shop.html și single.html)
    async function loadCategories() {
        const listEl = document.getElementById("shop-categories-list");
        if (!listEl) return;

        try {
            const { data: categories } = await fetchJson("/api/categories");
            const allActive = !state.category ? "fw-bold text-primary" : "text-dark";

            let html = `
                <li>
                    <div class="categories-item">
                        <a href="/html/shop.html" data-slug="" class="${allActive}">
                            <i class="fas fa-layer-group text-primary me-2"></i>All Components
                        </a>
                    </div>
                </li>
            `;

            html += categories
                .map((cat) => {
                    const activeClass = state.category === cat.slug ? "fw-bold text-primary" : "text-dark";
                    return `
                        <li>
                            <div class="categories-item">
                                <a href="/html/shop.html?category=${encodeURIComponent(cat.slug)}" data-slug="${escapeHtml(cat.slug)}" class="${activeClass}">
                                    <i class="fas fa-microchip text-primary me-2"></i>${escapeHtml(cat.display_name)}
                                </a>
                                <span>(${cat.product_count})</span>
                            </div>
                        </li>
                    `;
                })
                .join("");

            listEl.innerHTML = html;

            // Pe shop.html filtrăm fără reload complet al paginii
            if (document.getElementById("shop-products-grid")) {
                listEl.querySelectorAll("a[data-slug]").forEach((link) => {
                    link.addEventListener("click", (e) => {
                        e.preventDefault();
                        state.category = link.dataset.slug || "";
                        state.page = 1;
                        listEl.querySelectorAll("a[data-slug]").forEach((a) => {
                            a.classList.remove("fw-bold", "text-primary");
                            a.classList.add("text-dark");
                        });
                        link.classList.remove("text-dark");
                        link.classList.add("fw-bold", "text-primary");
                        loadShopProducts();
                    });
                });
            }
        } catch (err) {
            console.error("Eroare încărcare categorii:", err);
        }
    }

    // 2. Populează "Benchmarked Picks / Featured Products" din sidebar
    async function loadFeaturedSidebar() {
        const container = document.getElementById("shop-featured-list");
        if (!container) return;

        try {
            const { data: items } = await fetchJson("/api/products?sort=popular&limit=3");
            container.innerHTML = items
                .map(
                    (p) => `
                    <div class="featured-product-item mb-3">
                        <a href="/html/single.html?id=${p.product_id}" class="rounded me-3 d-flex align-items-center justify-content-center bg-white" style="width: 85px; height: 85px; overflow: hidden;">
                            <img src="${escapeHtml(p.image_url)}" class="img-fluid rounded" style="max-height: 80px; object-fit: contain;" alt="${escapeHtml(p.name)}">
                        </a>
                        <div>
                            <a href="/html/single.html?id=${p.product_id}" class="text-decoration-none">
                                <h6 class="mb-1 text-truncate" style="max-width: 165px;" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</h6>
                            </a>
                            <small class="text-muted d-block mb-1">${escapeHtml(p.category_name)}</small>
                            <div class="d-flex flex-column">
                                <h6 class="fw-bold text-primary mb-0">${formatRon(p.price_ron)}</h6>
                                <small class="text-decoration-line-through text-muted">${formatRon(p.old_price_ron)}</small>
                            </div>
                        </div>
                    </div>
                `
                )
                .join("");
        } catch (err) {
            console.error("Eroare încărcare featured:", err);
        }
    }

    // 3. Randare carduri pentru shop.html (Grid + List)
    function renderGridCard(p) {
        const detailUrl = `/html/single.html?id=${p.product_id}`;
        const stockBadge = p.stock_qty > 0 ? "In Stock" : "Out of Stock";
        return `
            <div class="col-md-6 col-lg-4">
                <div class="product-item rounded h-100 d-flex flex-column">
                    <div class="product-item-inner border rounded flex-grow-1">
                        <div class="product-item-inner-item bg-white d-flex align-items-center justify-content-center" style="height: 210px;">
                            <img src="${escapeHtml(p.image_url)}" class="img-fluid rounded-top p-3" style="max-height: 190px; object-fit: contain;" alt="${escapeHtml(p.name)}">
                            <div class="product-new">${stockBadge}</div>
                            <div class="product-details">
                                <a href="${detailUrl}" title="View Details"><i class="fa fa-eye fa-1x"></i></a>
                            </div>
                        </div>
                        <div class="text-center rounded-bottom p-4">
                            <a href="/html/shop.html?category=${encodeURIComponent(p.category_slug)}" class="d-block mb-2 small text-muted">${escapeHtml(p.category_name)}</a>
                            <a href="${detailUrl}" class="d-block h5 text-truncate" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</a>
                            <del class="me-2 small text-muted">${formatRon(p.old_price_ron)}</del>
                            <span class="text-primary fs-5 fw-bold d-block mt-1">${formatRon(p.price_ron)}</span>
                        </div>
                    </div>
                    <div class="product-item-add border border-top-0 rounded-bottom text-center p-3 pt-0">
                        <a href="${detailUrl}" class="btn btn-primary border-secondary rounded-pill py-2 px-4 mt-2">
                            <i class="fas fa-eye me-2"></i> View Specs
                        </a>
                    </div>
                </div>
            </div>
        `;
    }

    function renderListCard(p) {
        const detailUrl = `/html/single.html?id=${p.product_id}`;
        return `
            <div class="col-md-6 col-xl-4">
                <div class="products-mini-item border rounded">
                    <div class="row g-0">
                        <div class="col-5">
                            <div class="products-mini-img border-end h-100">
                                <img src="${escapeHtml(p.image_url)}" class="img-fluid" alt="${escapeHtml(p.name)}" onerror="this.onerror=null;this.src='/img/categories/case.svg';">
                                <div class="products-mini-icon rounded-circle bg-primary">
                                    <a href="${detailUrl}" aria-label="View ${escapeHtml(p.name)}"><i class="fa fa-eye fa-1x text-white"></i></a>
                                </div>
                            </div>
                        </div>
                        <div class="col-7">
                            <div class="products-mini-content p-3">
                                <a href="/html/shop.html?category=${encodeURIComponent(p.category_slug)}" class="d-block mb-1 small text-secondary">${escapeHtml(p.category_name)}</a>
                                <a href="${detailUrl}" class="d-block h5 text-truncate" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</a>
                                <del class="me-2 small text-muted">${formatRon(p.old_price_ron)}</del>
                                <span class="text-primary fs-5 fw-bold d-block">${formatRon(p.price_ron)}</span>
                            </div>
                        </div>
                    </div>
                    <div class="products-mini-add border-top p-3 d-flex justify-content-between align-items-center gap-2">
                        <button type="button" class="btn btn-primary border-secondary rounded-pill py-1 px-3 js-quick-add" data-product-id="${p.product_id}">
                            <i class="fas fa-shopping-cart me-2"></i>Add To Cart
                        </button>
                        <small class="text-muted">Stock: ${p.stock_qty}</small>
                    </div>
                </div>
            </div>
        `;
    }

    function renderPagination() {
        const pagEl = document.getElementById("shop-pagination");
        if (!pagEl) return;

        const totalPages = Math.max(1, Math.ceil(state.totalItems / PAGE_SIZE));
        if (totalPages <= 1) {
            pagEl.innerHTML = "";
            return;
        }

        const startPage = Math.max(1, state.page - 2);
        const endPage = Math.min(totalPages, startPage + 4);
        let html = `<a href="#" data-page="${Math.max(1, state.page - 1)}" class="rounded">&laquo;</a>`;

        for (let i = startPage; i <= endPage; i++) {
            const active = i === state.page ? "active rounded" : "rounded";
            html += `<a href="#" data-page="${i}" class="${active}">${i}</a>`;
        }

        html += `<a href="#" data-page="${Math.min(totalPages, state.page + 1)}" class="rounded">&raquo;</a>`;
        pagEl.innerHTML = html;

        pagEl.querySelectorAll("a[data-page]").forEach((a) => {
            a.addEventListener("click", (e) => {
                e.preventDefault();
                const targetPage = parseInt(a.dataset.page, 10);
                if (targetPage !== state.page) {
                    state.page = targetPage;
                    loadShopProducts();
                    window.scrollTo({ top: 350, behavior: "smooth" });
                }
            });
        });
    }

    async function loadShopProducts() {
        const gridEl = document.getElementById("shop-products-grid");
        const listEl = document.getElementById("shop-products-list");
        if (!gridEl) return;

        const params = new URLSearchParams({
            sort: state.sort,
            offset: String((state.page - 1) * PAGE_SIZE),
            limit: String(PAGE_SIZE),
            max_price: String(state.maxPrice),
        });
        if (state.category) params.set("category", state.category);
        if (state.search.trim().length >= 2) params.set("search", state.search.trim());

        gridEl.innerHTML = `<div class="col-12 text-center py-5 text-muted">Se încarcă produsele din baza de date...</div>`;

        try {
            const { data: products, totalCount } = await fetchJson(`/api/products?${params.toString()}`);
            state.totalItems = totalCount;

            if (!products.length) {
                const emptyMsg = `<div class="col-12 text-center py-5"><h5>Niciun produs găsit pentru filtrele selectate.</h5></div>`;
                gridEl.innerHTML = emptyMsg;
                if (listEl) listEl.innerHTML = emptyMsg;
                renderPagination();
                return;
            }

            gridEl.innerHTML = products.map(renderGridCard).join("");
            if (listEl) {
                listEl.innerHTML = products.map(renderListCard).join("");
                bindQuickAddButtons(listEl, products);
            }
            renderPagination();
        } catch (err) {
            console.error("Eroare la încărcarea catalogului:", err);
            gridEl.innerHTML = `<div class="col-12 text-center py-5 text-danger">Eroare la conectarea cu API-ul FastAPI.</div>`;
        }
    }

    function initShopControls() {
        const searchInput = document.getElementById("shop-search-input");
        const sortSelect = document.getElementById("electronics");
        const rangeInput = document.getElementById("rangeInput");

        if (searchInput) {
            searchInput.value = state.search;
            let debounceTimer = null;
            searchInput.addEventListener("input", () => {
                clearTimeout(debounceTimer);
                debounceTimer = setTimeout(() => {
                    state.search = searchInput.value;
                    state.page = 1;
                    loadShopProducts();
                }, 400);
            });
        }

        if (sortSelect) {
            sortSelect.addEventListener("change", () => {
                state.sort = sortSelect.value;
                state.page = 1;
                loadShopProducts();
            });
        }

        if (rangeInput) {
            rangeInput.addEventListener("change", () => {
                state.maxPrice = Number(rangeInput.value);
                state.page = 1;
                loadShopProducts();
            });
        }
    }

    async function loadSingleProductPage() {
        const container = document.getElementById("single-product-container");
        if (!container) return;

        const urlParams = new URLSearchParams(window.location.search);
        let productId = urlParams.get("id");

        try {
            if (!productId) {
                const { data: fallbackList } = await fetchJson("/api/products?limit=1");
                if (!fallbackList.length) return;
                productId = String(fallbackList[0].product_id);
            }

            const { data: product } = await fetchJson(`/api/products/${encodeURIComponent(productId)}`);

            document.title = `${product.name} | OverClock Store`;
            document.getElementById("sp-image").src = product.image_url;
            document.getElementById("sp-image").alt = product.name;
            document.getElementById("sp-name").textContent = product.name;

            const catLink = document.getElementById("sp-category-link");
            catLink.textContent = product.category_name;
            catLink.href = `/html/shop.html?category=${encodeURIComponent(product.category_slug)}`;

            document.getElementById("sp-price").textContent = formatRon(product.price_ron);
            document.getElementById("sp-old-price").textContent = formatRon(product.old_price_ron);
            document.getElementById("sp-id").textContent = `#${product.product_id}`;
            document.getElementById("sp-stock").textContent =
                product.stock_qty > 0 ? `${product.stock_qty} bucăți în stoc` : "Stoc epuizat";

            const addBtn = document.getElementById("sp-add-to-cart");
            if (addBtn) {
                addBtn.onclick = () => {
                    const qtyVal = parseInt(document.getElementById("sp-qty")?.value || "1", 10);
                    addToCart(product, qtyVal);
                    window.location.href = "/html/cart.html";
                };
            }

            const relatedGrid = document.getElementById("related-products-grid");
            if (relatedGrid) {
                const { data: related } = await fetchJson(
                    `/api/products?category=${encodeURIComponent(product.category_slug)}&limit=4`
                );
                const filtered = related.filter((item) => item.product_id !== product.product_id).slice(0, 3);
                relatedGrid.innerHTML = filtered.map(renderGridCard).join("");
            }
        } catch (err) {
            console.error("Eroare la încărcarea produsului:", err);
            document.getElementById("sp-name").textContent = "Produsul nu a fost găsit în baza de date.";
        }
    }
    // =========================================================
    // 5. COȘ DE CUMPĂRĂTURI (localStorage + Total Navbar + cart.html)
    // =========================================================
    const CART_KEY = "overclock_cart";

    function getCart() {
        try {
            const raw = localStorage.getItem(CART_KEY);
            const parsed = raw ? JSON.parse(raw) : [];
            if (!Array.isArray(parsed)) return [];
            return parsed.map((item) => {
                const normalizedQty = Math.max(1, Number(item.qty ?? item.quantity ?? 1) || 1);
                return {
                    ...item,
                    qty: normalizedQty,
                    quantity: normalizedQty,
                };
            });
        } catch {
            return [];
        }
    }

    function saveCart(items) {
        const normalized = items.map((item) => {
            const normalizedQty = Math.max(1, Number(item.qty ?? item.quantity ?? 1) || 1);
            return {
                ...item,
                qty: normalizedQty,
                quantity: normalizedQty,
            };
        });
        localStorage.setItem(CART_KEY, JSON.stringify(normalized));
        updateNavbarCartBadge();
    }

    function addToCart(product, quantity = 1) {
        const qtyToAdd = Math.max(1, Number.isFinite(quantity) ? Math.floor(quantity) : 1);
        const cart = getCart();
        const existing = cart.find((item) => Number(item.product_id) === Number(product.product_id));

        if (existing) {
            existing.qty += qtyToAdd;
            existing.quantity = existing.qty;
        } else {
            cart.push({
                product_id: Number(product.product_id),
                name: product.name,
                category_name: product.category_name || "",
                price_ron: Number(product.price_ron || 0),
                image_url: product.image_url || "",
                qty: qtyToAdd,
                quantity: qtyToAdd,
            });
        }
        saveCart(cart);
    }

    function updateNavbarCartBadge() {
        const cart = getCart();
        const totalRon = cart.reduce(
            (sum, item) => sum + Number(item.price_ron || 0) * (item.qty || 1),
            0
        );
        const formatted = `${Number(totalRon).toLocaleString("ro-RO", {
            minimumFractionDigits: 0,
            maximumFractionDigits: 2,
        })} RON`;

        document.querySelectorAll('a[href="/html/cart.html"] span.text-dark').forEach((el) => {
            el.textContent = formatted;
        });
    }

    function initCartPageEvents() {
        const tbody = document.getElementById("cart-items-body");
        if (!tbody) return;

        const subtotalEl = document.getElementById("cart-subtotal");
        const totalEl = document.getElementById("cart-total");
        const clearBtn =
            document.getElementById("clear-cart-btn") ||
            document.getElementById("clear-cart") ||
            Array.from(document.querySelectorAll("button, a")).find(
                (el) => el.textContent.trim().toLowerCase() === "clear cart"
            );

        if (clearBtn) {
            clearBtn.addEventListener("click", (e) => {
                e.preventDefault();
                saveCart([]);
                renderCart();
            });
        }

        renderCart();

        function renderCart() {
            const cart = getCart();
            if (!cart.length) {
                tbody.innerHTML = `
                    <tr>
                        <td colspan="6" class="text-center py-5">
                            <p class="mb-3">Coșul tău este gol.</p>
                            <a href="/html/shop.html" class="btn btn-primary rounded-pill px-4">Înapoi la catalog</a>
                        </td>
                    </tr>`;
                if (subtotalEl) subtotalEl.textContent = formatRon(0);
                if (totalEl) totalEl.textContent = formatRon(0);
                return;
            }

            let subtotal = 0;
            tbody.innerHTML = cart
                .map((item, idx) => {
                    const line = item.price_ron * item.qty;
                    subtotal += line;
                    return `
                        <tr>
                            <td><img src="${escapeHtml(item.image_url)}" alt="" style="width:60px;height:60px;object-fit:contain;"></td>
                            <td><a href="/html/single.html?id=${item.product_id}">${escapeHtml(item.name)}</a></td>
                            <td>${formatRon(item.price_ron)}</td>
                            <td>
                                <div class="input-group quantity" style="width:110px;">
                                    <button type="button" class="btn btn-sm btn-minus rounded-circle bg-light border" data-idx="${idx}"><i class="fa fa-minus"></i></button>
                                    <input type="text" class="form-control form-control-sm text-center border-0" value="${item.qty}" readonly>
                                    <button type="button" class="btn btn-sm btn-plus rounded-circle bg-light border" data-idx="${idx}"><i class="fa fa-plus"></i></button>
                                </div>
                            </td>
                            <td class="fw-bold">${formatRon(line)}</td>
                            <td><button type="button" class="btn btn-sm btn-outline-danger" data-remove="${idx}"><i class="fa fa-times"></i></button></td>
                        </tr>`;
                })
                .join("");

            const shipping = subtotal >= 700 ? 0 : 25;
            if (subtotalEl) subtotalEl.textContent = formatRon(subtotal);
            if (totalEl) totalEl.textContent = formatRon(subtotal + shipping);

            tbody.querySelectorAll("[data-idx]").forEach((btn) => {
                btn.addEventListener("click", () => {
                    const i = Number(btn.dataset.idx);
                    const updated = getCart();
                    if (!updated[i]) return;
                    if (btn.classList.contains("btn-plus")) updated[i].qty += 1;
                    else updated[i].qty = Math.max(1, updated[i].qty - 1);
                    updated[i].quantity = updated[i].qty;
                    saveCart(updated);
                    renderCart();
                });
            });

            tbody.querySelectorAll("[data-remove]").forEach((btn) => {
                btn.addEventListener("click", () => {
                    const i = Number(btn.dataset.remove);
                    const updated = getCart().filter((_, idx) => idx !== i);
                    saveCart(updated);
                    renderCart();
                });
            });
        }

        renderCart();
    }
    // =========================================================
    // 6. PAGINA CHEACKOUT.HTML
    // =========================================================
    function initCheckoutPage() {
        const tbody = document.getElementById("co-items-body");
        if (!tbody) return;

        const subtotalEl = document.getElementById("co-subtotal");
        const totalEl = document.getElementById("co-total");
        const courierLabel = document.getElementById("co-ship-courier-label");
        const submitBtn = document.getElementById("co-submit-btn");
        const form = document.getElementById("checkout-page-form");
        const feedbackEl = document.getElementById("co-feedback");

        function getSelectedShippingMethod() {
            const checked = document.querySelector('input[name="co_shipping"]:checked');
            return checked ? checked.value : "courier";
        }

        function refreshCheckoutSummary() {
            const cart = getCart();

            if (!cart.length) {
                tbody.innerHTML = `
                    <tr>
                        <td colspan="5" class="text-center py-4">
                            <p class="mb-2">Your cart is empty.</p>
                            <a href="/html/shop.html" class="btn btn-sm btn-primary rounded-pill px-3">Go to Catalog</a>
                        </td>
                    </tr>
                `;
                if (subtotalEl) subtotalEl.textContent = formatRon(0);
                if (totalEl) totalEl.textContent = formatRon(0);
                if (submitBtn) submitBtn.disabled = true;
                return;
            }

            if (submitBtn) submitBtn.disabled = false;

            let subtotal = 0;
            tbody.innerHTML = cart
                .map((item) => {
                    const lineTotal = item.price_ron * item.quantity;
                    subtotal += lineTotal;
                    return `
                        <tr class="text-center">
                            <th scope="row" class="text-start py-3">
                                <a href="/html/single.html?id=${item.product_id}" class="text-decoration-none">
                                    ${escapeHtml(item.name)}
                                </a>
                            </th>
                            <td class="py-3 small text-muted">${escapeHtml(item.category_name)}</td>
                            <td class="py-3">${formatRon(item.price_ron)}</td>
                            <td class="py-3">${item.quantity}</td>
                            <td class="py-3 fw-semibold">${formatRon(lineTotal)}</td>
                        </tr>
                    `;
                })
                .join("");

            const method = getSelectedShippingMethod();
            const courierCost = subtotal >= 700 ? 0 : 25;
            if (courierLabel) {
                courierLabel.textContent =
                    courierCost === 0
                        ? "Standard Courier: FREE (Order over 700 RON)"
                        : "Standard Courier: 25,00 RON (Free over 700 RON)";
            }

            const shippingCost = method === "pickup" ? 0 : courierCost;
            const grandTotal = subtotal + shippingCost;

            if (subtotalEl) subtotalEl.textContent = formatRon(subtotal);
            if (totalEl) totalEl.textContent = formatRon(grandTotal);
        }

        refreshCheckoutSummary();

        document.querySelectorAll('input[name="co_shipping"]').forEach((radio) => {
            radio.addEventListener("change", refreshCheckoutSummary);
        });

        if (form) {
            form.addEventListener("submit", async (e) => {
                e.preventDefault();
                const cart = getCart();
                if (!cart.length) return;

                if (submitBtn) {
                    submitBtn.disabled = true;
                    submitBtn.textContent = "Placing order...";
                }

                const firstName = document.getElementById("co-first-name").value.trim();
                const lastName = document.getElementById("co-last-name").value.trim();
                const rawAddress = document.getElementById("co-address").value.trim();
                const zip = document.getElementById("co-zip")?.value.trim() || "";
                const notes = document.getElementById("co-notes")?.value.trim() || "";

                const fullAddress = [rawAddress, zip ? `CP ${zip}` : "", notes ? `(${notes})` : ""]
                    .filter(Boolean)
                    .join(" ");

                const payload = {
                    full_name: `${firstName} ${lastName}`.trim(),
                    email: document.getElementById("co-email").value.trim(),
                    phone: document.getElementById("co-phone").value.trim(),
                    city: document.getElementById("co-city").value.trim(),
                    address_line: fullAddress,
                    shipping_method: getSelectedShippingMethod(),
                    items: cart.map((item) => ({
                        product_id: item.product_id,
                        quantity: item.quantity,
                    })),
                };

                try {
                    const res = await fetch(`${API_BASE}/api/orders`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(payload),
                    });
                    const body = await res.json();

                    if (!res.ok) {
                        throw new Error(body.detail || "Eroare la înregistrarea comenzii.");
                    }

                    saveCart([]);
                    refreshCheckoutSummary();
                    form.reset();

                    if (feedbackEl) {
                        feedbackEl.innerHTML = `
                            <div class="alert alert-success mb-0">
                                Comanda <strong>#${body.order_id}</strong> în valoare de <strong>${formatRon(body.total_ron)}</strong> a fost plasată cu succes!
                            </div>
                        `;
                    }
                } catch (err) {
                    if (feedbackEl) {
                        feedbackEl.innerHTML = `<div class="alert alert-danger mb-0">${escapeHtml(err.message)}</div>`;
                    }
                } finally {
                    if (submitBtn) {
                        submitBtn.disabled = false;
                        submitBtn.textContent = "Place Order";
                    }
                }
            });
        }
    }

    function bindQuickAddButtons(container, products) {
        if (!container || !Array.isArray(products)) return;
        const byId = new Map(products.map((p) => [Number(p.product_id), p]));
        container.querySelectorAll(".js-quick-add").forEach((btn) => {
            btn.addEventListener("click", () => {
                const product = byId.get(Number(btn.dataset.productId));
                if (!product) return;
                addToCart(product, 1);
                const original = btn.innerHTML;
                btn.innerHTML = '<i class="fas fa-check me-2"></i>Added';
                setTimeout(() => {
                    btn.innerHTML = original;
                }, 1200);
            });
        });
    }

    async function loadBestsellerPage() {
        const popularGrid = document.getElementById("bestseller-products-grid");
        const flagshipGrid = document.getElementById("bestseller-top-grid");
        if (!popularGrid && !flagshipGrid) return;

        try {
            if (popularGrid) {
                const { data: popular } = await fetchJson("/api/products?sort=popular&limit=9");
                if (popular.length) {
                    popularGrid.innerHTML = popular.map(renderListCard).join("");
                    bindQuickAddButtons(popularGrid, popular);
                } else {
                    popularGrid.innerHTML = `<div class="col-12 text-center py-4 text-muted">No bestseller products available.</div>`;
                }
            }
            if (flagshipGrid) {
                const { data: flagship } = await fetchJson("/api/products?sort=price_desc&limit=8");
                if (flagship.length) {
                    flagshipGrid.innerHTML = flagship.map(renderGridCard).join("");
                } else {
                    flagshipGrid.innerHTML = `<div class="col-12 text-center py-4 text-muted">No flagship components available.</div>`;
                }
            }
        } catch (err) {
            console.error("Eroare la încărcarea bestseller:", err);
            const offlineHtml = `
                <div class="col-12">
                    <div class="bg-light border rounded p-4 text-center">
                        <i class="fas fa-plug fa-2x text-secondary mb-3"></i>
                        <h5 class="mb-2">Hardware catalog API offline</h5>
                        <p class="text-muted mb-0">Start the FastAPI backend (<code>uvicorn Logica_AI:app --reload</code>) to load live OverClock Store bestsellers.</p>
                    </div>
                </div>
            `;
            if (popularGrid) popularGrid.innerHTML = offlineHtml;
            if (flagshipGrid) flagshipGrid.innerHTML = offlineHtml;
        }
    }
    window.addEventListener("overclock:add-to-cart", (event) => {
        const detail = event.detail || {};
        if (!detail.product || !detail.product.product_id) return;
        if (detail.product.stock_qty !== undefined && Number(detail.product.stock_qty) <= 0) return;
        addToCart(detail.product, Number(detail.quantity || 1));
    });

    window.addEventListener("overclock:add-build-to-cart", (event) => {
        const components = event.detail?.components;
        if (!Array.isArray(components)) return;
        for (const comp of components) {
            if (!comp || !comp.product_id) continue;
            if (comp.stock_qty !== undefined && Number(comp.stock_qty) <= 0) continue;
            addToCart(
                {
                    ...comp,
                    category_name: comp.category_name || comp.role || "",
                },
                1
            );
        }
    });

    document.addEventListener("DOMContentLoaded", () => {
        loadCategories();
        loadFeaturedSidebar();
        updateNavbarCartBadge();
        initCartPageEvents();
        initCheckoutPage();

        if (document.getElementById("shop-products-grid")) {
            initShopControls();
            loadShopProducts();
        }

        if (document.getElementById("single-product-container")) {
            loadSingleProductPage();
        }

        if (document.getElementById("bestseller-products-grid") || document.getElementById("bestseller-top-grid")) {
            loadBestsellerPage();
        }
    });

})();