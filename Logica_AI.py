from contextlib import asynccontextmanager
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import secrets
from typing import AsyncIterator, Final, Literal
from urllib.parse import quote_plus

import pyodbc
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from ai_search_router import create_ai_router
from dataclasses import dataclass
import re
from types import MappingProxyType

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger: Final[logging.Logger] = logging.getLogger(__name__)

SERVER_NAME: Final[str] = r"Vasi_Device\SQLEXPRESS02"
DATABASE_NAME: Final[str] = "OverClock_Store_DB"
AUTH_SECRET: Final[str] = os.getenv(
    "OVERCLOCK_AUTH_SECRET", "overclock-store-local-dev-secret-2026"
)


def resolve_odbc_driver() -> str:
    installed = [d for d in pyodbc.drivers() if "SQL Server" in d]
    preferred_drivers = (
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
    )
    for preferred in preferred_drivers:
        if preferred in installed:
            return preferred
    if installed:
        return installed[-1]
    raise RuntimeError(
        "Driverul ODBC pentru SQL Server lipsește."
    )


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


engine: Final[Engine] = build_engine()


def ensure_auth_schema() -> None:
    """Extinde idempotent schema SQL Server pentru autentificare,
    builds și tickete.
    """
    ddl_statements = (
        """
        IF COL_LENGTH('dbo.customers', 'password_hash') IS NULL
            ALTER TABLE dbo.customers
            ADD password_hash NVARCHAR(256) NULL;
        """,
        """
        IF COL_LENGTH('dbo.customers', 'created_at') IS NULL
            ALTER TABLE dbo.customers
            ADD created_at DATETIME2 NOT NULL
            DEFAULT SYSDATETIME();
        """,
        """
        IF COL_LENGTH('dbo.orders', 'created_at') IS NULL
            ALTER TABLE dbo.orders
            ADD created_at DATETIME2 NOT NULL
            DEFAULT SYSDATETIME();
        """,
        """
        IF OBJECT_ID('dbo.saved_builds', 'U') IS NULL
        BEGIN
            CREATE TABLE dbo.saved_builds (
                build_id INT IDENTITY(1,1) PRIMARY KEY,
                customer_id INT NOT NULL
                    FOREIGN KEY REFERENCES dbo.customers(customer_id),
                build_name NVARCHAR(120) NOT NULL,
                socket_code NVARCHAR(32) NOT NULL,
                use_case NVARCHAR(32) NOT NULL DEFAULT 'gaming',
                total_price_ron DECIMAL(12, 2) NOT NULL,
                components_json NVARCHAR(MAX) NOT NULL,
                created_at DATETIME2 NOT NULL
                    DEFAULT SYSDATETIME()
            );
        END
        """,
        """
        IF OBJECT_ID('dbo.service_tickets', 'U') IS NULL
        BEGIN
            CREATE TABLE dbo.service_tickets (
                ticket_id INT IDENTITY(1,1) PRIMARY KEY,
                customer_id INT NOT NULL
                    FOREIGN KEY REFERENCES dbo.customers(customer_id),
                service_type NVARCHAR(120) NOT NULL,
                notes NVARCHAR(500) NOT NULL,
                status NVARCHAR(32) NOT NULL DEFAULT 'Scheduled',
                created_at DATETIME2 NOT NULL
                    DEFAULT SYSDATETIME()
            );
        END
        """,
    )
    try:
        with engine.begin() as conn:
            for stmt in ddl_statements:
                conn.execute(text(stmt))
        logger.info(
            "Schema SQL Server verificată pentru conturi, builds și tickete."
        )
    except SQLAlchemyError as err:
        logger.error(
            "Eroare la inițializarea schemei SQL Server: %s",
            err,
        )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    ensure_auth_schema()
    yield


app = FastAPI(
    title="OverClock Store API",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR: Final[Path] = Path(__file__).resolve().parent


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        120_000,
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split("$", 1)
    candidate_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        120_000,
    ).hex()
    return hmac.compare_digest(candidate_digest, expected_digest)


def issue_session_token(customer_id: int, email: str) -> str:
    payload = f"{customer_id}:{email.lower()}".encode("utf-8")
    sig = hmac.new(
        AUTH_SECRET.encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()
    return f"{customer_id}.{sig}"


class ProductOut(BaseModel):
    product_id: int
    name: str
    category_slug: str
    category_name: str
    price_ron: float
    old_price_ron: float
    stock_qty: int
    image_url: str


class BuildRequest(BaseModel):
    budget_ron: float = Field(ge=2500, le=60000)
    use_case: Literal["gaming", "workstation"] = "gaming"
    preferred_socket: str | None = Field(default="AM5")


class BuildComponent(BaseModel):
    role: str
    product_id: int
    name: str
    price_ron: float
    image_url: str
    meta: str


class BuildResponse(BaseModel):
    socket: str
    total_price_ron: float
    remaining_budget_ron: float
    components: list[BuildComponent]


class OrderItemIn(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=50)


class OrderCreateIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=120)
    phone: str = Field(min_length=6, max_length=30)
    city: str = Field(min_length=2, max_length=80)
    address_line: str = Field(min_length=4, max_length=250)
    shipping_method: Literal["courier", "pickup"] = "courier"
    items: list[OrderItemIn] = Field(min_length=1)


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    phone: str = Field(default="", max_length=30)
    city: str = Field(default="Bucharest", max_length=80)
    address_line: str = Field(default="", max_length=250)


class LoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(default="", max_length=30)
    city: str = Field(default="Bucharest", max_length=80)
    address_line: str = Field(default="", max_length=250)


class SavedBuildIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    build_name: str = Field(min_length=2, max_length=120)
    socket_code: str = Field(min_length=2, max_length=32)
    use_case: str = Field(default="gaming", max_length=32)
    total_price_ron: float = Field(ge=0)
    components: list[dict[str, object]] = Field(default_factory=list)


class ServiceTicketIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    service_type: str = Field(min_length=3, max_length=120)
    notes: str = Field(min_length=3, max_length=500)


CATEGORY_IMAGES: Final[dict[str, str]] = {
    "video_card": "img/categories/gpu.svg",
    "cpu": "img/categories/cpu.svg",
    "motherboard": "img/categories/motherboard.svg",
    "memory": "img/categories/ram.svg",
    "internal_hard_drive": "img/categories/ssd.svg",
    "external_hard_drive": "img/categories/ssd.svg",
    "optical_drive": "img/categories/ssd.svg",
    "power_supply": "img/categories/psu.svg",
    "ups": "img/categories/ups.svg",
    "cpu_cooler": "img/categories/cooler.svg",
    "case_fan": "img/categories/cooler.svg",
    "fan_controller": "img/categories/cooler.svg",
    "thermal_paste": "img/categories/cooler.svg",
    "cases": "img/categories/case.svg",
    "case_accessory": "img/categories/case.svg",
    "monitor": "img/categories/monitor.svg",
    "os": "img/categories/monitor.svg",
    "keyboard": "img/categories/keyboard.svg",
    "mouse": "img/categories/mouse.svg",
    "headphones": "img/categories/headphones.svg",
    "speakers": "img/categories/headphones.svg",
    "webcam": "img/categories/headphones.svg",
    "sound_card": "img/categories/headphones.svg",
    "wired_network_card": "img/categories/network.svg",
    "wireless_network_card": "img/categories/network.svg",
}


def resolve_product_image(slug: str, db_image: str | None) -> str:
    img = (db_image or "").strip()
    is_placeholder = not img or img.startswith("img/product-")
    if not is_placeholder:
        if img.startswith(("http://", "https://", "data:", "/")):
            return img
        return f"/{img}"
    fallback = CATEGORY_IMAGES.get(slug, "img/categories/case.svg")
    return fallback if fallback.startswith("/") else f"/{fallback}"


app.include_router(create_ai_router(engine, resolve_product_image))


def map_product_row(row: object) -> ProductOut:
    data = dict(row)
    data["image_url"] = resolve_product_image(
        str(data.get("category_slug", "")),
        str(data.get("image_url", "")),
    )
    return ProductOut(**data)


@app.get("/api/categories")
def list_categories() -> list[dict[str, object]]:
    query = text("""
        SELECT c.category_id, c.slug,
               c.display_name, c.default_image,
               COUNT(p.product_id) AS product_count
        FROM dbo.categories c
        INNER JOIN dbo.products p ON c.category_id = p.category_id
        WHERE p.is_active = 1
        GROUP BY c.category_id, c.slug, c.display_name, c.default_image
        ORDER BY product_count DESC
    """)
    with engine.connect() as conn:
        rows = conn.execute(query).mappings().all()
    results = []
    for r in rows:
        item = dict(r)
        item["default_image"] = resolve_product_image(
            str(item.get("slug", "")),
            str(item.get("default_image", "")),
        )
        results.append(item)
    return results


SORT_CLAUSES: Final[dict[str, str]] = {
    "price_desc": "p.price_ron DESC, p.product_id ASC",
    "price_asc": "p.price_ron ASC, p.product_id ASC",
    "newest": "p.product_id DESC",
    "popular": (
        "(p.product_id % 11) ASC, p.price_ron DESC, p.product_id ASC"
    ),
}


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/products", response_model=list[ProductOut])
def list_products(
    response: Response,
    category: str | None = Query(default=None),
    search: str | None = Query(default=None, min_length=2),
    max_price: float | None = Query(default=None, gt=0),
    sort: Literal["price_desc", "price_asc", "newest", "popular"] = Query(
        default="price_desc"
    ),
    offset: int = Query(default=0, ge=0, le=50000),
    limit: int = Query(default=9, ge=1, le=60),
) -> list[ProductOut]:
    clauses = ["p.is_active = 1"]
    params: dict[str, object] = {"offset": offset, "limit": limit}

    if category:
        clauses.append("c.slug = :category")
        params["category"] = category.strip().lower()
    if search:
        clauses.append("p.name LIKE :search")
        params["search"] = f"%{search.strip()}%"
    if max_price is not None:
        clauses.append("p.price_ron <= :max_price")
        params["max_price"] = max_price

    where_sql = " AND ".join(clauses)
    order_clause = SORT_CLAUSES[sort]

    count_query = text(f"""
        SELECT COUNT(*)
        FROM dbo.products p
        INNER JOIN dbo.categories c
            ON p.category_id = c.category_id
        WHERE {where_sql}
    """)

    query = text(f"""
        SELECT
            p.product_id,
            p.name,
            c.slug AS category_slug,
            c.display_name AS category_name,
            CAST(p.price_ron AS FLOAT) AS price_ron,
            CAST(
                ROUND(p.price_ron * 1.12, 2) AS FLOAT
            ) AS old_price_ron,
            p.stock_qty,
            p.image_url
        FROM dbo.products p
        INNER JOIN dbo.categories c
            ON p.category_id = c.category_id
        WHERE {where_sql}
        ORDER BY {order_clause}
        OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY
    """)

    try:
        with engine.connect() as conn:
            total_count = conn.execute(
                count_query,
                params,
            ).scalar_one()
            rows = conn.execute(query, params).mappings().all()
        response.headers["X-Total-Count"] = str(total_count)
        return [map_product_row(r) for r in rows]
    except SQLAlchemyError as err:
        logger.error(
            "Eroare interogare produse: %s",
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare la citirea produselor.",
        ) from err


@app.get("/api/products/{product_id}", response_model=ProductOut)
def get_product(product_id: int) -> ProductOut:
    query = text("""
        SELECT
            p.product_id,
            p.name,
            c.slug AS category_slug,
            c.display_name AS category_name,
            CAST(p.price_ron AS FLOAT) AS price_ron,
            CAST(
                ROUND(p.price_ron * 1.12, 2) AS FLOAT
            ) AS old_price_ron,
            p.stock_qty,
            p.image_url
        FROM dbo.products p
        INNER JOIN dbo.categories c
            ON p.category_id = c.category_id
        WHERE p.is_active = 1
          AND p.product_id = :pid
    """)
    try:
        with engine.connect() as conn:
            row = conn.execute(query, {"pid": product_id}).mappings().first()
    except SQLAlchemyError as err:
        logger.error(
            "Eroare citire produs %s: %s",
            product_id,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare la citirea produsului.",
        ) from err

    if not row:
        raise HTTPException(
            status_code=404,
            detail="Produsul nu a fost găsit.",
        )
    return map_product_row(row)


@app.post("/api/configure-pc", response_model=BuildResponse)
def configure_pc(payload: BuildRequest) -> BuildResponse:
    weights: dict[str, float] = (
        {
            "gpu": 0.38,
            "cpu": 0.22,
            "mb": 0.13,
            "ram": 0.08,
            "ssd": 0.07,
            "psu": 0.06,
            "case": 0.06,
        }
        if payload.use_case == "gaming"
        else {
            "gpu": 0.26,
            "cpu": 0.32,
            "mb": 0.14,
            "ram": 0.10,
            "ssd": 0.07,
            "psu": 0.06,
            "case": 0.05,
        }
    )
    socket_code = (payload.preferred_socket or "AM5").upper()
    ram_gen = (
        "DDR4"
        if socket_code in {"AM4", "LGA1200", "LGA1151"}
        else "DDR5"
    )

    try:
        with engine.connect() as conn:
            cpu_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name,
                           CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, s.socket_id, s.socket_code,
                           CONCAT(
                               c.core_count,
                               ' Cores | ',
                               c.tdp,
                               'W TDP'
                           ) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.cpu c
                        ON p.source_table = 'cpu'
                       AND p.source_row_id = c.id
                    INNER JOIN dbo.sockets s
                        ON c.socket_id = s.socket_id
                    WHERE p.is_active = 1
                      AND s.socket_code = :sc
                      AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {
                        "sc": socket_code,
                        "max_p": payload.budget_ron * weights["cpu"],
                    },
                )
                .mappings()
                .first()
            )

            if not cpu_row:
                raise HTTPException(
                    status_code=404,
                    detail=f"Nu există procesor pe {socket_code} în acest buget.",
                )

            mb_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name,
                           CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url,
                           m.form_factor_id,
                           ff.code AS ff_code
                    FROM dbo.products p
                    INNER JOIN dbo.motherboard m
                        ON p.source_table = 'motherboard'
                       AND p.source_row_id = m.id
                    INNER JOIN dbo.form_factors ff
                        ON m.form_factor_id = ff.form_factor_id
                    WHERE p.is_active = 1
                      AND m.socket_id = :sid
                      AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {
                        "sid": cpu_row["socket_id"],
                        "max_p": payload.budget_ron * weights["mb"],
                    },
                )
                .mappings()
                .first()
            )

            if not mb_row:
                raise HTTPException(
                    status_code=404,
                    detail="Nu s-a găsit placă de bază compatibilă.",
                )

            gpu_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name,
                           CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url,
                           CONCAT(
                               v.chipset,
                               ' | ',
                               v.memory,
                               'GB VRAM'
                           ) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.video_card v
                        ON p.source_table = 'video_card'
                       AND p.source_row_id = v.id
                    WHERE p.is_active = 1
                      AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {"max_p": payload.budget_ron * weights["gpu"]},
                )
                .mappings()
                .first()
            )

            ram_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name,
                           CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url,
                           CONCAT(:rg, ' | ', m.modules) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.memory m
                        ON p.source_table = 'memory'
                       AND p.source_row_id = m.id
                    WHERE p.is_active = 1
                      AND p.name LIKE :rg_like
                      AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {
                        "rg": ram_gen,
                        "rg_like": f"%{ram_gen}%",
                        "max_p": payload.budget_ron * weights["ram"],
                    },
                )
                .mappings()
                .first()
            )

            ssd_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name,
                           CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url,
                           CONCAT(
                               d.capacity,
                               'GB | ',
                               d.interface
                           ) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.internal_hard_drive d
                        ON p.source_table = 'internal_hard_drive'
                       AND p.source_row_id = d.id
                    WHERE p.is_active = 1
                      AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {"max_p": payload.budget_ron * weights["ssd"]},
                )
                .mappings()
                .first()
            )

            psu_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name,
                           CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url,
                           CONCAT(
                               ps.wattage,
                               'W | ',
                               ps.efficiency
                           ) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.power_supply ps
                        ON p.source_table = 'power_supply'
                       AND p.source_row_id = ps.id
                    WHERE p.is_active = 1
                      AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {"max_p": payload.budget_ron * weights["psu"]},
                )
                .mappings()
                .first()
            )

            case_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name,
                           CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url,
                           CAST(cs.type AS NVARCHAR(60)) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.cases cs
                        ON p.source_table = 'cases'
                       AND p.source_row_id = cs.id
                    WHERE p.is_active = 1
                      AND cs.form_factor_id = :ffid
                      AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {
                        "ffid": mb_row["form_factor_id"],
                        "max_p": payload.budget_ron * weights["case"],
                    },
                )
                .mappings()
                .first()
            )

    except SQLAlchemyError as err:
        logger.error(
            "Eroare configurator PC: %s",
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la generarea configurației.",
        ) from err

    selected: list[BuildComponent] = []
    candidates = [
        (
            "Processor",
            "cpu",
            cpu_row,
            cpu_row["meta"] if cpu_row else "",
        ),
        (
            "Motherboard",
            "motherboard",
            mb_row,
            f"{socket_code} | {mb_row['ff_code']}" if mb_row else "",
        ),
        (
            "Graphics Card",
            "video_card",
            gpu_row,
            gpu_row["meta"] if gpu_row else "",
        ),
        (
            "Memory (RAM)",
            "memory",
            ram_row,
            ram_row["meta"] if ram_row else "",
        ),
        (
            "Storage",
            "internal_hard_drive",
            ssd_row,
            ssd_row["meta"] if ssd_row else "",
        ),
        (
            "Power Supply",
            "power_supply",
            psu_row,
            psu_row["meta"] if psu_row else "",
        ),
        (
            "PC Case",
            "cases",
            case_row,
            case_row["meta"] if case_row else "",
        ),
    ]

    for role, slug, row, meta_text in candidates:
        if row:
            selected.append(
                BuildComponent(
                    role=role,
                    product_id=row["product_id"],
                    name=row["name"],
                    price_ron=row["price_ron"],
                    image_url=resolve_product_image(slug, row["image_url"]),
                    meta=meta_text,
                )
            )

    total = round(sum(c.price_ron for c in selected), 2)
    return BuildResponse(
        socket=socket_code,
        total_price_ron=total,
        remaining_budget_ron=round(payload.budget_ron - total, 2),
        components=selected,
    )


@app.post("/api/orders")
def create_order(payload: OrderCreateIn) -> dict[str, object]:
    try:
        with engine.begin() as conn:
            resolved_items: list[dict[str, object]] = []
            subtotal = 0.0

            for item in payload.items:
                prod = (
                    conn.execute(
                        text("""
                        SELECT product_id, name,
                               CAST(price_ron AS FLOAT) AS price_ron,
                               stock_qty
                        FROM dbo.products
                        WHERE is_active = 1 AND product_id = :pid
                    """),
                        {"pid": item.product_id},
                    )
                    .mappings()
                    .first()
                )

                if not prod:
                    raise HTTPException(
                        status_code=404,
                        detail=(
                            f"Produsul #{item.product_id} nu mai este "
                            "disponibil."
                        ),
                    )
                if int(prod["stock_qty"]) < item.quantity:
                    detail = (
                        f"Stoc insuficient pentru '{prod['name']}' "
                        f"(disponibil: {prod['stock_qty']})."
                    )
                    raise HTTPException(status_code=400, detail=detail)

                unit_price = float(prod["price_ron"])
                subtotal += unit_price * item.quantity
                resolved_items.append(
                    {
                        "product_id": item.product_id,
                        "quantity": item.quantity,
                        "unit_price": unit_price,
                    }
                )

            shipping_ron = (
                0.0
                if (payload.shipping_method == "pickup" or subtotal >= 700.0)
                else 25.0
            )
            total_ron = round(subtotal + shipping_ron, 2)

            existing_cust = (
                conn.execute(
                    text(
                        "SELECT TOP 1 customer_id FROM dbo.customers "
                        "WHERE email = :email"
                    ),
                    {"email": payload.email.strip()},
                )
                .mappings()
                .first()
            )

            if existing_cust:
                customer_id = int(existing_cust["customer_id"])
                conn.execute(
                    text("""
                        UPDATE dbo.customers
                        SET full_name = :fn,
                            phone = :ph,
                            city = :city,
                            address_line = :addr
                        WHERE customer_id = :cid
                    """),
                    {
                        "fn": payload.full_name.strip(),
                        "ph": payload.phone.strip(),
                        "city": payload.city.strip(),
                        "addr": payload.address_line.strip(),
                        "cid": customer_id,
                    },
                )
            else:
                customer_id = int(
                    conn.execute(
                        text("""
                            INSERT INTO dbo.customers (
                                full_name, email, phone, city, address_line
                            )
                            OUTPUT INSERTED.customer_id
                            VALUES (:fn, :email, :ph, :city, :addr)
                        """),
                        {
                            "fn": payload.full_name.strip(),
                            "email": payload.email.strip(),
                            "ph": payload.phone.strip(),
                            "city": payload.city.strip(),
                            "addr": payload.address_line.strip(),
                        },
                    ).scalar_one()
                )

            order_id = int(
                conn.execute(
                    text("""
                        INSERT INTO dbo.orders (customer_id, order_status, total_ron)
                        OUTPUT INSERTED.order_id
                        VALUES (:cid, 'pending', :total)
                    """),
                    {"cid": customer_id, "total": total_ron},
                ).scalar_one()
            )

            for ri in resolved_items:
                conn.execute(
                    text("""
                        INSERT INTO dbo.order_items (
                            order_id, product_id, quantity, unit_price_ron
                        )
                        VALUES (:oid, :pid, :qty, :price)
                    """),
                    {
                        "oid": order_id,
                        "pid": ri["product_id"],
                        "qty": ri["quantity"],
                        "price": ri["unit_price"],
                    },
                )
                conn.execute(
                    text(
                        "UPDATE dbo.products "
                        "SET stock_qty = stock_qty - :qty "
                        "WHERE product_id = :pid"
                    ),
                    {"qty": ri["quantity"], "pid": ri["product_id"]},
                )

        return {
            "order_id": order_id,
            "total_ron": total_ron,
            "status": "pending",
        }
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error(
            "Eroare salvare comandă: %s",
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la plasarea comenzii.",
        ) from err


# =========================================================
# AUTH & ACCOUNT ENDPOINTS (dbo.customers, saved_builds, service_tickets)
# =========================================================


@app.post("/api/auth/register")
def register_account(payload: RegisterIn) -> dict[str, object]:
    email_clean = payload.email.strip().lower()
    pwd_hash = hash_password(payload.password)

    try:
        with engine.begin() as conn:
            existing = (
                conn.execute(
                    text("""
                        SELECT TOP 1 customer_id, password_hash
                        FROM dbo.customers
                        WHERE LOWER(email) = :email
                    """),
                    {"email": email_clean},
                )
                .mappings()
                .first()
            )

            if existing and existing["password_hash"]:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Există deja un cont activ cu această adresă "
                        "de email."
                    ),
                )

            if existing:
                # Client existent din comenzi guest: activăm parola și păstrăm
                # istoricul comenzilor.
                customer_id = int(existing["customer_id"])
                conn.execute(
                    text("""
                        UPDATE dbo.customers
                        SET full_name = :fn,
                            phone = :ph,
                            city = :city,
                            address_line = :addr,
                            password_hash = :phash
                        WHERE customer_id = :cid
                    """),
                    {
                        "fn": payload.full_name.strip(),
                        "ph": payload.phone.strip(),
                        "city": payload.city.strip() or "Bucharest",
                        "addr": payload.address_line.strip(),
                        "phash": pwd_hash,
                        "cid": customer_id,
                    },
                )
            else:
                customer_id = int(
                    conn.execute(
                        text("""
                            INSERT INTO dbo.customers (
                                full_name, email, phone, city,
                                address_line, password_hash
                            )
                            OUTPUT INSERTED.customer_id
                            VALUES (:fn, :email, :ph, :city, :addr, :phash)
                        """),
                        {
                            "fn": payload.full_name.strip(),
                            "email": email_clean,
                            "ph": payload.phone.strip(),
                            "city": payload.city.strip() or "Bucharest",
                            "addr": payload.address_line.strip(),
                            "phash": pwd_hash,
                        },
                    ).scalar_one()
                )

        return {
            "customer_id": customer_id,
            "full_name": payload.full_name.strip(),
            "email": email_clean,
            "phone": payload.phone.strip(),
            "city": payload.city.strip() or "Bucharest",
            "address_line": payload.address_line.strip(),
            "token": issue_session_token(customer_id, email_clean),
        }
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error(
            "Eroare înregistrare cont %s: %s",
            email_clean,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la crearea contului.",
        ) from err


@app.post("/api/auth/login")
def login_account(payload: LoginIn) -> dict[str, object]:
    email_clean = payload.email.strip().lower()
    try:
        with engine.connect() as conn:
            row = (
                conn.execute(
                    text("""
                        SELECT TOP 1 customer_id, full_name, email, phone,
                               city, address_line, password_hash
                        FROM dbo.customers
                        WHERE LOWER(email) = :email
                    """),
                    {"email": email_clean},
                )
                .mappings()
                .first()
            )
    except SQLAlchemyError as err:
        logger.error(
            "Eroare autentificare %s: %s",
            email_clean,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la autentificare.",
        ) from err

    if (
        not row
        or not row["password_hash"]
        or not verify_password(
            payload.password,
            str(row["password_hash"]),
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Email sau parolă incorectă.",
        )

    customer_id = int(row["customer_id"])
    return {
        "customer_id": customer_id,
        "full_name": row["full_name"] or "",
        "email": row["email"] or email_clean,
        "phone": row["phone"] or "",
        "city": row["city"] or "Bucharest",
        "address_line": row["address_line"] or "",
        "token": issue_session_token(customer_id, email_clean),
    }


@app.get("/api/account/dashboard")
def get_account_dashboard(
    email: str = Query(..., min_length=5, max_length=120)
) -> dict[str, object]:
    email_clean = email.strip().lower()
    try:
        with engine.connect() as conn:
            cust = (
                conn.execute(
                    text("""
                        SELECT TOP 1 customer_id, full_name, email,
                               phone, city, address_line
                        FROM dbo.customers
                        WHERE LOWER(email) = :email
                    """),
                    {"email": email_clean},
                )
                .mappings()
                .first()
            )

            if not cust:
                raise HTTPException(
                    status_code=404,
                    detail="Contul nu a fost găsit.",
                )

            cid = int(cust["customer_id"])

            orders_rows = (
                conn.execute(
                    text("""
                        SELECT o.order_id, o.order_status,
                               CAST(o.total_ron AS FLOAT) AS total_ron,
                               CONVERT(VARCHAR(10), o.created_at, 23)
                                   AS created_date,
                               STRING_AGG(
                                   CONCAT(oi.quantity, 'x ', p.name),
                                   ' • '
                               ) AS items_summary
                        FROM dbo.orders o
                        LEFT JOIN dbo.order_items oi ON o.order_id = oi.order_id
                        LEFT JOIN dbo.products p
                            ON oi.product_id = p.product_id
                        WHERE o.customer_id = :cid
                        GROUP BY o.order_id, o.order_status,
                                 o.total_ron, o.created_at
                        ORDER BY o.order_id DESC
                    """),
                    {"cid": cid},
                )
                .mappings()
                .all()
            )

            builds_rows = (
                conn.execute(
                    text("""
                        SELECT build_id, build_name, socket_code, use_case,
                               CAST(total_price_ron AS FLOAT)
                                   AS total_price_ron,
                               components_json,
                               CONVERT(VARCHAR(10), created_at, 23)
                                   AS created_date
                        FROM dbo.saved_builds
                        WHERE customer_id = :cid
                        ORDER BY build_id DESC
                    """),
                    {"cid": cid},
                )
                .mappings()
                .all()
            )

            tickets_rows = (
                conn.execute(
                    text("""
                        SELECT ticket_id, service_type, notes, status,
                               CONVERT(VARCHAR(10), created_at, 23)
                                   AS created_date
                        FROM dbo.service_tickets
                        WHERE customer_id = :cid
                        ORDER BY ticket_id DESC
                    """),
                    {"cid": cid},
                )
                .mappings()
                .all()
            )

        parsed_builds = []
        for b in builds_rows:
            item = dict(b)
            try:
                raw_components = item.pop("components_json", "[]")
                item["components"] = json.loads(str(raw_components))
            except json.JSONDecodeError:
                item["components"] = []
            parsed_builds.append(item)

        return {
            "profile": dict(cust),
            "orders": [dict(o) for o in orders_rows],
            "builds": parsed_builds,
            "tickets": [dict(t) for t in tickets_rows],
        }
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error(
            "Eroare citire dashboard cont %s: %s",
            email_clean,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la încărcarea datelor contului.",
        ) from err


@app.put("/api/account/profile")
def update_account_profile(payload: ProfileUpdateIn) -> dict[str, object]:
    email_clean = payload.email.strip().lower()
    try:
        with engine.begin() as conn:
            updated = conn.execute(
                text("""
                    UPDATE dbo.customers
                    SET full_name = :fn,
                        phone = :ph,
                        city = :city,
                        address_line = :addr
                    WHERE LOWER(email) = :email
                """),
                {
                    "fn": payload.full_name.strip(),
                    "ph": payload.phone.strip(),
                    "city": payload.city.strip(),
                    "addr": payload.address_line.strip(),
                    "email": email_clean,
                },
            )
            if updated.rowcount == 0:
                raise HTTPException(
                    status_code=404,
                    detail="Contul nu a fost găsit.",
                )
        return {"status": "updated"}
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error(
            "Eroare actualizare profil %s: %s",
            email_clean,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la salvarea profilului.",
        ) from err


@app.post("/api/account/builds")
def save_account_build(payload: SavedBuildIn) -> dict[str, object]:
    email_clean = payload.email.strip().lower()
    try:
        with engine.begin() as conn:
            cust = (
                conn.execute(
                    text(
                        "SELECT TOP 1 customer_id FROM dbo.customers WHERE LOWER(email) = :email"
                    ),
                    {"email": email_clean},
                )
                .mappings()
                .first()
            )
            if not cust:
                raise HTTPException(
                    status_code=404,
                    detail="Contul nu a fost găsit.",
                )

            build_id = int(
                conn.execute(
                    text("""
                        INSERT INTO dbo.saved_builds (
                            customer_id, build_name, socket_code,
                            use_case, total_price_ron, components_json
                        )
                        OUTPUT INSERTED.build_id
                        VALUES (:cid, :bname, :sc, :uc, :total, :cjson)
                    """),
                    {
                        "cid": int(cust["customer_id"]),
                        "bname": payload.build_name.strip(),
                        "sc": payload.socket_code.strip().upper(),
                        "uc": payload.use_case.strip(),
                        "total": round(payload.total_price_ron, 2),
                        "cjson": json.dumps(
                            payload.components,
                            ensure_ascii=False,
                        ),
                    },
                ).scalar_one()
            )
        return {"build_id": build_id, "status": "saved"}
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error(
            "Eroare salvare build pentru %s: %s",
            email_clean,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la salvarea configurației.",
        ) from err


@app.post("/api/account/tickets")
def create_service_ticket(payload: ServiceTicketIn) -> dict[str, object]:
    email_clean = payload.email.strip().lower()
    try:
        with engine.begin() as conn:
            cust = (
                conn.execute(
                    text(
                        "SELECT TOP 1 customer_id FROM dbo.customers WHERE LOWER(email) = :email"
                    ),
                    {"email": email_clean},
                )
                .mappings()
                .first()
            )
            if not cust:
                raise HTTPException(
                    status_code=404,
                    detail="Contul nu a fost găsit.",
                )

            ticket_id = int(
                conn.execute(
                    text("""
                        INSERT INTO dbo.service_tickets (
                            customer_id, service_type, notes, status
                        )
                        OUTPUT INSERTED.ticket_id
                        VALUES (:cid, :stype, :notes, 'Scheduled')
                    """),
                    {
                        "cid": int(cust["customer_id"]),
                        "stype": payload.service_type.strip(),
                        "notes": payload.notes.strip(),
                    },
                ).scalar_one()
            )
        return {"ticket_id": ticket_id, "status": "Scheduled"}
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error(
            "Eroare creare ticket service pentru %s: %s",
            email_clean,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la trimiterea tichetului.",
        ) from err


SEARCH_STOP_WORDS: Final[frozenset[str]] = frozenset(
    {
        "placa",
        "placi",
        "video",
        "grafica",
        "gpu",
        "procesor",
        "cpu",
        "de",
        "cu",
        "si",
        "in",
        "pe",
        "la",
        "pentru",
        "un",
        "o",
        "vreau",
        "caut",
        "care",
        "este",
        "imi",
        "mie",
        "mea",
        "meu",
        "stoc",
        "ieftin",
        "ieftina",
        "buna",
        "bun",
        "for",
        "with",
        "the",
        "a",
        "an",
        "card",
        "graphics",
    }
)

CATEGORY_HINTS: Final[tuple[tuple[frozenset[str], str], ...]] = (
    (
        frozenset(
            {
                "gpu",
                "video",
                "grafica",
                "gtx",
                "rtx",
                "geforce",
                "radeon",
                "rx",
            }
        ),
        "video_card",
    ),
    (
        frozenset(
            {
                "cpu",
                "procesor",
                "ryzen",
                "core",
                "intel",
                "amd",
                "i3",
                "i5",
                "i7",
                "i9",
            }
        ),
        "cpu",
    ),
    (
        frozenset(
            {
                "placa",
                "motherboard",
                "b550",
                "b650",
                "x670",
                "z790",
                "h610",
            }
        ),
        "motherboard",
    ),
    (frozenset({"ram", "memorie", "ddr4", "ddr5"}), "memory"),
    (
        frozenset({"ssd", "hdd", "nvme", "stocare"}),
        "internal_hard_drive",
    ),
    (frozenset({"sursa", "psu", "watt"}), "power_supply"),
    (frozenset({"carcasa", "case", "tower"}), "cases"),
)

TABLE_TO_ROLE: Final[MappingProxyType[str, str]] = MappingProxyType(
    {
        "cpu": "Procesor",
        "motherboard": "Placă de bază",
        "video_card": "Placă video",
        "memory": "Memorie RAM",
        "internal_hard_drive": "Stocare (SSD/HDD)",
        "power_supply": "Sursă",
        "cases": "Carcasă",
    }
)


@dataclass(frozen=True)
class BuildTierSpec:
    tier: Literal["ieftin", "office", "gaming", "performance"]
    label: str
    description: str
    target_budget_ron: float
    prefer_cheapest: bool
    socket_order: tuple[str, ...]
    min_psu_wattage: int
    weights: MappingProxyType[str, float]


BUILD_TIERS: Final[tuple[BuildTierSpec, ...]] = (
    BuildTierSpec(
        tier="ieftin",
        label="Ieftin",
        description=(
            "Cost minim cu componente compatibile disponibile pe stoc."
        ),
        target_budget_ron=2800.0,
        prefer_cheapest=True,
        socket_order=("AM4", "LGA1200", "LGA1151", "AM5"),
        min_psu_wattage=450,
        weights=MappingProxyType(
            {
                "gpu": 0.30,
                "cpu": 0.22,
                "mb": 0.14,
                "ram": 0.10,
                "ssd": 0.09,
                "psu": 0.08,
                "case": 0.07,
            }
        ),
    ),
    BuildTierSpec(
        tier="office",
        label="Office",
        description=(
            "Configurație echilibrată pentru multitasking, programare "
            "și aplicații de birou."
        ),
        target_budget_ron=3600.0,
        prefer_cheapest=False,
        socket_order=("AM4", "LGA1200", "AM5"),
        min_psu_wattage=450,
        weights=MappingProxyType(
            {
                "gpu": 0.18,
                "cpu": 0.30,
                "mb": 0.16,
                "ram": 0.14,
                "ssd": 0.10,
                "psu": 0.06,
                "case": 0.06,
            }
        ),
    ),
    BuildTierSpec(
        tier="gaming",
        label="Gaming",
        description=(
            "Prioritate pe performanța grafică și procesor pentru "
            "jocuri la rezoluție 1080p–1440p."
        ),
        target_budget_ron=5800.0,
        prefer_cheapest=False,
        socket_order=("AM5", "AM4", "LGA1700", "LGA1200"),
        min_psu_wattage=550,
        weights=MappingProxyType(
            {
                "gpu": 0.38,
                "cpu": 0.22,
                "mb": 0.13,
                "ram": 0.08,
                "ssd": 0.07,
                "psu": 0.06,
                "case": 0.06,
            }
        ),
    ),
    BuildTierSpec(
        tier="performance",
        label="Performance",
        description=(
            "Platformă de vârf pentru randare, sarcini grele și "
            "frame rate ridicat."
        ),
        target_budget_ron=12000.0,
        prefer_cheapest=False,
        socket_order=("AM5", "LGA1700", "AM4"),
        min_psu_wattage=750,
        weights=MappingProxyType(
            {
                "gpu": 0.36,
                "cpu": 0.24,
                "mb": 0.14,
                "ram": 0.10,
                "ssd": 0.07,
                "psu": 0.05,
                "case": 0.04,
            }
        ),
    ),
)


class LookupProductOut(ProductOut):
    subtitle: str = ""


class CatalogLookupOut(BaseModel):
    query: str
    match_type: Literal["exact", "partial", "category", "none"]
    redirect_product_id: int | None
    in_stock_count: int
    products: list[LookupProductOut]


class AnchorProductOut(ProductOut):
    specs: dict[str, str]


class RecommendedPartOut(BaseModel):
    role: str
    category_slug: str
    product_id: int
    name: str
    price_ron: float
    stock_qty: int
    image_url: str
    meta: str
    is_anchor: bool = False


class BuildPresetOut(BaseModel):
    tier: Literal["ieftin", "office", "gaming", "performance"]
    label: str
    description: str
    socket: str
    total_price_ron: float
    components: list[RecommendedPartOut]


class ProductRecommendationsOut(BaseModel):
    product: AnchorProductOut
    complementary: list[RecommendedPartOut]
    builds: list[BuildPresetOut]


def _normalize_search_tokens(
    raw_query: str,
) -> tuple[tuple[str, ...], str | None]:
    normalized = re.sub(
        r"(\d)(ti|xt|super)\b", r"\1 \2", raw_query.lower()
    )
    raw_words = re.findall(r"[a-z0-9]+", normalized)
    raw_set = frozenset(raw_words)

    detected_category: str | None = None
    for keywords, slug in CATEGORY_HINTS:
        if raw_set & keywords:
            detected_category = slug
            break

    tokens = tuple(w for w in raw_words if w not in SEARCH_STOP_WORDS)
    return tokens, detected_category


def _ram_gen_for_socket(socket_code: str) -> str:
    legacy_sockets = {"AM4", "LGA1200", "LGA1151"}
    return "DDR4" if socket_code.upper() in legacy_sockets else "DDR5"


def _gpu_min_psu(chipset: str, memory_gb: float | None) -> int:
    chip = chipset.lower()
    high_end = ("4090", "4080", "3090", "3080", "7900")
    mid_range = ("4070", "3070", "6800", "7800")
    if any(tag in chip for tag in high_end):
        return 750
    if (memory_gb or 0) >= 12 or any(
        tag in chip for tag in mid_range
    ):
        return 650
    if (memory_gb or 0) >= 8:
        return 550
    return 450


def _pick_row_by_budget(
    conn: object,
    base_select: str,
    where_clauses: list[str],
    params: dict[str, object],
    max_price: float | None,
    prefer_cheapest: bool,
) -> dict[str, object] | None:
    if prefer_cheapest:
        sql = text(
            f"{base_select} WHERE {' AND '.join(where_clauses)} "
            "ORDER BY p.price_ron ASC, p.product_id ASC"
        )
        row = conn.execute(sql, params).mappings().first()
        return dict(row) if row else None

    if max_price is not None:
        capped_clauses = [*where_clauses, "p.price_ron <= :max_p"]
        capped_params = {**params, "max_p": max(max_price, 10.0)}
        sql = text(
            f"{base_select} WHERE {' AND '.join(capped_clauses)} "
            "ORDER BY p.price_ron DESC, p.product_id ASC"
        )
        row = conn.execute(sql, capped_params).mappings().first()
        if row:
            return dict(row)

    # Fallback la cea mai ieftină componentă compatibilă din stoc
    # dacă plafonul este prea mic.
    fallback_sql = text(
        f"{base_select} WHERE {' AND '.join(where_clauses)} "
        "ORDER BY p.price_ron ASC, p.product_id ASC"
    )
    row = conn.execute(fallback_sql, params).mappings().first()
    return dict(row) if row else None


def _load_anchor_context(
    conn: object,
    product_row: dict[str, object],
) -> tuple[dict[str, str], dict[str, object]]:
    source_table = str(product_row.get("source_table") or "")
    source_row_id = product_row.get("source_row_id")
    specs: dict[str, str] = {}
    meta: dict[str, object] = {"role_key": source_table}

    if source_row_id is None:
        return specs, meta

    if source_table == "video_card":
        row = (
            conn.execute(
                text(
                    "SELECT chipset, TRY_CAST(memory AS FLOAT) AS memory "
                    "FROM dbo.video_card WHERE id = :rid"
                ),
                {"rid": source_row_id},
            )
            .mappings()
            .first()
        )
        if row:
            chip = str(row["chipset"] or "").strip()
            mem = float(row["memory"]) if row["memory"] is not None else 0.0
            if chip:
                specs["Chipset"] = chip
            if mem > 0:
                specs["Memorie VRAM"] = f"{mem:g} GB"
            meta["min_psu_w"] = _gpu_min_psu(chip, mem)
            meta["meta_text"] = " | ".join(
                v
                for v in (
                    chip,
                    f"{mem:g} GB VRAM" if mem > 0 else "",
                )
                if v
            )

    elif source_table == "cpu":
        row = (
            conn.execute(
                text("""
                SELECT c.core_count, c.tdp, s.socket_id, s.socket_code
                FROM dbo.cpu c
                INNER JOIN dbo.sockets s ON c.socket_id = s.socket_id
                WHERE c.id = :rid
            """),
                {"rid": source_row_id},
            )
            .mappings()
            .first()
        )
        if row:
            specs["Socket"] = str(row["socket_code"])
            if row["core_count"] is not None:
                specs["Nuclee"] = str(row["core_count"])
            if row["tdp"] is not None:
                specs["TDP"] = f"{row['tdp']} W"
            meta["socket_id"] = int(row["socket_id"])
            meta["socket_code"] = str(row["socket_code"])
            meta["meta_text"] = (
                f"{row['core_count']} Cores | {row['tdp']}W TDP"
            )

    elif source_table == "motherboard":
        row = (
            conn.execute(
                text("""
                SELECT m.socket_id, s.socket_code,
                       m.form_factor_id, ff.code AS ff_code
                FROM dbo.motherboard m
                INNER JOIN dbo.sockets s
                    ON m.socket_id = s.socket_id
                INNER JOIN dbo.form_factors ff
                    ON m.form_factor_id = ff.form_factor_id
                WHERE m.id = :rid
            """),
                {"rid": source_row_id},
            )
            .mappings()
            .first()
        )
        if row:
            specs["Socket"] = str(row["socket_code"])
            specs["Format"] = str(row["ff_code"])
            meta["socket_id"] = int(row["socket_id"])
            meta["socket_code"] = str(row["socket_code"])
            meta["form_factor_id"] = int(row["form_factor_id"])
            meta["meta_text"] = (
                f"{row['socket_code']} | {row['ff_code']}"
            )

    elif source_table == "memory":
        row = (
            conn.execute(
                text("SELECT modules FROM dbo.memory WHERE id = :rid"),
                {"rid": source_row_id},
            )
            .mappings()
            .first()
        )
        name_upper = str(product_row.get("name") or "").upper()
        ram_gen = (
            "DDR5"
            if "DDR5" in name_upper
            else ("DDR4" if "DDR4" in name_upper else "")
        )
        if ram_gen:
            specs["Tip"] = ram_gen
            meta["ram_gen"] = ram_gen
        if row and row["modules"]:
            specs["Module"] = str(row["modules"])
            meta["meta_text"] = " | ".join(
                v for v in (ram_gen, str(row["modules"])) if v
            )

    elif source_table == "internal_hard_drive":
        row = (
            conn.execute(
                text(
                    "SELECT capacity, interface "
                    "FROM dbo.internal_hard_drive "
                    "WHERE id = :rid"
                ),
                {"rid": source_row_id},
            )
            .mappings()
            .first()
        )
        if row:
            if row["capacity"] is not None:
                specs["Capacitate"] = f"{row['capacity']} GB"
            if row["interface"]:
                specs["Interfață"] = str(row["interface"])
            meta["meta_text"] = (
                f"{row['capacity']} GB | {row['interface']}"
            )

    elif source_table == "power_supply":
        row = (
            conn.execute(
                text(
                    "SELECT TRY_CAST(wattage AS INT) AS wattage, "
                    "efficiency FROM dbo.power_supply "
                    "WHERE id = :rid"
                ),
                {"rid": source_row_id},
            )
            .mappings()
            .first()
        )
        if row:
            if row["wattage"] is not None:
                specs["Putere"] = f"{row['wattage']} W"
            if row["efficiency"]:
                specs["Eficiență"] = str(row["efficiency"])
            meta["meta_text"] = (
                f"{row['wattage']}W | {row['efficiency']}"
            )

    elif source_table == "cases":
        row = (
            conn.execute(
                text(
                    "SELECT form_factor_id, "
                    "CAST(type AS NVARCHAR(60)) AS case_type "
                    "FROM dbo.cases WHERE id = :rid"
                ),
                {"rid": source_row_id},
            )
            .mappings()
            .first()
        )
        if row:
            if row["case_type"]:
                specs["Tip"] = str(row["case_type"])
            meta["form_factor_id"] = int(row["form_factor_id"])
            meta["meta_text"] = str(row["case_type"] or "")

    return specs, meta


def _slot_budget(
    tier: BuildTierSpec,
    slot_key: str,
    anchor_slot_key: str | None,
    remaining_budget: float,
) -> float | None:
    if tier.prefer_cheapest:
        return None
    total_w = sum(w for k, w in tier.weights.items() if k != anchor_slot_key)
    if total_w <= 0:
        return None
    return remaining_budget * (
        tier.weights[slot_key] / total_w
    )


def _to_recommended_part(
    role: str,
    slug: str,
    row: dict[str, object],
    meta_text: str,
    is_anchor: bool = False,
) -> RecommendedPartOut:
    return RecommendedPartOut(
        role=role,
        category_slug=slug,
        product_id=int(row["product_id"]),
        name=str(row["name"]),
        price_ron=float(row["price_ron"]),
        stock_qty=int(row["stock_qty"]),
        image_url=resolve_product_image(
            slug,
            str(row.get("image_url") or ""),
        ),
        meta=meta_text,
        is_anchor=is_anchor,
    )


def _build_preset_for_tier(
    conn: object,
    tier: BuildTierSpec,
    anchor: dict[str, object],
    anchor_meta: dict[str, object],
) -> BuildPresetOut:
    table_to_slot = {
        "cpu": "cpu",
        "motherboard": "mb",
        "video_card": "gpu",
        "memory": "ram",
        "internal_hard_drive": "ssd",
        "power_supply": "psu",
        "cases": "case",
    }
    anchor_table = str(anchor_meta.get("role_key") or "")
    anchor_slot = table_to_slot.get(anchor_table)
    remaining_budget = max(
        1800.0,
        tier.target_budget_ron - float(anchor["price_ron"]),
    )
    min_psu_w = max(
        tier.min_psu_wattage,
        int(anchor_meta.get("min_psu_w") or 0),
    )

    preferred_ram = str(anchor_meta.get("ram_gen") or "")
    if anchor_meta.get("socket_code"):
        candidate_sockets: tuple[str, ...] = (str(anchor_meta["socket_code"]),)
    elif preferred_ram == "DDR5":
        candidate_sockets = tuple(
            s
            for s in tier.socket_order
            if _ram_gen_for_socket(s) == "DDR5"
        ) or ("AM5",)
    elif preferred_ram == "DDR4":
        candidate_sockets = tuple(
            s
            for s in tier.socket_order
            if _ram_gen_for_socket(s) == "DDR4"
        ) or ("AM4", "LGA1200")
    else:
        candidate_sockets = tier.socket_order

    cpu_row: dict[str, object] | None = (
        anchor if anchor_slot == "cpu" else None
    )
    mb_row: dict[str, object] | None = (
        anchor if anchor_slot == "mb" else None
    )
    chosen_socket = str(
        anchor_meta.get("socket_code") or candidate_sockets[0]
    )
    required_ff_id: int | None = None
    if anchor_slot in {"mb", "case"}:
        if anchor_meta.get("form_factor_id") is not None:
            required_ff_id = int(anchor_meta["form_factor_id"])

    for sock_code in candidate_sockets:
        if cpu_row is None:
            cand_cpu = _pick_row_by_budget(
                conn,
                """
                SELECT TOP 1 p.product_id, p.name,
                       CAST(p.price_ron AS FLOAT) AS price_ron,
                       p.stock_qty, p.image_url,
                       s.socket_id, s.socket_code,
                       CONCAT(
                           c.core_count,
                           ' Cores | ',
                           c.tdp,
                           'W TDP'
                       ) AS meta
                FROM dbo.products p
                INNER JOIN dbo.cpu c
                    ON p.source_table = 'cpu'
                   AND p.source_row_id = c.id
                INNER JOIN dbo.sockets s
                    ON c.socket_id = s.socket_id
                """,
                [
                    "p.is_active = 1",
                    "p.stock_qty > 0",
                    "s.socket_code = :sc",
                ],
                {"sc": sock_code},
                _slot_budget(
                    tier,
                    "cpu",
                    anchor_slot,
                    remaining_budget,
                ),
                tier.prefer_cheapest,
            )
            if not cand_cpu:
                continue
        else:
            cand_cpu = cpu_row

        socket_id = int(cand_cpu["socket_id"])
        if anchor_slot in {"cpu", "mb"}:
            if anchor_meta.get("socket_id") is not None:
                socket_id = int(anchor_meta["socket_id"])

        if mb_row is None:
            mb_where = [
                "p.is_active = 1",
                "p.stock_qty > 0",
                "m.socket_id = :sid",
            ]
            mb_params: dict[str, object] = {"sid": socket_id}
            if required_ff_id is not None:
                mb_where.append("m.form_factor_id = :ffid")
                mb_params["ffid"] = required_ff_id

            cand_mb = _pick_row_by_budget(
                conn,
                """
                SELECT TOP 1 p.product_id, p.name,
                       CAST(p.price_ron AS FLOAT) AS price_ron,
                       p.stock_qty, p.image_url,
                       m.form_factor_id,
                       ff.code AS ff_code
                FROM dbo.products p
                INNER JOIN dbo.motherboard m
                    ON p.source_table = 'motherboard'
                   AND p.source_row_id = m.id
                INNER JOIN dbo.form_factors ff
                    ON m.form_factor_id = ff.form_factor_id
                """,
                mb_where,
                mb_params,
                _slot_budget(
                    tier,
                    "mb",
                    anchor_slot,
                    remaining_budget,
                ),
                tier.prefer_cheapest,
            )
            if not cand_mb:
                if required_ff_id is not None:
                    # Permite o carcasă/placă alternativă doar dacă
                    # combinația strictă nu are stoc.
                    continue
                continue
        else:
            cand_mb = mb_row

        cpu_row = cand_cpu
        mb_row = cand_mb
        chosen_socket = sock_code
        break

    if mb_row and anchor_slot != "mb":
        required_ff_id = int(mb_row["form_factor_id"])

    ram_gen = preferred_ram or _ram_gen_for_socket(chosen_socket)

    gpu_row = (
        anchor
        if anchor_slot == "gpu"
        else _pick_row_by_budget(
            conn,
            """
        SELECT TOP 1 p.product_id, p.name,
               CAST(p.price_ron AS FLOAT) AS price_ron,
               p.stock_qty, p.image_url,
               CONCAT(
                   v.chipset,
                   ' | ',
                   v.memory,
                   'GB VRAM'
               ) AS meta
        FROM dbo.products p
        INNER JOIN dbo.video_card v
            ON p.source_table = 'video_card'
           AND p.source_row_id = v.id
        """,
            ["p.is_active = 1", "p.stock_qty > 0"],
            {},
            _slot_budget(
                tier,
                "gpu",
                anchor_slot,
                remaining_budget,
            ),
            tier.prefer_cheapest,
        )
    )

    ram_row = (
        anchor
        if anchor_slot == "ram"
        else _pick_row_by_budget(
            conn,
            """
        SELECT TOP 1 p.product_id, p.name,
               CAST(p.price_ron AS FLOAT) AS price_ron,
               p.stock_qty, p.image_url,
               CONCAT(:rg, ' | ', m.modules) AS meta
        FROM dbo.products p
        INNER JOIN dbo.memory m
            ON p.source_table = 'memory'
           AND p.source_row_id = m.id
        """,
            [
                "p.is_active = 1",
                "p.stock_qty > 0",
                "p.name LIKE :rg_like",
            ],
            {"rg": ram_gen, "rg_like": f"%{ram_gen}%"},
            _slot_budget(
                tier,
                "ram",
                anchor_slot,
                remaining_budget,
            ),
            tier.prefer_cheapest,
        )
    )

    ssd_row = (
        anchor
        if anchor_slot == "ssd"
        else _pick_row_by_budget(
            conn,
            """
        SELECT TOP 1 p.product_id, p.name,
               CAST(p.price_ron AS FLOAT) AS price_ron,
               p.stock_qty, p.image_url,
               CONCAT(
                   d.capacity,
                   'GB | ',
                   d.interface
               ) AS meta
        FROM dbo.products p
        INNER JOIN dbo.internal_hard_drive d
            ON p.source_table = 'internal_hard_drive'
           AND p.source_row_id = d.id
        """,
            ["p.is_active = 1", "p.stock_qty > 0"],
            {},
            _slot_budget(
                tier,
                "ssd",
                anchor_slot,
                remaining_budget,
            ),
            tier.prefer_cheapest,
        )
    )

    psu_row = (
        anchor
        if anchor_slot == "psu"
        else _pick_row_by_budget(
            conn,
            """
        SELECT TOP 1 p.product_id, p.name,
               CAST(p.price_ron AS FLOAT) AS price_ron,
               p.stock_qty, p.image_url,
               CONCAT(
                   ps.wattage,
                   'W | ',
                   ps.efficiency
               ) AS meta
        FROM dbo.products p
        INNER JOIN dbo.power_supply ps
            ON p.source_table = 'power_supply'
           AND p.source_row_id = ps.id
        """,
            [
                "p.is_active = 1",
                "p.stock_qty > 0",
                "TRY_CAST(ps.wattage AS INT) >= :min_w",
            ],
            {"min_w": min_psu_w},
            _slot_budget(
                tier,
                "psu",
                anchor_slot,
                remaining_budget,
            ),
            tier.prefer_cheapest,
        )
    )

    case_where = ["p.is_active = 1", "p.stock_qty > 0"]
    case_params: dict[str, object] = {}
    if required_ff_id is not None:
        case_where.append("cs.form_factor_id = :ffid")
        case_params["ffid"] = required_ff_id

    case_row = (
        anchor
        if anchor_slot == "case"
        else _pick_row_by_budget(
            conn,
            """
        SELECT TOP 1 p.product_id, p.name,
               CAST(p.price_ron AS FLOAT) AS price_ron,
               p.stock_qty, p.image_url,
               CAST(cs.type AS NVARCHAR(60)) AS meta
        FROM dbo.products p
        INNER JOIN dbo.cases cs
            ON p.source_table = 'cases'
           AND p.source_row_id = cs.id
        """,
            case_where,
            case_params,
            _slot_budget(
                tier,
                "case",
                anchor_slot,
                remaining_budget,
            ),
            tier.prefer_cheapest,
        )
    )

    anchor_meta_text = str(anchor_meta.get("meta_text") or "")
    slots = (
        ("cpu", "Procesor", "cpu", cpu_row),
        ("mb", "Placă de bază", "motherboard", mb_row),
        ("gpu", "Placă video", "video_card", gpu_row),
        ("ram", "Memorie RAM", "memory", ram_row),
        ("ssd", "Stocare (SSD/HDD)", "internal_hard_drive", ssd_row),
        ("psu", "Sursă", "power_supply", psu_row),
        ("case", "Carcasă", "cases", case_row),
    )

    components: list[RecommendedPartOut] = []
    for slot_key, role_label, slug, row in slots:
        if not row:
            continue
        is_anc = int(row["product_id"]) == int(anchor["product_id"])
        if is_anc:
            m_text = anchor_meta_text
        elif slot_key == "mb":
            m_text = f"{chosen_socket} | {row.get('ff_code') or ''}"
            m_text = m_text.strip(" |")
        else:
            m_text = str(row.get("meta") or "")
        components.append(
            _to_recommended_part(
                role_label,
                slug,
                row,
                m_text,
                is_anchor=is_anc,
            )
        )

    total = round(sum(c.price_ron for c in components), 2)
    return BuildPresetOut(
        tier=tier.tier,
        label=tier.label,
        description=tier.description,
        socket=chosen_socket,
        total_price_ron=total,
        components=components,
    )


@app.get("/api/catalog/lookup", response_model=CatalogLookupOut)
def catalog_lookup(
    q: str = Query(..., min_length=1, max_length=120),
    limit: int = Query(default=12, ge=1, le=30),
) -> CatalogLookupOut:
    """Căutare tolerantă la ordinea cuvintelor și chipsetul video."""
    tokens, detected_category = _normalize_search_tokens(q)

    base_sql = """
        SELECT TOP (:limit)
            p.product_id,
            p.name,
            c.slug AS category_slug,
            c.display_name AS category_name,
            CAST(p.price_ron AS FLOAT) AS price_ron,
            CAST(ROUND(p.price_ron * 1.12, 2) AS FLOAT) AS old_price_ron,
            p.stock_qty,
            p.image_url,
            COALESCE(v.chipset, '') AS gpu_chipset
        FROM dbo.products p
        INNER JOIN dbo.categories c
            ON p.category_id = c.category_id
        LEFT JOIN dbo.video_card v
            ON p.source_table = 'video_card'
           AND p.source_row_id = v.id
    """

    def _map_rows(rows: list[dict[str, object]]) -> list[LookupProductOut]:
        out: list[LookupProductOut] = []
        for r in rows:
            chip = str(r.get("gpu_chipset") or "").strip()
            out.append(
                LookupProductOut(
                    product_id=int(r["product_id"]),
                    name=str(r["name"]),
                    category_slug=str(r["category_slug"]),
                    category_name=str(r["category_name"]),
                    price_ron=float(r["price_ron"]),
                    old_price_ron=float(r["old_price_ron"]),
                    stock_qty=int(r["stock_qty"]),
                    image_url=resolve_product_image(
                        str(r["category_slug"]),
                        str(r.get("image_url") or ""),
                    ),
                    subtitle=chip,
                )
            )
        return out

    order_sql = (
        "ORDER BY CASE WHEN p.stock_qty > 0 THEN 0 ELSE 1 END, "
        "p.price_ron ASC, p.product_id ASC"
    )
    try:
        with engine.connect() as conn:
            if tokens:
                where = ["p.is_active = 1"]
                params: dict[str, object] = {"limit": limit}
                for idx, tok in enumerate(tokens):
                    key = f"tok_{idx}"
                    clause = (
                        "LOWER(CONCAT(p.name, ' ', "
                        "COALESCE(v.chipset, ''))) LIKE "
                        f":{key}"
                    )
                    where.append(clause)
                    params[key] = f"%{tok}%"
                sql = text(
                    f"{base_sql} WHERE {' AND '.join(where)} "
                    f"{order_sql}"
                )
                rows = [
                    dict(r)
                    for r in conn.execute(sql, params)
                    .mappings()
                    .all()
                ]
                if rows:
                    in_stock = [
                        r for r in rows if int(r["stock_qty"]) > 0
                    ]
                    return CatalogLookupOut(
                        query=q,
                        match_type="exact",
                        redirect_product_id=(
                            int(in_stock[0]["product_id"])
                            if in_stock
                            else None
                        ),
                        in_stock_count=len(in_stock),
                        products=_map_rows(rows),
                    )

                # Folosește codurile numerice înaintea listei pe categorie.
                numeric_tokens = tuple(
                    t
                    for t in tokens
                    if any(ch.isdigit() for ch in t) and len(t) >= 3
                )
                if numeric_tokens:
                    p_where = ["p.is_active = 1"]
                    p_params: dict[str, object] = {"limit": limit}
                    or_parts = []
                    for idx, tok in enumerate(numeric_tokens):
                        key = f"num_{idx}"
                        clause = (
                            "LOWER(CONCAT(p.name, ' ', "
                            "COALESCE(v.chipset, ''))) LIKE "
                            f":{key}"
                        )
                        or_parts.append(clause)
                        p_params[key] = f"%{tok}%"
                    p_where.append(f"({' OR '.join(or_parts)})")
                    if detected_category:
                        p_where.append("c.slug = :cat")
                    p_params["cat"] = detected_category
                    sql = text(
                        f"{base_sql} WHERE {' AND '.join(p_where)} "
                        f"{order_sql}"
                    )
                    rows = [
                        dict(r)
                        for r in conn.execute(sql, p_params)
                        .mappings()
                        .all()
                    ]
                    if rows:
                        in_stock = [
                            r for r in rows if int(r["stock_qty"]) > 0
                        ]
                        return CatalogLookupOut(
                            query=q,
                            match_type="partial",
                            redirect_product_id=None,
                            in_stock_count=len(in_stock),
                            products=_map_rows(rows),
                        )

            if detected_category:
                rows = [
                    dict(r)
                    for r in conn.execute(
                        text(
                            f"{base_sql} WHERE p.is_active = 1 "
                            f"AND c.slug = :cat {order_sql}"
                        ),
                        {"limit": limit, "cat": detected_category},
                    )
                    .mappings()
                    .all()
                ]
                if rows:
                    in_stock = [
                        r for r in rows if int(r["stock_qty"]) > 0
                    ]
                    return CatalogLookupOut(
                        query=q,
                        match_type="category",
                        redirect_product_id=None,
                        in_stock_count=len(in_stock),
                        products=_map_rows(rows),
                    )
    except SQLAlchemyError as err:
        logger.error(
            "Eroare lookup catalog pentru '%s': %s",
            q,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare la căutarea produsului.",
        ) from err

    return CatalogLookupOut(
        query=q,
        match_type="none",
        redirect_product_id=None,
        in_stock_count=0,
        products=[],
    )


@app.get(
    "/api/products/{product_id}/recommendations",
    response_model=ProductRecommendationsOut,
)
def get_product_recommendations(product_id: int) -> ProductRecommendationsOut:
    """Returnează piesa, componentele complementare și 4 configurații."""
    try:
        with engine.connect() as conn:
            raw_anchor = (
                conn.execute(
                    text("""
                    SELECT
                        p.product_id,
                        p.name,
                        c.slug AS category_slug,
                        c.display_name AS category_name,
                        CAST(p.price_ron AS FLOAT) AS price_ron,
                        CAST(
                            ROUND(p.price_ron * 1.12, 2) AS FLOAT
                        ) AS old_price_ron,
                        p.stock_qty,
                        p.image_url,
                        p.source_table,
                        p.source_row_id
                    FROM dbo.products p
                    INNER JOIN dbo.categories c
                        ON p.category_id = c.category_id
                    WHERE p.is_active = 1 AND p.product_id = :pid
                """),
                    {"pid": product_id},
                )
                .mappings()
                .first()
            )

            if not raw_anchor:
                raise HTTPException(
                    status_code=404,
                    detail="Produsul nu a fost găsit.",
                )

            anchor = dict(raw_anchor)
            specs, anchor_meta = _load_anchor_context(conn, anchor)
            builds = [
                _build_preset_for_tier(conn, tier, anchor, anchor_meta)
                for tier in BUILD_TIERS
            ]
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error(
            "Eroare recomandări produs %s: %s",
            product_id,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Eroare SQL la generarea recomandărilor.",
        ) from err

    gaming_build = next(
        (b for b in builds if b.tier == "gaming"),
        builds[0],
    )
    complementary = [
        part
        for part in gaming_build.components
        if not part.is_anchor
    ]

    anchor_out = AnchorProductOut(
        product_id=int(anchor["product_id"]),
        name=str(anchor["name"]),
        category_slug=str(anchor["category_slug"]),
        category_name=str(anchor["category_name"]),
        price_ron=float(anchor["price_ron"]),
        old_price_ron=float(anchor["old_price_ron"]),
        stock_qty=int(anchor["stock_qty"]),
        image_url=resolve_product_image(
            str(anchor["category_slug"]),
            str(anchor.get("image_url") or ""),
        ),
        specs=specs,
    )
    return ProductRecommendationsOut(
        product=anchor_out,
        complementary=complementary,
        builds=builds,
    )


STATIC_DIR: Final[Path] = Path(__file__).resolve().parent
app.mount("/", StaticFiles(directory=".", html=True), name="static")
