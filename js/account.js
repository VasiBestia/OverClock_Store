(() => {
  "use strict";

  const USER_KEY = "overclock_user_v1";
  const PREFS_KEY = "overclock_prefs_v1";
  const API_BASE =
    window.location.port === "8000" ? "" : "http://127.0.0.1:8000";

  const DEFAULT_USER = {
    customer_id: null,
    full_name: "Guest Enthusiast",
    email: "",
    phone: "",
    city: "Bucharest",
    address_line: "",
    token: "",
    logged_in: false,
  };

  function getUser() {
    try {
      const saved = JSON.parse(localStorage.getItem(USER_KEY) || "null");
      return saved ? { ...DEFAULT_USER, ...saved } : { ...DEFAULT_USER };
    } catch {
      return { ...DEFAULT_USER };
    }
  }

  function saveUser(user) {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    syncTopbarState();
  }

  function getPrefs() {
    try {
      return {
        currency: "RON",
        ...JSON.parse(localStorage.getItem(PREFS_KEY) || "{}"),
      };
    } catch {
      return { currency: "RON" };
    }
  }

  function savePrefs(next) {
    const merged = { ...getPrefs(), ...next };
    localStorage.setItem(PREFS_KEY, JSON.stringify(merged));
    syncTopbarState();
  }

  async function apiRequest(path, options = {}) {
    const res = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  }

  function syncTopbarState() {
    const prefs = getPrefs();
    const user = getUser();

    const curEl = document.getElementById("oc-currency-label");
    const accEl = document.getElementById("oc-account-label");
    const ddName = document.getElementById("oc-dd-user-name");
    const ddEmail = document.getElementById("oc-dd-user-email");
    const ddSignin = document.getElementById("oc-dd-signin");
    const ddRegister = document.getElementById("oc-dd-register");
    const ddSignout = document.getElementById("oc-dd-signout");
    const topSigninBtn = document.getElementById("oc-top-signin-btn");
    const topRegBtn = document.getElementById("oc-top-register-btn");
    const mobileAuthLink = document.getElementById("oc-mobile-auth-link");

    if (curEl) curEl.textContent = prefs.currency;

    if (user.logged_in && user.email) {
      const firstName = user.full_name.split(" ")[0] || "Account";
      if (accEl) accEl.textContent = firstName;
      if (ddName) ddName.textContent = user.full_name;
      if (ddEmail) ddEmail.textContent = user.email;
      ddSignin?.classList.add("d-none");
      ddRegister?.classList.add("d-none");
      topSigninBtn?.classList.add("d-none");
      topRegBtn?.classList.add("d-none");
      ddSignout?.classList.remove("d-none");
      if (mobileAuthLink) {
        mobileAuthLink.href = "/html/account.html";
        mobileAuthLink.innerHTML = `<i class="fas fa-user-check"></i><span>${firstName}</span>`;
      }
    } else {
      if (accEl) accEl.textContent = "My Account";
      if (ddName) ddName.textContent = "Guest Enthusiast";
      if (ddEmail) ddEmail.textContent = "Sign in to sync SQL Server account";
      ddSignin?.classList.remove("d-none");
      ddRegister?.classList.remove("d-none");
      topSigninBtn?.classList.remove("d-none");
      topRegBtn?.classList.remove("d-none");
      ddSignout?.classList.add("d-none");
      if (mobileAuthLink) {
        mobileAuthLink.href = "/html/login.html";
        mobileAuthLink.innerHTML = `<i class="fas fa-user"></i><span>Sign In / Register</span>`;
      }
    }
  }

  function showFeedback(elementId, message, isError = false) {
    const box = document.getElementById(elementId);
    if (!box) return;
    box.className = `alert ${isError ? "alert-danger" : "alert-success"} mb-3`;
    box.textContent = message;
  }

  function bindGlobalActions() {
    document.addEventListener("click", (e) => {
      if (
        e.target.closest("#oc-dd-signout") ||
        e.target.closest("#acc-signout-btn")
      ) {
        e.preventDefault();
        saveUser({ ...DEFAULT_USER });
        if (window.location.pathname.endsWith("/html/account.html")) {
          window.location.href = "/html/login.html";
        }
      }
    });
  }

  function initLoginPage() {
    const signinForm = document.getElementById("oc-signin-form");
    if (!signinForm) return;

    signinForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = document.getElementById("login-submit-btn");
      if (btn) btn.disabled = true;

      try {
        const email = document.getElementById("login-email").value.trim();
        const password = document.getElementById("login-password").value;
        const data = await apiRequest("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });

        saveUser({
          ...data,
          logged_in: true,
        });
        window.location.href = "/html/account.html#builds";
      } catch (err) {
        showFeedback("auth-feedback", err.message, true);
      } finally {
        if (btn) btn.disabled = false;
      }
    });
  }

  function initRegisterPage() {
    const registerForm = document.getElementById("oc-register-form");
    if (!registerForm) return;

    registerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = document.getElementById("register-submit-btn");
      if (btn) btn.disabled = true;

      try {
        const payload = {
          full_name: document.getElementById("reg-name").value.trim(),
          email: document.getElementById("reg-email").value.trim(),
          phone: document.getElementById("reg-phone").value.trim(),
          city: document.getElementById("reg-city").value.trim() || "Bucharest",
          address_line: document.getElementById("reg-address").value.trim(),
          password: document.getElementById("reg-password").value,
        };

        const data = await apiRequest("/api/auth/register", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        saveUser({
          ...data,
          logged_in: true,
        });
        window.location.href = "/html/account.html#builds";
      } catch (err) {
        showFeedback("auth-feedback", err.message, true);
      } finally {
        if (btn) btn.disabled = false;
      }
    });
  }

  async function initAccountPage() {
    const buildsList = document.getElementById("acc-builds-list");
    if (!buildsList) return;

    const user = getUser();
    const guestBanner = document.getElementById("acc-guest-banner");
    if (!user.logged_in || !user.email) {
      guestBanner?.classList.remove("d-none");
      guestBanner?.classList.add("d-flex");
    }

    const displayName = user.full_name || "Guest Enthusiast";
    const initials = displayName
      .split(" ")
      .map((p) => p[0])
      .join("")
      .slice(0, 2)
      .toUpperCase();

    document.getElementById("acc-avatar").textContent = initials || "OC";
    document.getElementById("acc-profile-name").textContent = displayName;
    document.getElementById("acc-profile-email").textContent =
      user.email || "guest@overclockstore.ro";

    function activatePanel(panelName) {
      const valid = ["builds", "orders", "tickets", "settings"].includes(
        panelName,
      )
        ? panelName
        : "builds";

      document.querySelectorAll("[data-panel]").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.panel === valid);
      });
      ["builds", "orders", "tickets", "settings"].forEach((name) => {
        const el = document.getElementById(`panel-${name}`);
        if (el) el.classList.toggle("d-none", name !== valid);
      });
    }

    document.querySelectorAll("[data-panel]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.panel;
        window.location.hash = target;
        activatePanel(target);
      });
    });

    window.addEventListener("hashchange", () => {
      activatePanel(window.location.hash.replace("#", ""));
    });
    activatePanel(window.location.hash.replace("#", ""));

    async function loadDashboardFromDb() {
      if (!user.logged_in || !user.email) {
        buildsList.innerHTML = `<div class="oc-item-card text-muted">Sign in to view your saved AI builds from SQL Server.</div>`;
        document.getElementById("acc-orders-list").innerHTML =
          `<div class="oc-item-card text-muted">Sign in to view your order history.</div>`;
        document.getElementById("acc-tickets-list").innerHTML =
          `<div class="oc-item-card text-muted">Sign in to submit or track IT service tickets.</div>`;
        return;
      }

      try {
        const dash = await apiRequest(
          `/api/account/dashboard?email=${encodeURIComponent(user.email)}`,
        );

        // 1. Saved AI Builds
        document.getElementById("acc-builds-count").textContent = String(
          dash.builds.length,
        );
        buildsList.innerHTML = dash.builds.length
          ? dash.builds
              .map((b) => {
                const summary = Array.isArray(b.components)
                  ? b.components.map((c) => c.name).join(" • ")
                  : "";
                return `
                  <div class="oc-item-card d-flex flex-column flex-md-row justify-content-between align-items-md-center gap-3">
                    <div>
                      <div class="d-flex align-items-center gap-2 mb-1">
                        <span class="oc-status-pill is-ready">${b.socket_code}</span>
                        <small class="text-muted text-uppercase">${b.use_case} • ${b.created_date || ""}</small>
                      </div>
                      <h5 class="mb-1">${b.build_name}</h5>
                      <p class="text-muted small mb-0">${summary || "Custom AI Configuration"}</p>
                    </div>
                    <div class="text-md-end flex-shrink-0">
                      <div class="fs-5 fw-bold text-secondary mb-2">${Number(b.total_price_ron).toLocaleString("ro-RO")} RON</div>
                      <a href="/index.html#ai-configurator" class="btn btn-sm btn-primary rounded-pill px-3">Open Builder</a>
                    </div>
                  </div>`;
              })
              .join("")
          : `<div class="oc-item-card text-muted">No saved AI builds yet. Generate a rig from the AI Configurator!</div>`;

        // 2. Order History
        const ordersList = document.getElementById("acc-orders-list");
        document.getElementById("acc-orders-count").textContent = String(
          dash.orders.length,
        );
        ordersList.innerHTML = dash.orders.length
          ? dash.orders
              .map(
                (o) => `
                <div class="oc-item-card d-flex flex-column flex-md-row justify-content-between align-items-md-center gap-3">
                  <div>
                    <div class="d-flex align-items-center gap-2 mb-1">
                      <strong>Order #${o.order_id}</strong>
                      <span class="oc-status-pill is-progress">${o.order_status}</span>
                    </div>
                    <p class="text-muted small mb-0">${o.items_summary || "Hardware Order"} • ${o.created_date || ""}</p>
                  </div>
                  <div class="fs-5 fw-bold text-primary">${Number(o.total_ron).toLocaleString("ro-RO")} RON</div>
                </div>`,
              )
              .join("")
          : `<div class="oc-item-card text-muted">No orders placed with this email yet.</div>`;

        // 3. Service Tickets
        const ticketsList = document.getElementById("acc-tickets-list");
        document.getElementById("acc-tickets-count").textContent = String(
          dash.tickets.length,
        );
        ticketsList.innerHTML = dash.tickets.length
          ? dash.tickets
              .map(
                (t) => `
                <div class="oc-item-card d-flex flex-column flex-md-row justify-content-between align-items-md-center gap-3">
                  <div>
                    <div class="d-flex align-items-center gap-2 mb-1">
                      <strong>#SRV-${t.ticket_id} — ${t.service_type}</strong>
                      <span class="oc-status-pill ${t.status === "Completed" ? "is-ready" : "is-progress"}">${t.status}</span>
                    </div>
                    <p class="text-muted small mb-0">${t.notes} (${t.created_date || ""})</p>
                  </div>
                </div>`,
              )
              .join("")
          : `<div class="oc-item-card text-muted">No active service tickets.</div>`;

        // 4. Prefill Settings from SQL Server
        const prof = dash.profile || user;
        document.getElementById("set-name").value = prof.full_name || "";
        document.getElementById("set-email").value = prof.email || user.email;
        document.getElementById("set-phone").value = prof.phone || "";
        document.getElementById("set-city").value = prof.city || "";
        document.getElementById("set-address").value = prof.address_line || "";
      } catch (err) {
        buildsList.innerHTML = `<div class="alert alert-danger">${err.message}</div>`;
      }
    }

    await loadDashboardFromDb();

    // Submit new Service Ticket -> SQL Server
    document
      .getElementById("oc-ticket-form")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!user.logged_in || !user.email) {
          window.location.href = "/html/login.html";
          return;
        }
        try {
          await apiRequest("/api/account/tickets", {
            method: "POST",
            body: JSON.stringify({
              email: user.email,
              service_type: document.getElementById("ticket-service").value,
              notes: document.getElementById("ticket-notes").value.trim(),
            }),
          });
          e.target.reset();
          await loadDashboardFromDb();
        } catch (err) {
          alert(err.message);
        }
      });

    // Save Profile Settings -> SQL Server
    document
      .getElementById("oc-settings-form")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!user.logged_in || !user.email) {
          window.location.href = "/html/login.html";
          return;
        }
        try {
          const payload = {
            email: user.email,
            full_name: document.getElementById("set-name").value.trim(),
            phone: document.getElementById("set-phone").value.trim(),
            city: document.getElementById("set-city").value.trim(),
            address_line: document.getElementById("set-address").value.trim(),
          };
          await apiRequest("/api/account/profile", {
            method: "PUT",
            body: JSON.stringify(payload),
          });
          saveUser({ ...getUser(), ...payload });
          document.getElementById("acc-profile-name").textContent =
            payload.full_name;
          showFeedback(
            "settings-feedback",
            "Profile updated in SQL Server (dbo.customers).",
          );
        } catch (err) {
          showFeedback("settings-feedback", err.message, true);
        }
      });
  }

  // Helper global pentru salvarea unui build din AI Configurator în SQL Server
  window.OverClockAccount = {
    getUser,
    async saveAiBuild(buildPayload) {
      const user = getUser();
      if (!user.logged_in || !user.email) {
        window.location.href = "/html/login.html";
        return null;
      }
      return apiRequest("/api/account/builds", {
        method: "POST",
        body: JSON.stringify({
          email: user.email,
          ...buildPayload,
        }),
      });
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    bindGlobalActions();
    initLoginPage();
    initRegisterPage();
    initAccountPage();
    setTimeout(syncTopbarState, 120);
  });
})();
