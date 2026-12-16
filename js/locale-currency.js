(() => {
  "use strict";

  const PREFS_KEY = "overclock_prefs_v1";
  const EUR_RATE = 5.35;

  const originalTextMap = new WeakMap();
  const originalPlaceholderMap = new WeakMap();

  // Chei normalizate (lowercase, spații multiple reduse la 1 spațiu)
  const RAW_TRANSLATIONS = [
    // Topbar & Dropdowns
    ["AI Configurator", "Configurator AI"],
    ["IT Service & Diagnostics", "Service IT & Diagnosticare"],
    ["Contact", "Contact"],
    ["Tech Support:", "Suport Tehnic:"],
    ["My Account", "Contul Meu"],
    ["Guest Enthusiast", "Vizitator"],
    ["Sign in to sync your account", "Autentifică-te pentru sincronizare"],
    ["Sign In", "Autentificare"],
    ["Create Account", "Creează Cont"],
    ["Saved AI Builds", "Configurații AI Salvate"],
    ["My Cart", "Coșul Meu"],
    ["Service Tickets", "Tichete Service"],
    ["Account Settings", "Setări Cont"],
    ["Order History", "Istoric Comenzi"],
    ["Sign Out", "Deconectare"],

    // Main Navbar & Search
    ["All Categories", "Toate Categoriile"],
    ["Home", "Acasă"],
    ["Hardware Catalog", "Catalog Hardware"],
    ["AI PC Configurator", "Configurator PC AI"],
    ["Services & Store", "Servicii & Magazin"],
    ["Top Configurations", "Configurații de Top"],
    ["Shopping Cart", "Coș de Cumpărături"],
    ["Checkout", "Finalizare Comandă"],
    ["IT Repair & Diagnostics", "Reparații & Diagnosticare IT"],
    ["Graphics Cards & CPUs", "Plăci Video & Procesoare"],
    ["Motherboards & Memory", "Plăci de Bază & Memorii"],
    ["Custom Gaming & Workstations", "Sisteme Gaming & Workstation"],
    ["NVMe SSDs & Power Supplies", "SSD-uri NVMe & Surse"],
    ["Cooling, Cases & Peripherals", "Răcire, Carcase & Periferice"],
    ["GPUs & CPUs", "Plăci Video & Procesoare"],
    ["Motherboards & RAM", "Plăci de Bază & RAM"],
    ["Custom Gaming PCs", "PC-uri Custom Gaming"],
    ["Storage & PSUs", "Stocare & Surse"],
    ["IT Diagnostics & Repair", "Diagnosticare & Reparații IT"],

    // Carousel & Featured Banner (index.html)
    ["Custom Gaming & Workstation Rigs Built to Spec", "Sisteme Gaming & Workstation Construite la Comandă"],
    ["Over 98% verified part compatibility, matched to your budget in under 5 seconds.", "Peste 98% compatibilitate verificată, adaptată bugetului tău în sub 5 secunde."],
    ["Build Your PC", "Configurează PC-ul"],
    ["On Selected GPU, CPU & DDR5 Bundles", "La Pachete Selectate GPU, CPU & DDR5"],
    ["Benchmarked and stress-tested at our Theodor Pallady service lab in Bucharest.", "Testate în laboratorul nostru din Theodor Pallady, București."],
    ["Browse Hardware", "Explorează Catalogul"],
    ["Benchmarked Rig", "Sistem Testat"],
    ["Pre-Tested Gaming PC", "PC Gaming Pre-Testat"],
    ["Add To Cart", "Adaugă în Coș"],

    // Services Strip (index.html & shop.html)
    ["30-Day Returns", "Retur 30 de Zile"],
    ["Easy exchange on sealed parts", "Schimb rapid pentru piese sigilate"],
    ["Full refund on unopened parts", "Rambursare integrală la piese desigilate"],
    ["Fast Delivery", "Livrare Rapidă"],
    ["24-48h courier across Romania", "Curier 24-48h în toată România"],
    ["24–48h Dispatch", "Expediere 24–48h"],
    ["Free shipping over 700 RON", "Transport gratuit peste 700 RON"],
    ["IT Diagnostics", "Diagnosticare IT"],
    ["Hardware repair & thermal care", "Reparații hardware & mentenanță termică"],
    ["4h Stress Test", "Test Stres 4h"],
    ["OCCT & thermal validation", "Validare OCCT & temperaturi"],
    ["AI Compatibility", "Compatibilitate AI"],
    ["98%+ verified part matching", "Potrivire piese verificată 98%+"],
    ["24-Month Warranty", "Garanție 24 Luni"],
    ["Full coverage on custom rigs", "Acoperire completă pe sisteme custom"],
    ["36-Mo Warranty", "Garanție 36 Luni"],
    ["Direct manufacturer RMA", "RMA direct la producător"],
    ["Showroom Pickup", "Ridicare Showroom"],
    ["Theodor Pallady, Sector 3", "Theodor Pallady, Sector 3"],
    ["Anti-Static Pack", "Ambalaj Antistatic"],
    ["Foam-braced GPU transit", "Protecție GPU la transport"],
    ["BIOS Updated", "BIOS Actualizat"],
    ["Flashed before shipping", "Actualizat înainte de livrare"],

    // Products Offer & Promo Banners (index.html)
    ["Cable management, BIOS tuning & stress test", "Cable management, optimizare BIOS & test de stres"],
    ["Custom PC Assembly", "Asamblare PC Custom"],
    ["Build", "Asamblare"],
    ["Deep cleaning, repasting & fault diagnostics", "Curățare completă, schimb pastă & diagnosticare"],
    ["IT Service & Upgrades", "Service IT & Upgrade-uri"],
    ["Off", "Reducere"],
    ["Smart Build Engine", "Motor Inteligent Configurare"],
    ["PC Configurator", "Configurator PC"],
    ["Instant compatibility check in under 5 seconds.", "Verificare instantă a compatibilității în sub 5 secunde."],
    ["Instant compatibility check in under 5s", "Verificare compatibilitate în sub 5s"],
    ["Start Build", "Începe Configurarea"],
    ["Upgrade Deals", "Oferte Upgrade"],
    ["Up To 25% Off", "Până la 25% Reducere"],
    ["Cooling & Cases", "Răcire & Carcase"],
    ["High-airflow chassis & liquid coolers in stock.", "Carcase high-airflow și răciri pe lichid în stoc."],
    ["High-airflow chassis & liquid coolers in stock", "Carcase high-airflow și răciri pe lichid în stoc"],
    ["Shop Components", "Vezi Componentele"],

    // Catalog Section & Tabs (index.html)
    ["Hardware & Builds", "Hardware & Sisteme"],
    ["Reset Filter", "Resetează Filtrul"],
    ["All Hardware", "Toate Piesele"],
    ["New Arrivals", "Noutăți"],
    ["Staff Picks", "Recomandări"],
    ["Top Sellers", "Cele Mai Vândute"],
    ["Loading hardware catalog from OverClock Store API...", "Se încarcă catalogul hardware din baza de date..."],

    // AI PC Configurator (index.html)
    ["Logica AI Compatibility Engine", "Motor Compatibilitate Logica AI"],
    ["Smart PC Configurator", "Configurator PC Inteligent"],
    ["Select your budget, workload, and socket platform to generate a verified 7-part build directly from our SQL Server inventory.", "Alege bugetul, utilizarea și platforma pentru a genera o configurație verificată din 7 componente direct din stoc."],
    ["98%+ Socket & RAM Match", "Potrivire Socket & RAM 98%+"],
    ["Budget (RON)", "Buget (RON)"],
    ["Workload", "Utilizare"],
    ["Gaming (GPU Priority)", "Gaming (Prioritate Placă Video)"],
    ["Workstation (CPU/RAM Priority)", "Workstation (Prioritate CPU/RAM)"],
    ["Platform Socket", "Platformă Socket"],
    ["Build PC", "Generează PC"],

    // Product List & Bestsellers (index.html)
    ["Component Catalog", "Catalog Componente"],
    ["In-Stock Parts & Systems", "Piese & Sisteme în Stoc"],
    ["Bestseller Hardware", "Hardware Bestseller"],
    ["Components and pre-tested custom systems requested most often by gamers, content creators, and local studios.", "Componente și sisteme custom pre-testate, cel mai des alese de gameri și creatori de conținut."],

    // Categorii API (din dbo.categories)
    ["Graphics Cards", "Plăci Video"],
    ["Processors", "Procesoare"],
    ["Motherboards", "Plăci de Bază"],
    ["Memory (RAM)", "Memorii (RAM)"],
    ["Internal Storage", "Stocare Internă"],
    ["Power Supplies", "Surse de Alimentare"],
    ["CPU Coolers", "Coolere Procesor"],
    ["PC Cases", "Carcase PC"],
    ["Monitors", "Monitoare"],
    ["Keyboards", "Tastaturi"],
    ["Mice", "Mouse-uri"],
    ["Headphones", "Căști"],

    // Shop, Product, Cart & Account
    ["View Details", "Vezi Detalii"],
    ["Browse Parts", "Vezi Componente"],
    ["View Full Catalog", "Vezi Tot Catalogul"],
    ["Request Build", "Solicită Asamblare"],
    ["Clear Cart", "Golește Coșul"],
    ["Proceed Checkout", "Continuă spre Plată"],
    ["Place Order", "Plasează Comanda"],
    ["Component Categories", "Categorii Componente"],
    ["Max Budget (RON)", "Buget Maxim"],
    ["Benchmarked Picks", "Recomandări Testate"],
    ["OverClock Member Sign In", "Autentificare Membru OverClock"],
    ["Create OverClock Account", "Creare Cont OverClock"],
    ["My Account & Lab Portal", "Contul Meu & Portal Lab"],
    ["Account Dashboard", "Panou Cont"],
    ["Email Address", "Adresă Email"],
    ["Password", "Parolă"],
    ["Keep me signed in", "Ține-mă autentificat"],
    ["New here? Create account", "Cont nou? Înregistrează-te"],
    ["Full Name", "Nume Complet"],
    ["Phone", "Telefon"],
    ["City", "Oraș"],
    ["Default Delivery Address", "Adresă Implicită de Livrare"],
    ["Delivery Address", "Adresă de Livrare"],
    ["Save to SQL Server", "Salvează în Baza de Date"],
    ["Submit Service Ticket", "Trimite Tichet Service"],
    ["New AI Build", "Configurație AI Nouă"],
  ];

  const RO_DICT = new Map(
    RAW_TRANSLATIONS.map(([en, ro]) => [normalizeKey(en), ro])
  );

  const PLACEHOLDER_DICT = new Map([
    [
      "Search GPUs, CPUs, motherboards, or custom builds...",
      "Caută plăci video, procesoare, plăci de bază sau sisteme...",
    ],
    [
      "Search hardware (e.g. RTX, Ryzen, B650)...",
      "Caută componente (ex: RTX, Ryzen, B650)...",
    ],
  ]);

  function normalizeKey(str) {
    return str.replace(/\s+/g, " ").trim().toLowerCase();
  }

  function getPrefs() {
    try {
      return {
        currency: "RON",
        lang: "English",
        ...JSON.parse(localStorage.getItem(PREFS_KEY) || "{}"),
      };
    } catch {
      return { currency: "RON", lang: "English" };
    }
  }

  function savePrefs(partial) {
    const next = { ...getPrefs(), ...partial };
    localStorage.setItem(PREFS_KEY, JSON.stringify(next));
    applyPreferences();
  }

  function parseRonAmount(rawNumber) {
    const cleaned = rawNumber.trim();
    const hasComma = cleaned.includes(",");
    const hasDot = cleaned.includes(".");

    if (hasComma && hasDot) {
      // Ex: 13.547,91 (RO) vs 13,547.91 (EN)
      if (cleaned.lastIndexOf(",") > cleaned.lastIndexOf(".")) {
        return parseFloat(cleaned.replace(/\./g, "").replace(",", "."));
      }
      return parseFloat(cleaned.replace(/,/g, ""));
    }

    if (hasComma) {
      const parts = cleaned.split(",");
      // Ex: 8,490 sau 1,200 (separator de mii în engleză)
      if (parts.length === 2 && parts[1].length === 3 && parts[0].length <= 3) {
        return parseFloat(cleaned.replace(/,/g, ""));
      }
      return parseFloat(cleaned.replace(",", "."));
    }

    if (hasDot) {
      const parts = cleaned.split(".");
      // Ex: 8.490 (separator de mii în română)
      if (parts.length === 2 && parts[1].length === 3 && parts[0].length <= 3) {
        return parseFloat(cleaned.replace(/\./g, ""));
      }
      return parseFloat(cleaned);
    }

    return parseFloat(cleaned);
  }

  function convertPricesInText(text, currency) {
    if (currency !== "EUR") return text;
    return text.replace(
      /(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*RON\b/gi,
      (match, numStr) => {
        const ronValue = parseRonAmount(numStr);
        if (!Number.isFinite(ronValue)) return match;
        const eurValue = ronValue / EUR_RATE;
        return `${eurValue.toLocaleString("ro-RO", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        })} EUR`;
      }
    );
  }

  function translateSegment(text, lang) {
    if (lang !== "Romana") return text;
    const match = text.match(/^(\s*)(.*?)(\s*)$/);
    if (!match) return text;
    const [, lead, core, trail] = match;

    // 1. Potrivire exactă (case-insensitive + whitespace normalizat)
    const exact = RO_DICT.get(normalizeKey(core));
    if (exact) return `${lead}${exact}${trail}`;

    // 2. Expresii dinamice cu sume (ex. "Save 450 RON", "Save Up To 1,200 RON")
    let dynamic = core;
    if (/^Save Up To\b/i.test(dynamic)) {
      dynamic = dynamic.replace(/^Save Up To\b/i, "Economisești Până La");
      return `${lead}${dynamic}${trail}`;
    }
    if (/^Save\b/i.test(dynamic)) {
      dynamic = dynamic.replace(/^Save\b/i, "Economisești");
      return `${lead}${dynamic}${trail}`;
    }

    return text;
  }

  function transformTextNode(node, prefs) {
    const parent = node.parentElement;
    if (!parent) return;
    const tag = parent.tagName;
    if (tag === "SCRIPT" || tag === "STYLE" || tag === "CODE" || tag === "TEXTAREA") {
      return;
    }

    const currentVal = node.nodeValue || "";
    if (!currentVal.trim()) return;

    if (!originalTextMap.has(node)) {
      originalTextMap.set(node, currentVal);
    } else {
      const savedBase = originalTextMap.get(node);
      if (/\bRON\b/i.test(currentVal) && currentVal !== savedBase) {
        originalTextMap.set(node, currentVal);
      }
    }

    const baseText = originalTextMap.get(node);
    const afterLang = translateSegment(baseText, prefs.lang);
    const finalOutput = convertPricesInText(afterLang, prefs.currency);

    if (node.nodeValue !== finalOutput) {
      node.nodeValue = finalOutput;
    }
  }

  function transformPlaceholders(root, lang) {
    root.querySelectorAll("input[placeholder], textarea[placeholder]").forEach((el) => {
      if (!originalPlaceholderMap.has(el)) {
        originalPlaceholderMap.set(el, el.getAttribute("placeholder") || "");
      }
      const basePh = originalPlaceholderMap.get(el);
      const nextPh =
        lang === "Romana" ? PLACEHOLDER_DICT.get(basePh) || basePh : basePh;
      if (el.getAttribute("placeholder") !== nextPh) {
        el.setAttribute("placeholder", nextPh);
      }
    });
  }

  let isApplying = false;

  function applyPreferences(root = document.body) {
    if (!root || isApplying) return;
    isApplying = true;

    try {
      const prefs = getPrefs();

      const curLabel = document.getElementById("oc-currency-label");
      const langLabel = document.getElementById("oc-lang-label");
      if (curLabel) curLabel.textContent = prefs.currency;
      if (langLabel) {
        langLabel.textContent = prefs.lang === "Romana" ? "Română" : "English";
      }

      document.documentElement.lang = prefs.lang === "Romana" ? "ro" : "en";

      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let currentNode = walker.nextNode();
      while (currentNode) {
        transformTextNode(currentNode, prefs);
        currentNode = walker.nextNode();
      }

      transformPlaceholders(root, prefs.lang);
    } finally {
      isApplying = false;
    }
  }

  function bindEvents() {
    document.addEventListener("click", (e) => {
      const curItem = e.target.closest("[data-currency]");
      if (curItem) {
        e.preventDefault();
        savePrefs({ currency: curItem.dataset.currency });
        return;
      }

      const langItem = e.target.closest("[data-lang]");
      if (langItem) {
        e.preventDefault();
        savePrefs({ lang: langItem.dataset.lang });
      }
    });

    const observer = new MutationObserver((mutations) => {
      if (isApplying) return;
      const prefs = getPrefs();
      if (prefs.currency === "RON" && prefs.lang === "English") return;

      for (const m of mutations) {
        m.addedNodes.forEach((added) => {
          if (added.nodeType === Node.ELEMENT_NODE) {
            applyPreferences(added);
          } else if (added.nodeType === Node.TEXT_NODE) {
            transformTextNode(added, prefs);
          }
        });
      }
    });

    observer.observe(document.body, {
      childList: true,
      subtree: true,
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    applyPreferences();
    setTimeout(() => applyPreferences(), 150);
  });
})();