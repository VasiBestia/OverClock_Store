"""
Fetch real product photos from the web for OverClock_Store_DB (dbo.products).

Usage:
    pip install -U ddgs primp requests sqlalchemy pyodbc pillow
    python database/fetch_product_images.py
    python database/fetch_product_images.py --category video_card
    python database/fetch_product_images.py --limit 200 --delay 1.5
"""

from __future__ import annotations

import argparse
import logging
import time
from io import BytesIO
from pathlib import Path
from typing import Final
from urllib.parse import quote_plus

import pyodbc
import requests
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger: Final[logging.Logger] = logging.getLogger(__name__)

SERVER_NAME: Final[str] = r"Vasi_Device\SQLEXPRESS02"
DATABASE_NAME: Final[str] = "OverClock_Store_DB"
IMAGES_DIR: Final[Path] = Path("img/products")

HTTP_HEADERS: Final[dict[str, str]] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Referer": "https://www.bing.com/",
}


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
    return create_engine(f"mssql+pyodbc:///?odbc_connect={quote_plus(raw_odbc)}", pool_pre_ping=True)


def search_image_urls(query: str, max_results: int = 8, retries: int = 3) -> tuple[list[str], bool]:
    """Returnează (lista_url, search_ok). search_ok=False indică eroare de rețea/rate-limit."""
    try:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException
    except ImportError as exc:
        raise RuntimeError("Lipsește pachetul 'ddgs'. Rulează: pip install -U ddgs") from exc

    for attempt in range(1, retries + 1):
        try:
            with DDGS(timeout=15) as ddgs:
                raw_results = list(ddgs.images(query, max_results=max_results))
            urls = [
                str(item["image"])
                for item in raw_results
                if item.get("image") and str(item["image"]).startswith(("http://", "https://"))
            ]
            return urls, True
        except DDGSException as exc:
            logger.warning(
                "Eroare DDGS (%d/%d) pentru '%s': %s",
                attempt,
                retries,
                query,
                exc,
            )
            time.sleep(2.0 * attempt)
        except Exception as exc:
            logger.warning("Eroare căutare pentru '%s': %s", query, exc)
            return [], False

    return [], False


def download_and_save_image(session: requests.Session, url: str, dest: Path) -> bool:
    try:
        resp = session.get(url, headers=HTTP_HEADERS, timeout=(6, 10))
        resp.raise_for_status()
        if len(resp.content) < 2048:
            return False

        with Image.open(BytesIO(resp.content)) as raw_img:
            img = raw_img.convert("RGB")
            img.thumbnail((640, 480))
            dest.parent.mkdir(parents=True, exist_ok=True)
            img.save(dest, format="JPEG", quality=88, optimize=True)
        return True
    except Exception:
        return False


def update_product_image(engine: Engine, pid: int, local_rel: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE dbo.products SET image_url = :img WHERE product_id = :pid"),
            {"img": local_rel, "pid": pid},
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Populează dbo.products.image_url cu poze reale.")
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Număr maxim de produse (implicit: toate produsele fără imagine)",
    )
    parser.add_argument("--category", type=str, default=None, help="Filtru categorie (ex: video_card)")
    parser.add_argument("--delay", type=float, default=1.3, help="Pauză între cereri (secunde)")
    args = parser.parse_args()

    engine = build_engine()
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    clauses = [
        "p.is_active = 1",
        "(p.image_url IS NULL OR p.image_url LIKE 'img/product-%' OR p.image_url LIKE 'img/categories/%')",
    ]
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
            c.display_name AS category_name
        FROM dbo.products p
        INNER JOIN dbo.categories c ON p.category_id = c.category_id
        WHERE {" AND ".join(clauses)}
        ORDER BY p.price_ron DESC, p.product_id ASC
    """)

    with engine.connect() as conn:
        rows = conn.execute(select_sql, params).mappings().all()

    total = len(rows)
    logger.info("Total produse de actualizat în baza de date: %d", total)
    if total == 0:
        return

    updated = 0
    consecutive_search_errors = 0

    with requests.Session() as session:
        for idx, row in enumerate(rows, start=1):
            pid = int(row["product_id"])
            name = str(row["name"])
            cat_name = str(row["category_name"])
            local_rel = f"img/products/{pid}.jpg"
            local_path = Path(local_rel)

            if local_path.exists() and local_path.stat().st_size >= 2048:
                update_product_image(engine, pid, local_rel)
                updated += 1
                logger.info("[%d/%d] [%d] Reutilizat local: %s", idx, total, pid, local_rel)
                continue

            query = f"{name} {cat_name} product photo"
            candidate_urls, search_ok = search_image_urls(query, max_results=8)

            if not search_ok:
                consecutive_search_errors += 1
                if consecutive_search_errors >= 5:
                    logger.warning("5 erori consecutive de căutare — pauză 30s pentru resetare rate-limit...")
                    time.sleep(30.0)
                    consecutive_search_errors = 0
                continue

            consecutive_search_errors = 0

            if not candidate_urls:
                logger.warning("[%d/%d] [%d] Nicio imagine găsită: %s", idx, total, pid, name)
                time.sleep(args.delay)
                continue

            saved = any(download_and_save_image(session, url, local_path) for url in candidate_urls)

            if saved:
                update_product_image(engine, pid, local_rel)
                updated += 1
                logger.info("[%d/%d] [%d] Salvat: %s -> %s", idx, total, pid, name, local_rel)
            else:
                logger.warning("[%d/%d] [%d] Descărcare eșuată din %d surse: %s", idx, total, pid, len(candidate_urls), name)

            time.sleep(args.delay)

    logger.info("Finalizat! Actualizate %d / %d produse.", updated, total)


if __name__ == "__main__":
    main()