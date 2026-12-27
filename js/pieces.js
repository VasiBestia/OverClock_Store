document.addEventListener("DOMContentLoaded", () => {
  const formatRon = (amount) =>
    `${Number(amount || 0).toLocaleString("ro-RO", {
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    })} RON`;

  const syncNavbarCartTotal = (navContainer) => {
    try {
      const cart = JSON.parse(localStorage.getItem("overclock_cart") || "[]");
      const total = cart.reduce(
        (sum, item) => sum + Number(item.price_ron || 0) * (item.qty || 1),
        0
      );
      const cartLabel = navContainer.querySelector(
        'a[href="/html/cart.html"] span.text-dark'
      );
      if (cartLabel) {
        const nextText = formatRon(total);
        if (cartLabel.textContent !== nextText) {
          cartLabel.textContent = nextText;
        }
      }
    } catch {
      // ignore storage errors
    }
  };
  function initNavbarDropdowns() {
    const navContainer = document.getElementById("navbar-placeholder");
    if (!navContainer) return;

    const toggles = navContainer.querySelectorAll('[data-bs-toggle="dropdown"], .dropdown-toggle');
    toggles.forEach((toggle) => {
      if (toggle.dataset.ddBound === "1") return;
      toggle.dataset.ddBound = "1";

      const parentDropdown = toggle.closest(".dropdown");
      const menu = parentDropdown ? parentDropdown.querySelector(".dropdown-menu") : null;
      if (!parentDropdown || !menu) return;

      const instance =
        window.bootstrap && window.bootstrap.Dropdown
          ? window.bootstrap.Dropdown.getOrCreateInstance(toggle)
          : null;

      let closeTimer = null;

      const openMenu = () => {
        clearTimeout(closeTimer);
        if (instance) instance.show();
        menu.classList.add("show");
        menu.style.visibility = "visible";
        menu.style.opacity = "1";
        menu.style.transform = "rotateX(0deg)";
        menu.style.pointerEvents = "auto";
      };

      const scheduleClose = () => {
        clearTimeout(closeTimer);
        closeTimer = setTimeout(() => {
          if (instance) instance.hide();
          menu.classList.remove("show");
          menu.style.visibility = "";
          menu.style.opacity = "";
          menu.style.transform = "";
        }, 220);
      };

      parentDropdown.addEventListener("mouseenter", () => {
        if (window.innerWidth >= 992) openMenu();
      });
      parentDropdown.addEventListener("mouseleave", () => {
        if (window.innerWidth >= 992) scheduleClose();
      });
      menu.addEventListener("mouseenter", () => {
        if (window.innerWidth >= 992) openMenu();
      });
      menu.addEventListener("mouseleave", () => {
        if (window.innerWidth >= 992) scheduleClose();
      });
    });
  }
  const loadFragment = (placeholderId, filePath, callback) => {
    const container = document.getElementById(placeholderId);
    if (!container) return;

    fetch(filePath)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.text();
      })
      .then((html) => {
        container.innerHTML = html;
        if (typeof callback === "function") callback(container);
        if (typeof WOW === "function") new WOW().init();
      })
      .catch((err) => console.error(`Eroare la încărcarea ${filePath}:`, err));
  };

  loadFragment("navbar-placeholder", "/html/navbar.html", (navContainer) => {
    const currentPage = window.location.pathname.split("/").pop() || "/index.html";
    navContainer.querySelectorAll(".navbar-nav .nav-link").forEach((link) => {
      link.classList.remove("active");
      if (link.getAttribute("href") === currentPage) {
        link.classList.add("active");
      }
    });
    syncNavbarCartTotal(navContainer);
    initNavbarDropdowns();
  });

  loadFragment("footer-placeholder", "/html/footer.html");
});
