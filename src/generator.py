"""
generator.py
Single source of truth for the Global Retail Supply Chain event generator.
Both Data.py (CLI) and Connection_API.py (Flask API) import from here.

Design notes
- A fixed catalog (products, suppliers, customers) is built once from
  `catalog_seed`, so the same product/supplier/customer IDs repeat across
  events, restarts and multiple server workers. Joins and aggregations work.
- Event randomness uses its own RNG (`seed`). Leave it None in production so
  restarts do not replay identical event IDs.
- Order status drives shipment, payment, return and date fields, so a record
  never contradicts itself (no delivered shipment on a cancelled order, etc).
"""

import math
import random
import string
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from faker import Faker

SCHEMA_VERSION = "1.1"
DEFAULT_CATALOG_SEED = 42

# ---------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------

PRODUCT_CATEGORIES = [
    {"category_id": 1, "category": "Electronics"},
    {"category_id": 2, "category": "Clothing"},
    {"category_id": 3, "category": "Groceries"},
    {"category_id": 4, "category": "Furniture"},
    {"category_id": 5, "category": "Home Appliances"},
    {"category_id": 6, "category": "Sports"},
    {"category_id": 7, "category": "Beauty"},
    {"category_id": 8, "category": "Automotive"},
]

# Cost (USD), weight (kg) and sensible units per category.
CATEGORY_PROFILE = {
    "Electronics": {"cost": (50, 500), "weight": (0.2, 15), "units": ["Piece", "Box"]},
    "Clothing": {"cost": (5, 80), "weight": (0.1, 2), "units": ["Piece", "Pack"]},
    "Groceries": {"cost": (1, 30), "weight": (0.2, 10), "units": ["Kg", "Liter", "Pack", "Box"]},
    "Furniture": {"cost": (40, 500), "weight": (5, 50), "units": ["Piece", "Carton"]},
    "Home Appliances": {"cost": (30, 500), "weight": (2, 40), "units": ["Piece", "Box"]},
    "Sports": {"cost": (10, 200), "weight": (0.3, 20), "units": ["Piece", "Pack", "Box"]},
    "Beauty": {"cost": (3, 60), "weight": (0.05, 2), "units": ["Piece", "Pack", "Box"]},
    "Automotive": {"cost": (10, 400), "weight": (0.5, 50), "units": ["Piece", "Box", "Carton", "Liter"]},
}

SUPPLIER_DEFS = [
    {"supplier_id": 1, "supplier": "GlobalTech Manufacturing", "country": "China",
     "categories": ["Electronics", "Home Appliances", "Automotive"], "lead_time_days": (10, 30)},
    {"supplier_id": 2, "supplier": "EuroFashion Group", "country": "Germany",
     "categories": ["Clothing", "Beauty", "Sports"], "lead_time_days": (4, 14)},
    {"supplier_id": 3, "supplier": "FreshHarvest Ltd", "country": "India",
     "categories": ["Groceries", "Beauty"], "lead_time_days": (2, 10)},
    {"supplier_id": 4, "supplier": "Pacific Home Products", "country": "Japan",
     "categories": ["Furniture", "Home Appliances", "Electronics"], "lead_time_days": (7, 21)},
    {"supplier_id": 5, "supplier": "NorthStar Industries", "country": "USA",
     "categories": ["Automotive", "Sports", "Furniture"], "lead_time_days": (3, 12)},
    {"supplier_id": 6, "supplier": "Universal Goods Ltd", "country": "Bangladesh",
     "categories": ["Clothing", "Groceries", "Sports", "Furniture"], "lead_time_days": (5, 20)},
]

WAREHOUSES = [
    {"warehouse_id": 1, "warehouse": "WH-New-York", "city": "New York", "country": "USA", "lat": 40.71, "lon": -74.01},
    {"warehouse_id": 2, "warehouse": "WH-London", "city": "London", "country": "UK", "lat": 51.51, "lon": -0.13},
    {"warehouse_id": 3, "warehouse": "WH-Tokyo", "city": "Tokyo", "country": "Japan", "lat": 35.68, "lon": 139.69},
    {"warehouse_id": 4, "warehouse": "WH-Dhaka", "city": "Dhaka", "country": "Bangladesh", "lat": 23.81, "lon": 90.41},
    {"warehouse_id": 5, "warehouse": "WH-Berlin", "city": "Berlin", "country": "Germany", "lat": 52.52, "lon": 13.40},
    {"warehouse_id": 6, "warehouse": "WH-Sydney", "city": "Sydney", "country": "Australia", "lat": -33.87, "lon": 151.21},
]

STORES = [
    {"store_id": 1, "store": "New York Central", "city": "New York", "country": "USA",
     "currency": "USD", "lat": 40.71, "lon": -74.01},
    {"store_id": 2, "store": "London Retail Center", "city": "London", "country": "UK",
     "currency": "GBP", "lat": 51.51, "lon": -0.13},
    {"store_id": 3, "store": "Tokyo Shopping Hub", "city": "Tokyo", "country": "Japan",
     "currency": "JPY", "lat": 35.68, "lon": 139.69},
    {"store_id": 4, "store": "Dhaka Mega Store", "city": "Dhaka", "country": "Bangladesh",
     "currency": "BDT", "lat": 23.81, "lon": 90.41},
    {"store_id": 5, "store": "Berlin Shopping Center", "city": "Berlin", "country": "Germany",
     "currency": "EUR", "lat": 52.52, "lon": 13.40},
    {"store_id": 6, "store": "Sydney Retail Hub", "city": "Sydney", "country": "Australia",
     "currency": "AUD", "lat": -33.87, "lon": 151.21},
]

# Static, illustrative rates (units of currency per 1 USD).
CURRENCY_PROFILE = {
    "USD": {"rate": 1.0, "decimals": 2},
    "EUR": {"rate": 0.92, "decimals": 2},
    "GBP": {"rate": 0.79, "decimals": 2},
    "JPY": {"rate": 150.0, "decimals": 0},
    "BDT": {"rate": 120.0, "decimals": 2},
    "AUD": {"rate": 1.52, "decimals": 2},
}

SHIPPING_CARRIERS = ["DHL", "FedEx", "UPS", "Maersk", "BlueDart", "Aramex", "DB Schenker"]
ORDER_STATUSES = ["Pending", "Processing", "Shipped", "Delivered", "Cancelled"]
PAYMENT_METHODS = ["Credit Card", "Debit Card", "Digital Wallet", "Bank Transfer", "Cash on Delivery"]
SALES_CHANNELS = ["Online", "Physical Store", "Mobile App", "Wholesale"]
RETURN_REASONS = [
    "Damaged Product", "Wrong Item", "Defective Product",
    "Customer Changed Mind", "Late Delivery", "Incorrect Size",
]
PO_STATUSES = ["Created", "Approved", "Partially Received", "Completed", "Cancelled"]

# kg CO2e per tonne-km (rough, illustrative)
EMISSION_FACTORS = {"road": 0.1, "air": 0.6, "sea": 0.015}


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------

def _uuid(rng):
    """UUID4 drawn from a seedable RNG."""
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _iso(value):
    return value.isoformat() if value is not None else None


def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_phi = p2 - p1
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


# ---------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------

class RetailDataGenerator:
    def __init__(self, seed=None, catalog_seed=DEFAULT_CATALOG_SEED,
                 product_pool_size=200, customer_pool_size=500):
        # Event-level randomness
        self.rng = random.Random(seed)
        self.fake = Faker()
        if seed is not None:
            self.fake.seed_instance(seed)

        # Catalog (stable across restarts and workers)
        cat_rng = random.Random(catalog_seed)
        cat_fake = Faker()
        cat_fake.seed_instance(catalog_seed)

        self.suppliers = self._build_suppliers(cat_rng, cat_fake)
        self.suppliers_by_id = {s["supplier_id"]: s for s in self.suppliers}
        self.products = self._build_products(cat_rng, cat_fake, product_pool_size)
        self._active_products = [p for p in self.products if p["is_active"]]
        self.customers = self._build_customers(cat_rng, cat_fake, customer_pool_size)

        self._customers_by = defaultdict(list)   # (country, is_wholesale) -> customers
        self._customers_any = defaultdict(list)  # is_wholesale -> customers
        for c in self.customers:
            is_wholesale = c["customer_segment"] == "Wholesale"
            self._customers_by[(c["customer_country"], is_wholesale)].append(c)
            self._customers_any[is_wholesale].append(c)

    # ---------------- catalog builders ----------------

    @staticmethod
    def _build_suppliers(rng, fake):
        suppliers = []
        for d in SUPPLIER_DEFS:
            lo, hi = d["lead_time_days"]
            suppliers.append({
                "supplier_id": d["supplier_id"],
                "supplier": d["supplier"],
                "country": d["country"],
                "categories": d["categories"],
                "email": fake.company_email(),
                "contact": fake.phone_number(),
                "rating": round(rng.uniform(2.5, 5.0), 2),
                "lead_time_days": rng.randint(lo, hi),
            })
        return suppliers

    def _build_products(self, rng, fake, size):
        suppliers_for = defaultdict(list)
        for s in self.suppliers:
            for cat in s["categories"]:
                suppliers_for[cat].append(s)

        products, seen_skus = [], set()
        while len(products) < size:
            category = rng.choice(PRODUCT_CATEGORIES)
            name = category["category"]
            profile = CATEGORY_PROFILE[name]

            sku = fake.bothify("SKU-????-#####", letters=string.ascii_uppercase)
            if sku in seen_skus:
                continue
            seen_skus.add(sku)

            unit_cost = round(rng.uniform(*profile["cost"]), 2)
            products.append({
                "product_id": _uuid(rng),
                "sku": sku,
                "product_name": fake.catch_phrase(),
                "category_id": category["category_id"],
                "product_category": name,
                "brand": fake.company(),
                "product_description": fake.text(max_nb_chars=100),
                "unit_of_measure": rng.choice(profile["units"]),
                "unit_cost": unit_cost,
                "selling_price": round(unit_cost * rng.uniform(1.2, 2.5), 2),
                "product_weight_kg": round(rng.uniform(*profile["weight"]), 2),
                "is_perishable": name == "Groceries",
                "is_active": rng.random() < 0.95,
                "supplier_id": rng.choice(suppliers_for[name])["supplier_id"],
            })
        return products

    @staticmethod
    def _build_customers(rng, fake, size):
        countries = sorted({s["country"] for s in STORES})
        segments = rng.choices(
            ["Regular", "Premium", "Wholesale", "New"], weights=[60, 20, 8, 12], k=size
        )
        return [
            {
                "customer_id": _uuid(rng),
                "customer_name": fake.name(),
                "customer_email": fake.email(),
                "customer_country": rng.choice(countries),
                "customer_segment": segment,
            }
            for segment in segments
        ]

    # ---------------- small helpers ----------------

    @staticmethod
    def _money(amount, currency):
        return float(round(amount, CURRENCY_PROFILE[currency]["decimals"]))

    def _pick_customer(self, channel, country):
        wholesale = channel == "Wholesale"
        pool = self._customers_by.get((country, wholesale))
        if not pool or self.rng.random() < 0.10:
            pool = self._customers_any[wholesale]
        return self.rng.choice(pool)

    def _payment_status(self, order_status, method, returned, sold):
        rng = self.rng
        if returned > 0:
            return "Refunded" if returned >= sold else "Partially Refunded"
        if order_status == "Cancelled":
            return rng.choices(["Refunded", "Failed", "Pending"], weights=[60, 25, 15])[0]
        if order_status == "Pending":
            return rng.choices(["Pending", "Failed"], weights=[85, 15])[0]
        if method == "Cash on Delivery" and order_status != "Delivered":
            return "Pending"
        if order_status == "Processing":
            return rng.choices(["Paid", "Pending"], weights=[80, 20])[0]
        if order_status == "Shipped":
            return rng.choices(["Paid", "Pending"], weights=[95, 5])[0]
        # Delivered
        return "Paid" if method == "Cash on Delivery" else rng.choices(["Paid", "Pending"], weights=[97, 3])[0]

    def _timeline(self, order_status, now):
        """Return (order_date, shipment_date, expected, actual, shipment_status).
        All timestamps are <= now except expected delivery of in-transit orders."""
        rng = self.rng
        processing_h = rng.randint(1, 48)
        delivery_days = rng.randint(1, 15)
        transit_h = delivery_days * 24

        shipment_date = expected = actual = None
        shipment_status = None

        if order_status in ("Pending", "Processing", "Cancelled"):
            max_hours = {"Pending": 3 * 24, "Processing": 5 * 24, "Cancelled": 30 * 24}[order_status]
            order_date = now - timedelta(hours=rng.randint(1, max_hours))
            if order_status != "Cancelled":
                shipment_status = "Pending"

        elif order_status == "Shipped":
            shipment_status = "Delayed" if rng.random() < 0.15 else "In Transit"
            if shipment_status == "In Transit":
                elapsed_h = rng.randint(0, transit_h - 1)            # still before expected date
            else:
                elapsed_h = transit_h + rng.randint(1, 72)           # already past expected date
            order_date = now - timedelta(hours=processing_h + elapsed_h)
            shipment_date = order_date + timedelta(hours=processing_h)
            expected = shipment_date + timedelta(days=delivery_days)

        else:  # Delivered
            shipment_status = "Delivered"
            variance_h = rng.randint(-24, 72)
            total_h = processing_h + transit_h + variance_h
            order_date = now - timedelta(hours=total_h + rng.randint(0, 10 * 24))
            shipment_date = order_date + timedelta(hours=processing_h)
            expected = shipment_date + timedelta(days=delivery_days)
            actual = expected + timedelta(hours=variance_h)

        return order_date, shipment_date, expected, actual, shipment_status

    # ---------------- main record ----------------

    def generate_record(self, now=None):
        rng = self.rng
        fake = self.fake
        now = now or datetime.now(timezone.utc)

        # --- master data (fixed pool) ---
        p = rng.choice(self._active_products)
        supplier = self.suppliers_by_id[p["supplier_id"]]
        product = {k: v for k, v in p.items() if k != "supplier_id"}
        warehouse = rng.choice(WAREHOUSES)
        store = rng.choice(STORES)

        channel = rng.choices(SALES_CHANNELS, weights=[30, 35, 25, 10])[0]
        customer = self._pick_customer(channel, store["country"])
        payment_method = rng.choice(PAYMENT_METHODS)

        currency = store["currency"]
        fx_rate = CURRENCY_PROFILE[currency]["rate"]

        # --- order lifecycle ---
        order_status = rng.choices(ORDER_STATUSES, weights=[10, 15, 20, 50, 5])[0]
        order_date, shipment_date, expected_delivery, actual_delivery, shipment_status = \
            self._timeline(order_status, now)
        has_shipment = shipment_date is not None

        order_quantity = rng.randint(20, 100) if channel == "Wholesale" else rng.randint(1, 20)
        sold_quantity = 0 if order_status == "Cancelled" else order_quantity

        returned_quantity = (
            rng.randint(1, min(sold_quantity, 5))
            if order_status == "Delivered" and rng.random() < 0.12
            else 0
        )
        is_returned = returned_quantity > 0

        # --- inventory ---
        opening_stock = rng.randint(100, 5000)
        received_quantity = rng.randint(0, 1000)
        damaged_quantity = rng.randint(0, 10)
        reserved_quantity = rng.randint(0, 100)
        available_stock = max(
            0,
            opening_stock + received_quantity - sold_quantity
            + returned_quantity - damaged_quantity - reserved_quantity,
        )
        safety_stock = rng.randint(50, 200)
        reorder_point = safety_stock + rng.randint(50, 150)

        if available_stock == 0:
            stock_status = "Out of Stock"
        elif available_stock <= safety_stock:
            stock_status = "Low Stock"
        elif available_stock <= reorder_point:
            stock_status = "Reorder Required"
        else:
            stock_status = "Healthy"
        reorder_quantity = rng.randint(200, 1000) if available_stock <= reorder_point else 0

        # --- financials (store currency) ---
        money = lambda x: self._money(x, currency)  # noqa: E731
        unit_price = money(product["selling_price"] * fx_rate)
        gross_amount = money(order_quantity * unit_price)
        discount_percentage = round(rng.uniform(0, 20), 2)
        discount_amount = money(gross_amount * discount_percentage / 100)
        taxable_amount = money(gross_amount - discount_amount)
        tax_percentage = round(rng.uniform(5, 18), 2)
        tax_amount = money(taxable_amount * tax_percentage / 100)
        shipping_cost = money(rng.uniform(5, 100) * fx_rate)
        total_amount = money(taxable_amount + tax_amount + shipping_cost)
        refund_amount = (
            money(returned_quantity * unit_price * (1 - discount_percentage / 100))
            if is_returned else 0.0
        )
        payment_status = self._payment_status(order_status, payment_method, returned_quantity, sold_quantity)

        # --- purchase order (received qty follows PO status) ---
        po_quantity = rng.randint(100, 2000)
        po_status = rng.choice(PO_STATUSES)
        if po_status in ("Created", "Approved", "Cancelled"):
            po_received = 0
        elif po_status == "Partially Received":
            po_received = rng.randint(1, po_quantity - 1)
        else:
            po_received = po_quantity
        po_date = order_date - timedelta(days=rng.randint(1, 20))

        # --- shipping (only when a shipment exists) ---
        shipment_id = tracking_number = carrier = None
        distance_km = emissions_kg = None
        if has_shipment:
            if warehouse["city"] == store["city"]:
                distance_km = round(rng.uniform(5, 40), 2)
            else:
                great_circle = haversine_km(warehouse["lat"], warehouse["lon"], store["lat"], store["lon"])
                distance_km = round(great_circle * rng.uniform(1.05, 1.25), 2)

            long_haul = distance_km > 2000
            carrier = rng.choice([c for c in SHIPPING_CARRIERS if long_haul or c != "Maersk"])
            mode = "sea" if carrier == "Maersk" else ("air" if distance_km > 1500 else "road")
            tonnes = product["product_weight_kg"] * order_quantity / 1000
            emissions_kg = round(tonnes * distance_km * EMISSION_FACTORS[mode], 2)

            shipment_id = _uuid(rng)
            tracking_number = fake.bothify("TRK-##########")

        # --- forecasting ---
        forecast_demand = rng.randint(50, 1000)
        actual_demand = max(1, round(forecast_demand * rng.uniform(0.7, 1.3)))
        forecast_error = actual_demand - forecast_demand
        forecast_accuracy = round(max(0, 100 - abs(forecast_error) / max(actual_demand, 1) * 100), 2)

        return {
            # Event
            "event_id": _uuid(rng),
            "event_type": "RetailSupplyChainTransaction",
            "event_timestamp": now.isoformat(),
            "transaction_id": _uuid(rng),

            # Order
            "order_id": _uuid(rng),
            "order_line_id": _uuid(rng),
            "order_number": fake.bothify("ORD-########"),
            "order_status": order_status,
            "order_date": order_date.isoformat(),
            "sales_channel": channel,

            # Customer
            **customer,

            # Product
            **product,

            # Supplier
            "supplier_id": supplier["supplier_id"],
            "supplier_name": supplier["supplier"],
            "supplier_country": supplier["country"],
            "supplier_email": supplier["email"],
            "supplier_contact": supplier["contact"],
            "supplier_rating": supplier["rating"],
            "supplier_lead_time_days": supplier["lead_time_days"],

            # Warehouse
            "warehouse_id": warehouse["warehouse_id"],
            "warehouse_name": warehouse["warehouse"],
            "warehouse_city": warehouse["city"],
            "warehouse_country": warehouse["country"],

            # Store
            "store_id": store["store_id"],
            "store_name": store["store"],
            "store_city": store["city"],
            "store_country": store["country"],

            # Inventory (inventory_value is in USD, based on unit_cost)
            "opening_stock": opening_stock,
            "received_quantity": received_quantity,
            "sold_quantity": sold_quantity,
            "returned_quantity": returned_quantity,
            "damaged_quantity": damaged_quantity,
            "reserved_quantity": reserved_quantity,
            "available_stock": available_stock,
            "safety_stock": safety_stock,
            "reorder_point": reorder_point,
            "reorder_quantity": reorder_quantity,
            "stock_status": stock_status,
            "inventory_value": round(available_stock * product["unit_cost"], 2),

            # Purchase order
            "purchase_order_id": _uuid(rng),
            "purchase_order_number": fake.bothify("PO-########"),
            "purchase_order_status": po_status,
            "purchase_order_date": po_date.isoformat(),
            "purchase_order_quantity": po_quantity,
            "purchase_received_quantity": po_received,

            # Sales / financial (store currency; selling_price/unit_cost above are USD)
            "order_quantity": order_quantity,
            "unit_price": unit_price,
            "gross_amount": gross_amount,
            "discount_percentage": discount_percentage,
            "discount_amount": discount_amount,
            "tax_percentage": tax_percentage,
            "tax_amount": tax_amount,
            "shipping_cost": shipping_cost,
            "total_amount": total_amount,
            "currency": currency,
            "fx_rate_to_usd": round(1 / fx_rate, 6),
            "payment_method": payment_method,
            "payment_status": payment_status,

            # Shipment
            "shipment_id": shipment_id,
            "tracking_number": tracking_number,
            "shipping_carrier": carrier,
            "shipment_status": shipment_status,
            "shipment_date": _iso(shipment_date),
            "expected_delivery_date": _iso(expected_delivery),
            "actual_delivery_date": _iso(actual_delivery),
            "shipping_distance_km": distance_km,
            "shipping_emissions_kg": emissions_kg,

            # Returns
            "return_id": _uuid(rng) if is_returned else None,
            "is_returned": is_returned,
            "return_reason": rng.choice(RETURN_REASONS) if is_returned else None,
            "refund_amount": refund_amount,

            # Forecasting
            "forecast_demand": forecast_demand,
            "actual_demand": actual_demand,
            "forecast_error": forecast_error,
            "forecast_accuracy_percentage": forecast_accuracy,

            # Operations
            "batch_id": _uuid(rng),
            "lot_number": fake.bothify("LOT-????-######", letters=string.ascii_uppercase),
            "quality_check_status": rng.choices(["Passed", "Failed", "Pending"], weights=[90, 3, 7])[0],
            "is_temperature_controlled": product["is_perishable"],
            "temperature_celsius": round(rng.uniform(2, 8), 2) if product["is_perishable"] else None,

            # Metadata
            "source_system": rng.choice(["ERP", "WMS", "OMS", "POS", "Supplier API"]),
            "source_region": rng.choice(
                ["North America", "Europe", "Asia Pacific", "Middle East", "South America"]
            ),
            "record_created_at": now.isoformat(),
            "record_updated_at": now.isoformat(),
            "is_deleted": False,
            "schema_version": SCHEMA_VERSION,
        }

    def generate_batch(self, count=10):
        now = datetime.now(timezone.utc)
        return [self.generate_record(now=now) for _ in range(count)]