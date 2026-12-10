"""
Actualizează dbo.products.price_ron (și price_usd) cu prețul median real
din oferte RO + internaționale (USD/EUR/GBP convertite în RON) pentru
produsele active din OverClock_Store_DB.

Utilizare:
    python database/fetch_real_prices_ro.py
    python database/fetch_real_prices_ro.py --limit 50 --delay 1.3
    python database/fetch_real_prices_ro.py --category motherboard
"""

from __future__ import annotations

import argparse
import logging
import re
import statistics
import time
from typing import Final
from urllib.parse import quote_plus

import pyodbc
import requests
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger: Final[logging.Logger] = logging.getLogger(__name__)

SERVER_NAME: Final[str] = r"Vasi_Device\SQLEXPRESS02"
DATABASE_NAME: Final[str] = "OverClock_Store_DB"

# Plaje realiste de preț în RON pe categorie (după conversia în RON)
CATEGORY_BOUNDS_RON: Final[dict[str, tuple[float, float]]] = {
    "cpu": (180.0, 4800.0),
    "processor": (180.0, 4800.0),
    "motherboard": (220.0, 4200.0),
    "video_card": (350.0, 14500.0),
    "gpu": (350.0, 14500.0),
    "memory": (70.0, 2800.0),
    "ram": (70.0, 2800.0),
    "internal_hard_drive": (80.0, 4500.0),
    "internal_storage": (80.0, 4500.0),
    "external_hard_drive": (90.0, 3500.0),
    "power_supply": (130.0, 2600.0),
    "cases": (120.0, 2500.0),
    "case": (120.0, 2500.0),
    "cpu_cooler": (60.0, 1800.0),
    "case_fan": (25.0, 650.0),
    "monitor": (320.0, 8500.0),
    "ups": (250.0, 7500.0),
    "keyboard": (60.0, 1600.0),
    "mouse": (45.0, 1100.0),
    "headphones": (60.0, 2200.0),
}
DEFAULT_BOUNDS_RON: Final[tuple[float, float]] = (50.0, 12000.0)

# Formate RO: "1.299,99 lei", "1 299 RON", "849.00 Lei"
RON_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?<!\d)(\d{1,3}(?:[.\s]\d{3})+|\d{2,5})(?:[,.](\d{2}))?\s*(?:lei|ron)\b",
    re.IGNORECASE,
)

# Formate internaționale prefixate: "$249.99", "US $199", "€189,50", "£159.00"
INTL_PREFIX_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:US\s*)?([\$€£])\s*(\d{1,3}(?:,\d{3})+|\d{2,4})(?:\.(\d{2}))?(?!\d)",
    re.IGNORECASE,
)

# Formate internaționale sufixate: "249.99 USD", "189,50 EUR", "159.00 GBP"
INTL_SUFFIX_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+|\d{2,4})(?:[.,](\d{2}))?\s*(USD|EUR|GBP)\b",
    re.IGNORECASE,
)


def fetch_fx_rates_to_ron() -> dict[str, float]:
    """Obține cursurile live către RON (cu fallback pe valori de siguranță)."""
    fallback = {"RON": 1.0, "USD": 4.65, "EUR": 4.98, "GBP": 5.95}
    try:
        resp = requests.get(
            "https://api.frankfurter.app/latest?from=EUR&to=RON,USD,GBP",
            timeout=6,
        )
        resp.raise_for_status()
        rates = resp.json().get("rates", {})
        eur_ron = float(rates["RON"])
        eur_usd = float(rates["USD"])
        eur_gbp = float(rates["GBP"])
        live = {
            "RON": 1.0,
            "EUR": round(eur_ron, 4),
            "USD": round(eur_ron / eur_usd, 4),
            "GBP": round(eur_ron / eur_gbp, 4),
        }
        logger.info("Cursuri valutare live încărcate: %s", live)
        return live
    except Exception:
        logger.info("Folosesc cursurile valutare implicite: %s", fallback)
        return fallback


def resolve_odbc_driver() -> str:
    installed = [d for d in pyodbc.drivers() if "SQL Server" in d]
    for preferred in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"):
        if preferred in installed:
            return preferred
    if installed:
        return installed[-1]
    raise RuntimeError("Driverul ODBC pentru SQL Server lipsește.")


def build_engine() -> Engine:
    driver = resolve_odbc_driver()
    raw_odbc = (
        f"DRIVER={{{driver}}};"
        f"SERVER={SERVER_NAME};"
        f"DATABASE={DATABASE_NAME};"
        "Trusted_Connection=yes;"
        "TrustServerCertificate=yes;"
    )
    return create_engine(
        f"mssql+pyodbc:///?odbc_connect={quote_plus(raw_odbc)}",
        pool_pre_ping=True,
    )


def _normalize_number(int_raw: str, dec_raw: str | None) -> float | None:
    cleaned_int = re.sub(r"[.,\s]", "", int_raw)
    dec = dec_raw or "00"
    try:
        return float(f"{cleaned_int}.{dec}")
    except ValueError:
        return None


def parse_ron_prices(text_blob: str, min_ron: float, max_ron: float) -> list[float]:
    extracted: list[float] = []
    for match in RON_PATTERN.finditer(text_blob):
        val = _normalize_number(match.group(1), match.group(2))
        if val is not None and min_ron <= val <= max_ron:
            extracted.append(val)
    return extracted


def parse_intl_prices_as_ron(
    text_blob: str,
    fx_rates: dict[str, float],
    min_ron: float,
    max_ron: float,
) -> list[float]:
    symbol_map = {"$": "USD", "€": "EUR", "£": "GBP"}
    extracted: list[float] = []

    for match in INTL_PREFIX_PATTERN.finditer(text_blob):
        curr = symbol_map.get(match.group(1), "USD")
        val = _normalize_number(match.group(2), match.group(3))
        if val is not None:
            ron_val = round(val * fx_rates[curr], 2)
            if min_ron <= ron_val <= max_ron:
                extracted.append(ron_val)

    for match in INTL_SUFFIX_PATTERN.finditer(text_blob):
        val = _normalize_number(match.group(1), match.group(2))
        curr = match.group(3).upper()
        if val is not None and curr in fx_rates:
            ron_val = round(val * fx_rates[curr], 2)
            if min_ron <= ron_val <= max_ron:
                extracted.append(ron_val)

    return extracted


def _run_ddgs_text(query: str, region: str, max_results: int = 10, retries: int = 3) -> tuple[list[dict[str, object]], bool]:
    try:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException
    except ImportError as exc:
        raise RuntimeError("Lipsește pachetul 'ddgs'. Rulează: pip install -U ddgs") from exc

    for attempt in range(1, retries + 1):
        try:
            with DDGS(timeout=15) as ddgs:
                results = list(ddgs.text(query, region=region, max_results=max_results))
            return results, True
        except DDGSException as exc:
            logger.warning("Eroare DDGS (%d/%d) pentru '%s': %s", attempt, retries, query, exc)
            time.sleep(2.0 * attempt)
        except Exception as exc:
            logger.warning("Eroare căutare pentru '%s': %s", query, exc)
            return [], False

    return [], False


def search_hybrid_market_prices(
    product_name: str,
    category_slug: str,
    fx_rates: dict[str, float],
    delay: float,
) -> tuple[list[float], str, bool]:
    """
    Caută mai întâi în RO (lei/RON), apoi internațional (USD/EUR/GBP -> RON)
    dacă ofertele locale sunt insuficiente (< 2).
    Returnează (lista_preturi_ron, sursa_eticheta, search_ok).
    """
    min_ron, max_ron = CATEGORY_BOUNDS_RON.get(category_slug.lower(), DEFAULT_BOUNDS_RON)

    # 1. Căutare România
    ro_results, ok_ro = _run_ddgs_text(f'"{product_name}" pret lei', region="ro-ro", max_results=10)
    if not ok_ro:
        return [], "ERR", False

    ro_prices: list[float] = []
    for item in ro_results:
        blob = f"{item.get('title', '')} {item.get('body', '')}"
        ro_prices.extend(parse_ron_prices(blob, min_ron, max_ron))
        # Uneori magazinele/comparatoarele afișează și EUR pe paginile RO
        ro_prices.extend(parse_intl_prices_as_ron(blob, fx_rates, min_ron, max_ron))

    if len(ro_prices) >= 2:
        return ro_prices, "RO", True

    # 2. Fallback: Căutare internațională (Amazon / Newegg / PCPartPicker / Idealo etc.)
    time.sleep(max(0.6, delay * 0.6))
    intl_results, ok_intl = _run_ddgs_text(f'"{product_name}" price buy', region="us-en", max_results=10)
    if not ok_intl:
        return ro_prices, "RO-partial", True

    intl_prices: list[float] = []
    for item in intl_results:
        blob = f"{item.get('title', '')} {item.get('body', '')}"
        intl_prices.extend(parse_intl_prices_as_ron(blob, fx_rates, min_ron, max_ron))

    combined = ro_prices + intl_prices
    if ro_prices and intl_prices:
        source_tag = "RO+INTL"
    elif intl_prices:
        source_tag = "INTL->RON"
    else:
        source_tag = "RO"

    return combined, source_tag, True


def compute_robust_median_price(prices: list[float]) -> float | None:
    if not prices:
        return None
    cleaned = sorted(prices)
    if len(cleaned) >= 4:
        cleaned = cleaned[1:-1]
    return round(float(statistics.median(cleaned)), 2)


def update_product_price(engine: Engine, pid: int, new_ron: float, usd_rate: float) -> None:
    new_usd = round(new_ron / usd_rate, 2)
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE dbo.products
                SET price_ron = :ron,
                    price_usd = :usd
                WHERE product_id = :pid
            """),
            {"ron": new_ron, "usd": new_usd, "pid": pid},
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Populează dbo.products cu prețuri reale RO + INTL convertite în RON.")
    parser.add_argument("--limit", type=int, default=None, help="Număr maxim de produse de procesat")
    parser.add_argument("--category", type=str, default=None, help="Filtru slug categorie (ex: cpu, motherboard)")
    parser.add_argument("--delay", type=float, default=1.3, help="Pauză între cereri (secunde)")
    args = parser.parse_args()

    fx_rates = fetch_fx_rates_to_ron()
    engine = build_engine()

    clauses = ["p.is_active = 1"]
    params: dict[str, object] = {}
    if args.category:
        clauses.append("c.slug = :category")
        params["category"] = args.category.strip().lower()

    top_clause = "TOP (:limit)" if args.limit is not None else ""
    if args.limit is not None:
        params["limit"] = args.limit

    select_sql = text(f"""
        SELECT {top_clause}
            p.product_id,
            p.name,
            p.price_ron AS old_ron,
            c.slug AS category_slug
        FROM dbo.products p
        INNER JOIN dbo.categories c ON p.category_id = c.category_id
        WHERE {" AND ".join(clauses)}
        ORDER BY p.price_ron DESC, p.product_id ASC
    """)

    with engine.connect() as conn:
        rows = conn.execute(select_sql, params).mappings().all()

    total = len(rows)
    logger.info("Produse active de verificat (RO + INTL -> RON): %d", total)
    if total == 0:
        return

    updated = 0
    consecutive_errors = 0

    for idx, row in enumerate(rows, start=1):
        pid = int(row["product_id"])
        name = str(row["name"])
        old_ron = float(row["old_ron"] or 0.0)
        cat_slug = str(row["category_slug"])

        prices, source_tag, search_ok = search_hybrid_market_prices(name, cat_slug, fx_rates, args.delay)

        if not search_ok:
            consecutive_errors += 1
            if consecutive_errors >= 5:
                logger.warning("5 erori consecutive — pauză 30s pentru resetare rate-limit...")
                time.sleep(30.0)
                consecutive_errors = 0
            continue

        consecutive_errors = 0
        median_ron = compute_robust_median_price(prices)

        if median_ron is None:
            logger.info("[%d/%d] [%d] Niciun preț găsit (RO/INTL) pentru '%s' (păstrat: %.2f RON)", idx, total, pid, name, old_ron)
            time.sleep(args.delay)
            continue

        update_product_price(engine, pid, median_ron, fx_rates["USD"])
        updated += 1
        logger.info(
            "[%d/%d] [%d] [%s] %s | Vechi: %.2f RON -> Nou (mediană din %d oferte): %.2f RON",
            idx,
            total,
            pid,
            source_tag,
            name,
            old_ron,
            len(prices),
            median_ron,
        )
        time.sleep(args.delay)

    logger.info("Finalizat! Actualizate %d / %d produse cu prețuri reale în RON.", updated, total)


if __name__ == "__main__":
    main()