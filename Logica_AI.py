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

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s"
)
logger: Final[logging.Logger] = logging.getLogger(__name__)

SERVER_NAME: Final[str] = r"Vasi_Device\SQLEXPRESS02"
DATABASE_NAME: Final[str] = "OverClock_Store_DB"
AUTH_SECRET: Final[str] = os.getenv(
    "OVERCLOCK_AUTH_SECRET", "overclock-store-local-dev-secret-2026"
)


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
        f"mssql+pyodbc:///?odbc_connect={quote_plus(raw_odbc)}", pool_pre_ping=True
    )


engine: Final[Engine] = build_engine()


def ensure_auth_schema() -> None:
    """Extinde idempotent schema SQL Server pentru autentificare, builds și tickete."""
    ddl_statements = (
        """
        IF COL_LENGTH('dbo.customers', 'password_hash') IS NULL
            ALTER TABLE dbo.customers ADD password_hash NVARCHAR(256) NULL;
        """,
        """
        IF COL_LENGTH('dbo.customers', 'created_at') IS NULL
            ALTER TABLE dbo.customers ADD created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME();
        """,
        """
        IF COL_LENGTH('dbo.orders', 'created_at') IS NULL
            ALTER TABLE dbo.orders ADD created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME();
        """,
        """
        IF OBJECT_ID('dbo.saved_builds', 'U') IS NULL
        BEGIN
            CREATE TABLE dbo.saved_builds (
                build_id INT IDENTITY(1,1) PRIMARY KEY,
                customer_id INT NOT NULL FOREIGN KEY REFERENCES dbo.customers(customer_id),
                build_name NVARCHAR(120) NOT NULL,
                socket_code NVARCHAR(32) NOT NULL,
                use_case NVARCHAR(32) NOT NULL DEFAULT 'gaming',
                total_price_ron DECIMAL(12, 2) NOT NULL,
                components_json NVARCHAR(MAX) NOT NULL,
                created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME()
            );
        END
        """,
        """
        IF OBJECT_ID('dbo.service_tickets', 'U') IS NULL
        BEGIN
            CREATE TABLE dbo.service_tickets (
                ticket_id INT IDENTITY(1,1) PRIMARY KEY,
                customer_id INT NOT NULL FOREIGN KEY REFERENCES dbo.customers(customer_id),
                service_type NVARCHAR(120) NOT NULL,
                notes NVARCHAR(500) NOT NULL,
                status NVARCHAR(32) NOT NULL DEFAULT 'Scheduled',
                created_at DATETIME2 NOT NULL DEFAULT SYSDATETIME()
            );
        END
        """,
    )
    try:
        with engine.begin() as conn:
            for stmt in ddl_statements:
                conn.execute(text(stmt))
        logger.info("Schema SQL Server verificată pentru conturi, builds și tickete.")
    except SQLAlchemyError as err:
        logger.error("Eroare la inițializarea schemei SQL Server: %s", err)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    ensure_auth_schema()
    yield


app = FastAPI(title="OverClock Store API", version="1.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split("$", 1)
    candidate_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return hmac.compare_digest(candidate_digest, expected_digest)


def issue_session_token(customer_id: int, email: str) -> str:
    payload = f"{customer_id}:{email.lower()}".encode("utf-8")
    sig = hmac.new(AUTH_SECRET.encode("utf-8"), payload, hashlib.sha256).hexdigest()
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
        return img
    return CATEGORY_IMAGES.get(slug, "img/categories/case.svg")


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
        SELECT c.category_id, c.slug, c.display_name, c.default_image, COUNT(p.product_id) AS product_count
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
    "popular": "(p.product_id % 11) ASC, p.price_ron DESC, p.product_id ASC",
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
        INNER JOIN dbo.categories c ON p.category_id = c.category_id
        WHERE {where_sql}
    """)

    query = text(f"""
        SELECT
            p.product_id,
            p.name,
            c.slug AS category_slug,
            c.display_name AS category_name,
            CAST(p.price_ron AS FLOAT) AS price_ron,
            CAST(ROUND(p.price_ron * 1.12, 2) AS FLOAT) AS old_price_ron,
            p.stock_qty,
            p.image_url
        FROM dbo.products p
        INNER JOIN dbo.categories c ON p.category_id = c.category_id
        WHERE {where_sql}
        ORDER BY {order_clause}
        OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY
    """)

    try:
        with engine.connect() as conn:
            total_count = conn.execute(count_query, params).scalar_one()
            rows = conn.execute(query, params).mappings().all()
        response.headers["X-Total-Count"] = str(total_count)
        return [map_product_row(r) for r in rows]
    except SQLAlchemyError as err:
        logger.error("Eroare interogare produse: %s", err)
        raise HTTPException(
            status_code=500, detail="Eroare la citirea produselor."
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
            CAST(ROUND(p.price_ron * 1.12, 2) AS FLOAT) AS old_price_ron,
            p.stock_qty,
            p.image_url
        FROM dbo.products p
        INNER JOIN dbo.categories c ON p.category_id = c.category_id
        WHERE p.is_active = 1 AND p.product_id = :pid
    """)
    try:
        with engine.connect() as conn:
            row = conn.execute(query, {"pid": product_id}).mappings().first()
    except SQLAlchemyError as err:
        logger.error("Eroare citire produs %s: %s", product_id, err)
        raise HTTPException(
            status_code=500, detail="Eroare la citirea produsului."
        ) from err

    if not row:
        raise HTTPException(status_code=404, detail="Produsul nu a fost găsit.")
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
    ram_gen = "DDR4" if socket_code in {"AM4", "LGA1200", "LGA1151"} else "DDR5"

    try:
        with engine.connect() as conn:
            cpu_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name, CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, s.socket_id, s.socket_code,
                           CONCAT(c.core_count, ' Cores | ', c.tdp, 'W TDP') AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.cpu c ON p.source_table = 'cpu' AND p.source_row_id = c.id
                    INNER JOIN dbo.sockets s ON c.socket_id = s.socket_id
                    WHERE p.is_active = 1 AND s.socket_code = :sc AND p.price_ron <= :max_p
                    ORDER BY p.price_ron DESC
                """),
                    {"sc": socket_code, "max_p": payload.budget_ron * weights["cpu"]},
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
                    SELECT TOP 1 p.product_id, p.name, CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, m.form_factor_id, ff.code AS ff_code
                    FROM dbo.products p
                    INNER JOIN dbo.motherboard m ON p.source_table = 'motherboard' AND p.source_row_id = m.id
                    INNER JOIN dbo.form_factors ff ON m.form_factor_id = ff.form_factor_id
                    WHERE p.is_active = 1 AND m.socket_id = :sid AND p.price_ron <= :max_p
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
                    status_code=404, detail="Nu s-a găsit placă de bază compatibilă."
                )

            gpu_row = (
                conn.execute(
                    text("""
                    SELECT TOP 1 p.product_id, p.name, CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, CONCAT(v.chipset, ' | ', v.memory, 'GB VRAM') AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.video_card v ON p.source_table = 'video_card' AND p.source_row_id = v.id
                    WHERE p.is_active = 1 AND p.price_ron <= :max_p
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
                    SELECT TOP 1 p.product_id, p.name, CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, CONCAT(:rg, ' | ', m.modules) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.memory m ON p.source_table = 'memory' AND p.source_row_id = m.id
                    WHERE p.is_active = 1 AND p.name LIKE :rg_like AND p.price_ron <= :max_p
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
                    SELECT TOP 1 p.product_id, p.name, CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, CONCAT(d.capacity, 'GB | ', d.interface) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.internal_hard_drive d ON p.source_table = 'internal_hard_drive' AND p.source_row_id = d.id
                    WHERE p.is_active = 1 AND p.price_ron <= :max_p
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
                    SELECT TOP 1 p.product_id, p.name, CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, CONCAT(ps.wattage, 'W | ', ps.efficiency) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.power_supply ps ON p.source_table = 'power_supply' AND p.source_row_id = ps.id
                    WHERE p.is_active = 1 AND p.price_ron <= :max_p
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
                    SELECT TOP 1 p.product_id, p.name, CAST(p.price_ron AS FLOAT) AS price_ron,
                           p.image_url, CAST(cs.type AS NVARCHAR(60)) AS meta
                    FROM dbo.products p
                    INNER JOIN dbo.cases cs ON p.source_table = 'cases' AND p.source_row_id = cs.id
                    WHERE p.is_active = 1 AND cs.form_factor_id = :ffid AND p.price_ron <= :max_p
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
        logger.error("Eroare configurator PC: %s", err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la generarea configurației."
        ) from err

    selected: list[BuildComponent] = []
    candidates = [
        ("Processor", "cpu", cpu_row, cpu_row["meta"] if cpu_row else ""),
        (
            "Motherboard",
            "motherboard",
            mb_row,
            f"{socket_code} | {mb_row['ff_code']}" if mb_row else "",
        ),
        ("Graphics Card", "video_card", gpu_row, gpu_row["meta"] if gpu_row else ""),
        ("Memory (RAM)", "memory", ram_row, ram_row["meta"] if ram_row else ""),
        ("Storage", "internal_hard_drive", ssd_row, ssd_row["meta"] if ssd_row else ""),
        ("Power Supply", "power_supply", psu_row, psu_row["meta"] if psu_row else ""),
        ("PC Case", "cases", case_row, case_row["meta"] if case_row else ""),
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
                        SELECT product_id, name, CAST(price_ron AS FLOAT) AS price_ron, stock_qty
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
                        detail=f"Produsul #{item.product_id} nu mai este disponibil.",
                    )
                if int(prod["stock_qty"]) < item.quantity:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Stoc insuficient pentru '{prod['name']}' (disponibil: {prod['stock_qty']}).",
                    )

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
                        "SELECT TOP 1 customer_id FROM dbo.customers WHERE email = :email"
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
                        SET full_name = :fn, phone = :ph, city = :city, address_line = :addr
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
                            INSERT INTO dbo.customers (full_name, email, phone, city, address_line)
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
                        INSERT INTO dbo.order_items (order_id, product_id, quantity, unit_price_ron)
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
                        "UPDATE dbo.products SET stock_qty = stock_qty - :qty WHERE product_id = :pid"
                    ),
                    {"qty": ri["quantity"], "pid": ri["product_id"]},
                )

        return {"order_id": order_id, "total_ron": total_ron, "status": "pending"}
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error("Eroare salvare comandă: %s", err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la plasarea comenzii."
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
                    detail="Există deja un cont activ cu această adresă de email.",
                )

            if existing:
                # Client existent din comenzi guest -> îi activăm parola și păstrăm istoricul comenzilor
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
                            INSERT INTO dbo.customers (full_name, email, phone, city, address_line, password_hash)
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
        logger.error("Eroare înregistrare cont %s: %s", email_clean, err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la crearea contului."
        ) from err


@app.post("/api/auth/login")
def login_account(payload: LoginIn) -> dict[str, object]:
    email_clean = payload.email.strip().lower()
    try:
        with engine.connect() as conn:
            row = (
                conn.execute(
                    text("""
                        SELECT TOP 1 customer_id, full_name, email, phone, city, address_line, password_hash
                        FROM dbo.customers
                        WHERE LOWER(email) = :email
                    """),
                    {"email": email_clean},
                )
                .mappings()
                .first()
            )
    except SQLAlchemyError as err:
        logger.error("Eroare autentificare %s: %s", email_clean, err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la autentificare."
        ) from err

    if (
        not row
        or not row["password_hash"]
        or not verify_password(payload.password, str(row["password_hash"]))
    ):
        raise HTTPException(status_code=401, detail="Email sau parolă incorectă.")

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
                        SELECT TOP 1 customer_id, full_name, email, phone, city, address_line
                        FROM dbo.customers
                        WHERE LOWER(email) = :email
                    """),
                    {"email": email_clean},
                )
                .mappings()
                .first()
            )

            if not cust:
                raise HTTPException(status_code=404, detail="Contul nu a fost găsit.")

            cid = int(cust["customer_id"])

            orders_rows = (
                conn.execute(
                    text("""
                        SELECT o.order_id, o.order_status, CAST(o.total_ron AS FLOAT) AS total_ron,
                               CONVERT(VARCHAR(10), o.created_at, 23) AS created_date,
                               STRING_AGG(CONCAT(oi.quantity, 'x ', p.name), ' • ') AS items_summary
                        FROM dbo.orders o
                        LEFT JOIN dbo.order_items oi ON o.order_id = oi.order_id
                        LEFT JOIN dbo.products p ON oi.product_id = p.product_id
                        WHERE o.customer_id = :cid
                        GROUP BY o.order_id, o.order_status, o.total_ron, o.created_at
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
                               CAST(total_price_ron AS FLOAT) AS total_price_ron,
                               components_json,
                               CONVERT(VARCHAR(10), created_at, 23) AS created_date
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
                               CONVERT(VARCHAR(10), created_at, 23) AS created_date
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
                item["components"] = json.loads(str(item.pop("components_json", "[]")))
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
        logger.error("Eroare citire dashboard cont %s: %s", email_clean, err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la încărcarea datelor contului."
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
                raise HTTPException(status_code=404, detail="Contul nu a fost găsit.")
        return {"status": "updated"}
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error("Eroare actualizare profil %s: %s", email_clean, err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la salvarea profilului."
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
                raise HTTPException(status_code=404, detail="Contul nu a fost găsit.")

            build_id = int(
                conn.execute(
                    text("""
                        INSERT INTO dbo.saved_builds
                            (customer_id, build_name, socket_code, use_case, total_price_ron, components_json)
                        OUTPUT INSERTED.build_id
                        VALUES (:cid, :bname, :sc, :uc, :total, :cjson)
                    """),
                    {
                        "cid": int(cust["customer_id"]),
                        "bname": payload.build_name.strip(),
                        "sc": payload.socket_code.strip().upper(),
                        "uc": payload.use_case.strip(),
                        "total": round(payload.total_price_ron, 2),
                        "cjson": json.dumps(payload.components, ensure_ascii=False),
                    },
                ).scalar_one()
            )
        return {"build_id": build_id, "status": "saved"}
    except HTTPException:
        raise
    except SQLAlchemyError as err:
        logger.error("Eroare salvare build pentru %s: %s", email_clean, err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la salvarea configurației."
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
                raise HTTPException(status_code=404, detail="Contul nu a fost găsit.")

            ticket_id = int(
                conn.execute(
                    text("""
                        INSERT INTO dbo.service_tickets (customer_id, service_type, notes, status)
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
        logger.error("Eroare creare ticket service pentru %s: %s", email_clean, err)
        raise HTTPException(
            status_code=500, detail="Eroare SQL la trimiterea tichetului."
        ) from err


STATIC_DIR: Final[Path] = Path(__file__).resolve().parent
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
