"""Generate deterministic sample e-commerce data as dbt seeds.

Writes CSVs into ../seeds. The data is intentionally a little messy
(mixed-case emails, padded strings, nulls, cents as integers, string
timestamps) so the staging layer has real cleaning work to do.

Usage:
    uv run python scripts/generate_sample_data.py [--customers 500] [--orders 5000]
"""

from __future__ import annotations

import argparse
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

SEEDS_DIR = Path(__file__).resolve().parent.parent / "seeds"

FIRST_NAMES = [
    "Anna", "Luca", "Mia", "Noah", "Lena", "Elias", "Sofia", "Leon", "Emma", "Jonas",
    "Lea", "Finn", "Laura", "Ben", "Nina", "Tim", "Sara", "David", "Julia", "Paul",
    "Marie", "Simon", "Lara", "Jan", "Chiara", "Nico", "Elena", "Fabio", "Alina", "Marco",
]
LAST_NAMES = [
    "Müller", "Meier", "Schmid", "Keller", "Weber", "Huber", "Schneider", "Meyer",
    "Steiner", "Fischer", "Gerber", "Brunner", "Baumann", "Frei", "Zimmermann",
    "Moser", "Widmer", "Wyss", "Graf", "Roth",
]
CITIES = [
    ("Zürich", "CH"), ("Basel", "CH"), ("Bern", "CH"), ("Luzern", "CH"), ("St. Gallen", "CH"),
    ("München", "DE"), ("Berlin", "DE"), ("Hamburg", "DE"), ("Wien", "AT"), ("Graz", "AT"),
]
CHANNELS = ["web", "mobile_app", "marketplace"]
PAYMENT_METHODS = ["credit_card", "twint", "paypal", "invoice", "gift_card"]
CATEGORIES = {
    "Coffee": ["Espresso Beans", "Filter Roast", "Decaf Blend", "Single Origin", "Cold Brew Pack"],
    "Equipment": ["Hand Grinder", "Pour-Over Kit", "Milk Frother", "Scale", "Kettle"],
    "Tea": ["Green Tea", "Earl Grey", "Chai Mix", "Rooibos", "Matcha"],
    "Merch": ["Mug", "Tote Bag", "Hoodie", "Cap", "Travel Cup"],
}

START = datetime(2024, 1, 1)
END = datetime(2025, 12, 31)


def write_csv(name: str, header: list[str], rows: list[list]) -> None:
    path = SEEDS_DIR / f"{name}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    print(f"wrote {len(rows):>6} rows -> {path.relative_to(SEEDS_DIR.parent)}")


def random_ts(rng: random.Random, start: datetime, end: datetime) -> datetime:
    delta = end - start
    return start + timedelta(seconds=rng.randint(0, int(delta.total_seconds())))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--customers", type=int, default=500)
    parser.add_argument("--orders", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    SEEDS_DIR.mkdir(exist_ok=True)

    # --- customers --------------------------------------------------------
    customers = []
    signup_dates = {}
    for cid in range(1, args.customers + 1):
        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        city, country = rng.choice(CITIES)
        signed_up = random_ts(rng, START - timedelta(days=365), END - timedelta(days=30))
        signup_dates[cid] = signed_up
        email = f"{first}.{last}{cid}@example.com"
        # messiness: random casing / whitespace, some missing emails
        if rng.random() < 0.3:
            email = email.upper()
        if rng.random() < 0.1:
            email = f"  {email} "
        if rng.random() < 0.03:
            email = ""
        customers.append([
            cid, first, last, email, city, country,
            signed_up.strftime("%Y-%m-%d %H:%M:%S"),
            rng.choice(["true", "false", "false"]),  # marketing opt-in
        ])
    write_csv(
        "src_shop__customers",
        ["id", "first_name", "last_name", "email", "city", "country_code", "created_at", "marketing_opt_in"],
        customers,
    )

    # --- products ---------------------------------------------------------
    products = []
    pid = 1
    for category, names in CATEGORIES.items():
        for name in names:
            base = {"Coffee": 18, "Equipment": 65, "Tea": 12, "Merch": 25}[category]
            price_cents = int(round(base * rng.uniform(0.6, 1.8), 1) * 100)
            cost_cents = int(price_cents * rng.uniform(0.35, 0.6))
            products.append([
                pid, f"SKU-{category[:3].upper()}-{pid:03d}", name, category,
                price_cents, cost_cents, "true" if rng.random() > 0.1 else "false",
            ])
            pid += 1
    write_csv(
        "src_shop__products",
        ["id", "sku", "name", "category", "price_cents", "cost_cents", "is_active"],
        products,
    )
    price_by_pid = {p[0]: p[4] for p in products}

    # --- orders, order_items, payments --------------------------------------
    orders, items, payments = [], [], []
    item_id = payment_id = 1
    for oid in range(1, args.orders + 1):
        cid = rng.randint(1, args.customers)
        placed_at = random_ts(rng, max(START, signup_dates[cid]), END)
        age_days = (END - placed_at).days
        if age_days < 2:
            status = rng.choice(["placed", "placed", "shipped"])
        else:
            status = rng.choices(
                ["completed", "shipped", "returned", "cancelled"], weights=[80, 5, 8, 7]
            )[0]
        updated_at = placed_at + timedelta(hours=rng.randint(1, 240))
        orders.append([
            oid, cid, placed_at.strftime("%Y-%m-%d %H:%M:%S"), status,
            rng.choice(CHANNELS), updated_at.strftime("%Y-%m-%d %H:%M:%S"),
        ])

        order_total = 0
        for line_pid in rng.sample(list(price_by_pid), k=rng.choices([1, 2, 3, 4], weights=[50, 30, 15, 5])[0]):
            qty = rng.choices([1, 2, 3], weights=[75, 20, 5])[0]
            unit = price_by_pid[line_pid]
            discount = rng.choice([0, 0, 0, 0, 10, 20]) * unit * qty // 100
            items.append([item_id, oid, line_pid, qty, unit, discount])
            order_total += unit * qty - discount
            item_id += 1

        if status == "cancelled" and rng.random() < 0.7:
            continue  # most cancelled orders never got paid
        shipping = 0 if order_total >= 5000 else 690
        amount = order_total + shipping
        method = rng.choice(PAYMENT_METHODS)
        # occasionally split a payment across a gift card + another method
        if method != "gift_card" and amount > 3000 and rng.random() < 0.08:
            gift = 1000
            payments.append([payment_id, oid, "gift_card", gift, "success"])
            payment_id += 1
            amount -= gift
        pay_status = "success" if rng.random() > 0.02 else "failed"
        payments.append([payment_id, oid, method, amount, pay_status])
        payment_id += 1
        if pay_status == "failed":  # retry succeeds
            payments.append([payment_id, oid, method, amount, "success"])
            payment_id += 1

    write_csv(
        "src_shop__orders",
        ["id", "customer_id", "order_date", "status", "channel", "updated_at"],
        orders,
    )
    write_csv(
        "src_shop__order_items",
        ["id", "order_id", "product_id", "quantity", "unit_price_cents", "discount_cents"],
        items,
    )
    write_csv(
        "src_shop__payments",
        ["id", "order_id", "payment_method", "amount_cents", "status"],
        payments,
    )


if __name__ == "__main__":
    main()
