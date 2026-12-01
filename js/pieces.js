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
        'a[href="cart.html"] span.text-dark'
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

  loadFragment("navbar-placeholder", "navbar.html", (navContainer) => {
    const currentPage = window.location.pathname.split("/").pop() || "index.html";
    navContainer.querySelectorAll(".navbar-nav .nav-link").forEach((link) => {
      link.classList.remove("active");
      if (link.getAttribute("href") === currentPage) {
        link.classList.add("active");
      }
    });
    syncNavbarCartTotal(navContainer);
  });

  loadFragment("footer-placeholder", "footer.html");
});
