# ⚡ OverClock Store

![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![SQL Server](https://img.shields.io/badge/SQL_Server-CC2927?style=for-the-badge&logo=microsoftsqlserver&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap_5-7952B3?style=for-the-badge&logo=bootstrap&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)

Un magazin online de componente PC construit cu **FastAPI**, **SQL Server** și un frontend interactiv pe baza de HTML/CSS/JS. Pe lângă navigarea clasică prin catalog, poți căuta piese în limbaj natural (direct în română), genera configurații PC pe buget și gestiona comenzi, conturi de client sau tichete de service.

## 📋 Despre proiect

Ideea de la care am pornit a fost simplă: un utilizator să nu fie nevoit să piardă timp prin zeci de filtre tehnice ca să găsească o placă video sau un procesor potrivit. Scrii ce cauți într-o propoziție normală, iar backend-ul transformă cererea în filtre exacte peste baza de date SQL Server.

### Funcționalități principale
* **Căutare inteligentă (`/api/ai/search`):** Înțelege cereri în română și engleză (categorie, marcă, nuclee, VRAM, generație DDR, capacitate stocare, putere sursă, buget în RON).
* **Configurator PC (`/api/configure-pc`):** Propune automat o listă de componente compatibile pe socket și buget, adaptată pentru *gaming* sau *workstation*.
* **Catalog și paginare (`/api/products`):** Filtrare după categorie, căutare text, preț maxim și sortare (preț, noutate, popularitate).
* **Conturi și comenzi:**
    * Înregistrare și autentificare (`POST /api/auth/register`, `POST /api/auth/login`) cu parole hash-uite PBKDF2-SHA256.
    * Plasare comenzi (`POST /api/orders`) cu actualizare automată a stocului în SQL Server.
    * Salvare configurații și programări de service (`saved_builds`, `service_tickets`).
* **Interfață completă:** Pagini dedicate pentru magazin, detalii produs, bestseller, comparație/wishlist, coș, checkout, cont și contact.

---

## 🖥️ Pagini & Module Frontend

Aplicația are o interfață multi-pagină responsive (Bootstrap 5), cu navbar și footer reutilizabile (`navbar.html`, `footer.html`), conectată la API-ul FastAPI.

### Pagini principale
| Pagină | Ce face |
| :--- | :--- |
| `index.html` | Pagina principală cu carusel, produse populare, acces rapid la configurator și căutare AI |
| `shop.html` | Catalog complet cu filtre pe categorie, preț maxim, sortare și paginare |
| `single.html` | Pagina de detalii produs cu recomandări și adăugare în coș / wishlist / comparație |
| `bestseller.html` | Produsele cele mai apreciate și ofertele evidențiate |
| `cart.html` | Coșul de cumpărături cu actualizare cantități și calcul subtotal |
| `cheackout.html` | Finalizarea comenzii (livrare prin curier sau ridicare personală) |
| `account.html` | Profil client, istoric comenzi, configurații PC salvate și tichete de service |
| `login.html` / `register.html` | Autentificare și creare cont nou |
| `contact.html` | Formular de contact și informații pentru service IT |
| `404.html` | Pagina de eroare pentru rute inexistente |

### Module JavaScript (`js/`)
| Fișier | Rol |
| :--- | :--- |
| `store-api.js` | Comunicarea cu API-ul pentru catalog, produse și coș |
| `ai-search.js` | Interfața de căutare în limbaj natural (`/api/ai/search`) |
| `logica_ai.js` | Logica din interfață pentru configuratorul de PC |
| `account.js` | Autentificare, profil, comenzi, build-uri salvate și tichete |
| `compare-wishlist.js` | Compararea produselor și lista de favorite (wishlist) |
| `single-recommendations.js` | Recomandări de produse pe pagina de produs |
| `locale-currency.js` | Formatarea și afișarea monedei și a textelor locale |
| `pieces.js` / `main.js` | Inițializarea componentelor UI, navigare, carusele și interacțiuni |

---

## 🗄️ Structură & Bază de date

Proiectul folosește o bază de date **SQL Server** (`OverClock_Store_DB`) și o structură clară de fișiere între backend, frontend și scripturile SQL.

### Structura proiectului
| Fișier / Folder | Rol |
| :--- | :--- |
| `Logica_AI.py` | API-ul principal FastAPI (produse, categorii, configurator PC, comenzi, autentificare) |
| `ai_search_router.py` | Router modular pentru căutarea în limbaj natural (`/api/ai/*`) cu validare și rate limiting |
| `database/` | Scripturi SQL pentru creare și curățare tabele (`Creare_Tabele_Legaturi.sql`, `Curatare_Tabele.sql`) |
| `pc-part-dataset/` | Setul de date CSV sursă pentru componentele hardware |
| `js/` | Logica frontend (`store-api.js`, `ai-search.js`, `account.js`, `compare-wishlist.js`, `locale-currency.js`, `main.js`) |
| `css/`, `scss/`, `lib/` | Stiluri Bootstrap 5 personalizate și librării UI |
| `img/`, `sprites/` | Imagini produse, bannere și asset-uri vizuale |
| `*.html` | Paginile site-ului (`index`, `shop`, `single`, `cart`, `cheackout`, `account`, `login`, `register`, `bestseller`, `contact`, `404`) |

### Tabele principale SQL Server
| Tabel | Rol |
| :--- | :--- |
| `dbo.products` | Catalogul activ cu prețuri în RON, stoc, imagine și legătura către tabelul sursă |
| `dbo.categories` | Categoriile de componente (`cpu`, `video_card`, `memory`, `motherboard`, `power_supply`, `cases`, etc.) |
| `dbo.customers` | Datele clienților și hash-ul parolei |
| `dbo.orders` / `dbo.order_items` | Comenzile plasate și produsele din fiecare comandă |
| `dbo.saved_builds` | Configurațiile PC salvate de utilizatori |
| `dbo.service_tickets` | Tichetele de service și diagnostic |

---

## 🚀 Cum se rulează

### Cerințe
* Python 3.10+
* Microsoft SQL Server (cu ODBC Driver 17 sau 18)
* Pachete Python: `fastapi`, `uvicorn`, `sqlalchemy`, `pyodbc`, `pydantic`

### 1. Pregătirea bazei de date
Rulează scripturile din folderul `database/` în SQL Server pentru a crea baza de date `OverClock_Store_DB` și tabelele necesare. La pornirea API-ului, funcția `ensure_auth_schema()` adaugă automat (idempotent) tabelele pentru conturi, build-uri salvate și tichete de service.

### 2. Configurare conexiune
Verifică în `Logica_AI.py` constantele pentru instanța ta SQL Server:
```python
SERVER_NAME = r"Vasi_Device\SQLEXPRESS02"
DATABASE_NAME = "OverClock_Store_DB"
```

### 3. Pornirea aplicației
Din rădăcina proiectului, pornește serverul FastAPI (care servește atât API-ul, cât și fișierele HTML/CSS/JS):
```bash
uvicorn Logica_AI:app --reload
```

După pornire, deschide browserul la:
```plaintext
http://127.0.0.1:8000/
```

---

### 🎮 Exemplu de căutare AI
```plaintext
Cerere utilizator (POST /api/ai/search):
> "Vreau o placa video NVIDIA cu minimum 12 GB VRAM sub 2500 lei"

Criterii extrase automat:
  intent:        component_search
  category:      gpu
  brand:         NVIDIA (preferred)
  min_memory_gb: 12
  budget_max:    2500 RON (strict: <)

Rezultat:
  Până la 8 produse potrivite din SQL Server, cu explicații pentru fiecare potrivire.
```

---

### 🧠 Detalii tehnice
* **Integrare modulară (`ai_search_router.py`):** Router-ul AI este conectat în `Logica_AI.py` prin `create_ai_router(engine, resolve_product_image)` și montat **înaintea** directorului static `/` ca rutele `/api/ai/*` să nu fie interceptate de fișierele statice.
* **Normalizare și garduri de validare:** Textul este curățat de diacritice și verificat înainte de interogare; negațiile, intervalele ambigue sau monedele străine nu generează rezultate greșite și întorc un mesaj clar de clarificare.
* **Protecție și limite:** Rate limiting în memorie per IP (`12 req/min` pe căutarea AI, `90 req/min` pe listare produse), limită de 4 KiB pe body și header-e de securitate (`Cache-Control: no-store`, `X-Content-Type-Options: nosniff`).
* **Imagini rezolvate inteligent:** Dacă un produs nu are o imagine dedicată în baza de date, funcția `resolve_product_image` atribuie automat un SVG specific categoriei din `img/categories/`.

---

### Realizat pentru proiectul **OverClock Store** · UPB 2026
*Șablonul vizual de bază derivă din [Electro Bootstrap](https://themewagon.com/themes/electro-bootstrap/) (HTML Codex / ThemeWagon, licență MIT).*
