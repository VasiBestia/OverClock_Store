document.addEventListener("DOMContentLoaded", () => {
  const footerContainer = document.getElementById("footer-placeholder");
  if (!footerContainer) return;

  fetch("footer.html")
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.text();
    })
    .then((html) => {
      footerContainer.innerHTML = html;
      if (typeof WOW === "function") {
        new WOW().init();
      }
    })
    .catch((err) => console.error("Nu s-a putut încărca footer.html:", err));
});

document.addEventListener("DOMContentLoaded", () => {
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
  });

  loadFragment("footer-placeholder", "footer.html");
});