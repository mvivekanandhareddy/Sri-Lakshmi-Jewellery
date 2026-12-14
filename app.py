"""Sri Lakshmi Jewels — Flask storefront and REST API."""

from __future__ import annotations

import hashlib
import html
import hmac
import json
import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import wraps
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, send_from_directory, session
from PIL import Image, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except ImportError:  # boto3 is optional for local development
    boto3 = None
    BotoCoreError = ClientError = Exception


ROOT = Path(__file__).resolve().parent
LEGACY_DEFAULT_ADMIN_PASSWORD = "DemoAdmin!2026"
PRODUCT_IMAGE_MAX_BYTES = 5 * 1024 * 1024
PRODUCT_IMAGE_MAX_PIXELS = 25_000_000
PRODUCT_IMAGE_FORMATS = {
    "JPEG": ("jpg", "JPEG"),
    "PNG": ("png", "PNG"),
    "WEBP": ("webp", "WEBP"),
}
TABLES = {
    "users": ("userId", "profile"),
    "products": ("productId", "product"),
    "wishlists": ("userId", "productId"),
    "cart": ("userId", "productId"),
    "orders": ("orderId", "createdAt"),
    "coupons": ("couponCode", "couponCode"),
    "quizResults": ("quizId", "userId"),
    "subscribers": ("email", "subscription"),
    "reviews": ("reviewId", "productId"),
}
QUIZ_ANSWERS = [1, 0, 2, 1, 0]
QUIZ_REWARDS = [(2, 5), (3, 10), (4, 15), (5, 20)]
SEARCH_TERMS_BY_CATEGORY = {
    "Necklaces": ["Gold Necklace", "Necklace", "Haram"],
    "Gold Necklaces": ["Gold Necklace", "Necklace", "Haram", "Temple Necklace"],
    "Haram": ["Bridal Haram", "Haram", "Lakshmi Haram"],
    "Bridal Gold Haram": ["Bridal Haram", "Gold Haram", "Haram", "Lakshmi Haram"],
    "Kasu Mala": ["Kasu Mala", "Coin Necklace", "Kasu Haram"],
    "Mango Mala": ["Mango Mala", "Mango Necklace"],
    "Lakshmi Kasu Necklace": ["Lakshmi Kasu", "Lakshmi Necklace", "Coin Necklace"],
    "Antique Gold Jewellery": ["Antique Gold", "Antique Jewellery"],
    "Bridal Choker Sets": ["Bridal Choker", "Choker Set", "Wedding Choker"],
    "Vaddanam (Waist Belt)": ["Vaddanam", "Waist Belt", "Oddiyanam"],
    "Jhumkas and Earrings": ["Jhumka", "Jhumkas", "Earrings"],
    "Bangles": ["Gold Bangles", "Bangle", "Gold Bangle"],
    "Gold Bangles": ["Gold Bangles", "Bangle", "Kada"],
    "Bridal Necklaces": ["Bridal Necklace", "Wedding Necklace", "Gold Necklace"],
    "Jhumkas": ["Jhumka Earrings", "Jhumka", "Temple Jhumka"],
    "Vaddanam / Waist Belts": ["Vaddanam", "Waist Belt", "Bridal Waist Belt"],
    "Gold Waist Belts": ["Vaddanam", "Waist Belt", "Gold Waist Belt", "Bridal Waist Belt"],
    "Temple Jewellery": ["Temple Jewellery"],
    "Gold Earrings": ["Jhumka Earrings", "Jhumka"],
    "Vaddanam (Waist Belts)": ["Vaddanam", "Waist Belt"],
    "Maang Tikka": ["Maang Tikka"],
    "Traditional Haram Sets": ["Bridal Haram", "Haram"],
    "Bridal Jewellery Sets": ["Bridal Jewellery Set"],
    "South Indian Bridal Jewellery Sets": ["South Indian Bridal Set", "Bridal Jewellery Set", "Wedding Set"],
    "Oddiyanam": ["Oddiyanam", "Vaddanam", "Waist Belt"],
    "Traditional Long Chains": ["Long Chain", "Traditional Chain", "Haram"],
    "Gold Rings": ["Gold Ring", "Bridal Ring"],
    "Gold Chains": ["Gold Chain", "Rope Chain", "Box Chain"],
    "Kids Jewellery": ["Kids Jewellery", "Baby Chain", "Kids Bangles"],
}

JEWELLERY_CATEGORIES = [
    "Necklaces", "Haram", "Temple Jewellery", "Bridal Jewellery", "Gold Jewellery",
    "Silver Jewellery", "Antique Jewellery", "Kundan Jewellery", "Polki Jewellery",
    "Jhumkas", "Earrings", "Bangles", "Vaddanam / Waist Belts", "Maang Tikka",
    "Mangalsutra", "Chains", "Rings", "Bracelets", "Anklets", "Nose Pins",
    "Choker Sets", "Necklace Sets", "Bridal Combo Sets", "Kids Jewellery", "Men's Jewellery",
    "Bridal Gold Haram", "Kasu Mala", "Mango Mala", "Lakshmi Kasu Necklace",
    "Antique Gold Jewellery", "Bridal Choker Sets", "Vaddanam (Waist Belt)",
    "Jhumkas and Earrings", "Gold Bangles", "Bridal Necklaces", "Oddiyanam",
    "Traditional Long Chains", "South Indian Bridal Jewellery Sets",
]
MATERIALS = ["22K Gold", "Antique Gold", "Silver", "Kundan", "Polki", "Gold plated", "Pearls"]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def order_with_current_products(
    order: Dict[str, Any],
    quantities: Dict[str, int],
    products: Dict[str, Dict[str, Any]],
    coupon: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    items = [
        {
            **products[product_id],
            "quantity": quantity,
            "lineTotal": int(products[product_id]["price"]) * quantity,
        }
        for product_id, quantity in quantities.items()
    ]
    subtotal = sum(item["lineTotal"] for item in items)
    discount = min(
        subtotal,
        round(subtotal * int(coupon["percent"]) / 100),
    ) if coupon else 0
    result = {
        **order,
        "items": items,
        "subtotal": subtotal,
        "discount": discount,
        "total": subtotal - discount,
        "couponCode": coupon["code"] if coupon else None,
    }
    result["pointsEarned"] = result["total"] // 1000
    return result


def coupon_validation_error(
    coupon: Optional[Dict[str, Any]],
    subtotal: int,
    user_id: Optional[str],
) -> Optional[str]:
    if not coupon:
        return "That coupon code was not recognised."
    try:
        expires_at = coupon.get("expiresAt")
        if expires_at and datetime.fromisoformat(expires_at) < datetime.now(timezone.utc):
            return "This coupon has expired."
        percent = int(coupon.get("percent", 0))
        minimum = int(coupon.get("minOrder", 0))
    except (TypeError, ValueError):
        return "This coupon is not valid."
    if coupon.get("userId") and coupon["userId"] != user_id:
        return "This coupon belongs to another account."
    if subtotal < minimum:
        return "Add a little more to your cart to use this coupon."
    if not 1 <= percent <= 50:
        return "This coupon is not valid."
    if coupon.get("usedBy"):
        return "This coupon has already been used."
    return None


def normalize_dynamodb_value(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: normalize_dynamodb_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize_dynamodb_value(item) for item in value]
    return value


def valid_image_source(value: Any) -> bool:
    if not isinstance(value, str) or not value or len(value) > 2048:
        return False
    if any(ord(character) < 32 for character in value):
        return False
    if value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return True
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(parsed.netloc)
        and parsed.username is None
        and parsed.password is None
    )


class SQLiteStore:
    """Small persistent document store for local development and tests."""

    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS documents "
                "(entity TEXT NOT NULL, pk TEXT NOT NULL, sk TEXT NOT NULL, "
                "payload TEXT NOT NULL, PRIMARY KEY(entity, pk, sk))"
            )

    def get(self, entity: str, pk: str, sk: str) -> Optional[Dict[str, Any]]:
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT payload FROM documents WHERE entity=? AND pk=? AND sk=?",
                (entity, pk, sk),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, entity: str, pk: str, sk: str, item: Dict[str, Any]) -> None:
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO documents(entity,pk,sk,payload) VALUES(?,?,?,?)",
                (entity, pk, sk, json.dumps(item, separators=(",", ":"))),
            )

    def delete(self, entity: str, pk: str, sk: str) -> None:
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "DELETE FROM documents WHERE entity=? AND pk=? AND sk=?",
                (entity, pk, sk),
            )

    def all(self, entity: str) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(
                "SELECT payload FROM documents WHERE entity=?", (entity,)
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def complete_checkout(
        self,
        order: Dict[str, Any],
        quantities: Dict[str, int],
        coupon_code: Optional[str],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        user_id = order.get("userId")
        with sqlite3.connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            products: Dict[str, Dict[str, Any]] = {}
            for product_id, quantity in quantities.items():
                row = connection.execute(
                    "SELECT payload FROM documents WHERE entity='products' AND pk=? AND sk='product'",
                    (product_id,),
                ).fetchone()
                if not row:
                    return None, "A product in your cart is no longer available."
                product = json.loads(row[0])
                try:
                    stock = int(product.get("stock", 0))
                    requested = int(quantity)
                except (TypeError, ValueError):
                    return None, "A product in your cart has invalid stock information."
                if requested < 1 or requested > stock:
                    return None, "Stock changed while you were checking out. Please review your cart."
                products[product_id] = product

            coupon = None
            if coupon_code:
                row = connection.execute(
                    "SELECT payload FROM documents WHERE entity='coupons' AND pk=? AND sk=?",
                    (coupon_code, coupon_code),
                ).fetchone()
                coupon = json.loads(row[0]) if row else None
                subtotal = sum(
                    int(products[product_id]["price"]) * int(quantity)
                    for product_id, quantity in quantities.items()
                )
                error = coupon_validation_error(coupon, subtotal, user_id)
                if error:
                    return None, error

            user = None
            if user_id:
                row = connection.execute(
                    "SELECT payload FROM documents WHERE entity='users' AND pk=? AND sk='profile'",
                    (user_id,),
                ).fetchone()
                if not row:
                    return None, "Your account could not be verified. Please sign in again."
                user = json.loads(row[0])

            completed_order = order_with_current_products(order, quantities, products, coupon)
            for product_id, product in products.items():
                product["stock"] = int(product["stock"]) - int(quantities[product_id])
                connection.execute(
                    "INSERT OR REPLACE INTO documents(entity,pk,sk,payload) VALUES('products',?,'product',?)",
                    (product_id, json.dumps(product, separators=(",", ":"))),
                )
            if coupon:
                coupon["usedBy"] = user_id or completed_order["orderId"]
                coupon["orderId"] = completed_order["orderId"]
                connection.execute(
                    "INSERT OR REPLACE INTO documents(entity,pk,sk,payload) VALUES('coupons',?,?,?)",
                    (coupon_code, coupon_code, json.dumps(coupon, separators=(",", ":"))),
                )
            if user_id and user:
                user["points"] = int(user.get("points", 0)) + completed_order["pointsEarned"]
                connection.execute(
                    "INSERT OR REPLACE INTO documents(entity,pk,sk,payload) VALUES('users',?,'profile',?)",
                    (user_id, json.dumps(user, separators=(",", ":"))),
                )
                for product_id in quantities:
                    connection.execute(
                        "DELETE FROM documents WHERE entity='cart' AND pk=? AND sk=?",
                        (user_id, product_id),
                    )
            connection.execute(
                "INSERT INTO documents(entity,pk,sk,payload) VALUES('orders',?,?,?)",
                (
                    completed_order["orderId"],
                    completed_order["createdAt"],
                    json.dumps(completed_order, separators=(",", ":")),
                ),
            )
            connection.commit()
        return completed_order, None

    def transition_order(
        self,
        order: Dict[str, Any],
        status: str,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        with sqlite3.connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT payload FROM documents WHERE entity='orders' AND pk=? AND sk=?",
                (order["orderId"], order["createdAt"]),
            ).fetchone()
            if not row:
                return None, "Order not found."
            current = json.loads(row[0])
            if current.get("status") in ("Cancelled", "Delivered") and status != current.get("status"):
                return None, "This order status cannot be changed."
            if status == "Cancelled" and current.get("status") not in ("Processing", "Confirmed", "Packed", "Shipped"):
                return None, "This order can no longer be cancelled."
            if current.get("status") in ("Processing", "Confirmed") and status == "Cancelled":
                for item in current.get("items", []):
                    product_id = item.get("id")
                    product_row = connection.execute(
                        "SELECT payload FROM documents WHERE entity='products' AND pk=? AND sk='product'",
                        (product_id,),
                    ).fetchone()
                    if product_row:
                        product = json.loads(product_row[0])
                        product["stock"] = int(product.get("stock", 0)) + int(item["quantity"])
                        connection.execute(
                            "INSERT OR REPLACE INTO documents(entity,pk,sk,payload) VALUES('products',?,'product',?)",
                            (product_id, json.dumps(product, separators=(",", ":"))),
                        )
            current["status"] = status
            connection.execute(
                "INSERT OR REPLACE INTO documents(entity,pk,sk,payload) VALUES('orders',?,?,?)",
                (
                    current["orderId"],
                    current["createdAt"],
                    json.dumps(current, separators=(",", ":")),
                ),
            )
            connection.commit()
        return current, None


class DynamoStore:
    """Document store backed by one DynamoDB table per logical entity."""

    def __init__(self, table_name: str, region: str) -> None:
        if boto3 is None:
            raise RuntimeError("DynamoDB mode requires boto3. Install requirements.txt.")
        dynamodb = boto3.resource("dynamodb", region_name=region)
        self.client = dynamodb.meta.client
        self.tables = {
            entity: dynamodb.Table(table_name + entity.title().replace("_", ""))
            for entity in TABLES
        }
        for table in self.tables.values():
            self._ensure_table(dynamodb, table.name)

    @staticmethod
    def _ensure_table(dynamodb: Any, table_name: str) -> None:
        try:
            dynamodb.meta.client.describe_table(TableName=table_name)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
                raise
            dynamodb.create_table(
                TableName=table_name,
                KeySchema=[
                    {"AttributeName": "pk", "KeyType": "HASH"},
                    {"AttributeName": "sk", "KeyType": "RANGE"},
                ],
                AttributeDefinitions=[
                    {"AttributeName": "pk", "AttributeType": "S"},
                    {"AttributeName": "sk", "AttributeType": "S"},
                ],
                BillingMode="PAY_PER_REQUEST",
            )
            dynamodb.Table(table_name).wait_until_exists()

    def get(self, entity: str, pk: str, sk: str) -> Optional[Dict[str, Any]]:
        response = self.tables[entity].get_item(Key={"pk": pk, "sk": sk})
        item = response.get("Item")
        return item.get("data") if item else None

    def put(self, entity: str, pk: str, sk: str, item: Dict[str, Any]) -> None:
        self.tables[entity].put_item(
            Item={"pk": pk, "sk": sk, "data": normalize_dynamodb_value(item)}
        )

    def delete(self, entity: str, pk: str, sk: str) -> None:
        self.tables[entity].delete_item(Key={"pk": pk, "sk": sk})

    def all(self, entity: str) -> List[Dict[str, Any]]:
        response = self.tables[entity].scan()
        items = [record["data"] for record in response.get("Items", [])]
        while response.get("LastEvaluatedKey"):
            response = self.tables[entity].scan(
                ExclusiveStartKey=response["LastEvaluatedKey"],
            )
            items.extend(record["data"] for record in response.get("Items", []))
        return items

    def complete_checkout(
        self,
        order: Dict[str, Any],
        quantities: Dict[str, int],
        coupon_code: Optional[str],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        user_id = order.get("userId")
        products: Dict[str, Dict[str, Any]] = {}
        actions = []
        for product_id, quantity in quantities.items():
            product = self.get("products", product_id, "product")
            if not product:
                return None, "A product in your cart is no longer available."
            try:
                stock = int(product.get("stock", 0))
                requested = int(quantity)
            except (TypeError, ValueError):
                return None, "A product in your cart has invalid stock information."
            if requested < 1 or requested > stock:
                return None, "Stock changed while you were checking out. Please review your cart."
            products[product_id] = product
            actions.append({
                "Update": {
                    "TableName": self.tables["products"].name,
                    "Key": {"pk": {"S": product_id}, "sk": {"S": "product"}},
                    "UpdateExpression": "SET #data.#stock = #data.#stock - :quantity",
                    "ConditionExpression": "attribute_exists(#data.#stock) AND #data.#stock >= :quantity",
                    "ExpressionAttributeNames": {"#data": "data", "#stock": "stock"},
                    "ExpressionAttributeValues": {":quantity": {"N": str(requested)}},
                }
            })
            if user_id:
                actions.append({
                    "Delete": {
                        "TableName": self.tables["cart"].name,
                        "Key": {"pk": {"S": user_id}, "sk": {"S": product_id}},
                    }
                })

        coupon = self.get("coupons", coupon_code, coupon_code) if coupon_code else None
        subtotal = sum(
            int(products[product_id]["price"]) * int(quantity)
            for product_id, quantity in quantities.items()
        )
        error = coupon_validation_error(coupon, subtotal, user_id) if coupon_code else None
        if error:
            return None, error
        completed_order = order_with_current_products(order, quantities, products, coupon)

        if coupon:
            now = utc_now()
            actions.append({
                "Update": {
                    "TableName": self.tables["coupons"].name,
                    "Key": {"pk": {"S": coupon_code}, "sk": {"S": coupon_code}},
                    "UpdateExpression": "SET #data.#used = :used, #data.#order = :order",
                    "ConditionExpression": (
                        "attribute_exists(pk) AND attribute_not_exists(#data.#used) "
                        "AND (attribute_not_exists(#data.#expires) OR #data.#expires > :now)"
                    ),
                    "ExpressionAttributeNames": {
                        "#data": "data", "#used": "usedBy", "#order": "orderId",
                        "#expires": "expiresAt",
                    },
                    "ExpressionAttributeValues": {
                        ":used": {"S": user_id or completed_order["orderId"]},
                        ":order": {"S": completed_order["orderId"]},
                        ":now": {"S": now},
                    },
                }
            })
        if user_id:
            actions.append({
                "Update": {
                    "TableName": self.tables["users"].name,
                    "Key": {"pk": {"S": user_id}, "sk": {"S": "profile"}},
                    "UpdateExpression": "SET #data.#points = #data.#points + :earned",
                    "ConditionExpression": "attribute_exists(#data.#points)",
                    "ExpressionAttributeNames": {"#data": "data", "#points": "points"},
                    "ExpressionAttributeValues": {
                        ":earned": {"N": str(completed_order["pointsEarned"])},
                    },
                }
            })
        actions.append({
            "Put": {
                "TableName": self.tables["orders"].name,
                "Item": {
                    "pk": {"S": completed_order["orderId"]},
                    "sk": {"S": completed_order["createdAt"]},
                    "data": {
                        "M": {
                            key: self._serialize_value(value)
                            for key, value in normalize_dynamodb_value(completed_order).items()
                        }
                    },
                },
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        })
        if len(actions) > 100:
            return None, "Please reduce the number of different products in your cart before checking out."
        try:
            self.client.transact_write_items(TransactItems=actions)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                return None, "Stock or coupon availability changed during checkout. Please review your cart."
            raise
        return completed_order, None

    @staticmethod
    def _serialize_value(value: Any) -> Dict[str, Any]:
        from boto3.dynamodb.types import TypeSerializer

        return TypeSerializer().serialize(value)

    def transition_order(
        self,
        order: Dict[str, Any],
        status: str,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        actions = []
        if order.get("status") in ("Cancelled", "Delivered") and status != order.get("status"):
            return None, "This order status cannot be changed."
        if status == "Cancelled" and order.get("status") not in ("Processing", "Confirmed", "Packed", "Shipped"):
            return None, "This order can no longer be cancelled."
        if order.get("status") in ("Processing", "Confirmed") and status == "Cancelled":
            for item in order.get("items", []):
                actions.append({
                    "Update": {
                        "TableName": self.tables["products"].name,
                        "Key": {"pk": {"S": item["id"]}, "sk": {"S": "product"}},
                        "UpdateExpression": "SET #data.#stock = #data.#stock + :quantity",
                        "ConditionExpression": "attribute_exists(#data.#stock)",
                        "ExpressionAttributeNames": {"#data": "data", "#stock": "stock"},
                        "ExpressionAttributeValues": {
                            ":quantity": {"N": str(int(item["quantity"]))},
                        },
                    }
                })
        actions.append({
            "Update": {
                "TableName": self.tables["orders"].name,
                "Key": {"pk": {"S": order["orderId"]}, "sk": {"S": order["createdAt"]}},
                "UpdateExpression": "SET #data.#status = :status",
                "ConditionExpression": "#data.#status = :old_status",
                "ExpressionAttributeNames": {"#data": "data", "#status": "status"},
                "ExpressionAttributeValues": {
                    ":status": {"S": status},
                    ":old_status": {"S": order["status"]},
                },
            }
        })
        try:
            self.client.transact_write_items(TransactItems=actions)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                return None, "Order status changed. Refresh and try again."
            raise
        updated = {**order, "status": status}
        return updated, None


def product_seed() -> List[Dict[str, Any]]:
    entries = [
        ("Temple Lakshmi Bridal Haaram", "Temple Jewellery", "Antique Gold", "Lakshmi kasu haram", 48500, "A statement long haaram with Lakshmi motifs and antique gold finish.", "photo-1611652022419-a9419f74343d", 36.5),
        ("Lakshmi Kasu Coin Haram", "Haram", "22K Gold", "Coin necklace", 63800, "Layered kasu coins and a traditional Lakshmi pendant for weddings.", "photo-1617038220319-276d3cfab638", 42.0),
        ("Antique Mango Mala", "Necklaces", "Antique Gold", "Mango mala", 32400, "Hand-finished mango motifs inspired by temple art.", "photo-1617038220319-276d3cfab638", 28.2),
        ("Guttapusalu Pearl Necklace", "Necklaces", "Pearls", "Guttapusalu", 45200, "Traditional clustered pearl necklace with emerald accents.", "photo-1630019852942-f89202989a59", 31.0),
        ("Palakka Emerald Mala", "Necklaces", "22K Gold", "Palakka mala", 37900, "Leaf-shaped palakka stones set in a graceful necklace.", "photo-1611652022419-a9419f74343d", 24.8),
        ("Nakshi Temple Jhumkas", "Jhumkas", "Antique Gold", "Traditional jhumkas", 18900, "Bell-shaped temple jhumkas with intricate nakshi work.", "photo-1630019852942-f89202989a59", 18.5),
        ("Kemp Stone Temple Jhumka Pair", "Earrings", "Antique Gold", "Kemp earrings", 16500, "Ruby kemp stones and pearls in a traditional silhouette.", "photo-1617038220319-276d3cfab638", 14.2),
        ("Kemp Stone Vanki Bangles", "Bangles", "Antique Gold", "Temple bangles", 26750, "Red kemp stones meet a traditional vanki bangle profile.", "photo-1611652022419-a9419f74343d", 32.0),
        ("Floral Nakshi Kada Pair", "Bangles", "22K Gold", "Gold bangles", 29800, "Statement kadas adorned with fine floral engraving.", "photo-1617038220319-276d3cfab638", 38.5),
        ("Minimal Daily-Wear Gold Chain", "Chains", "22K Gold", "Contemporary chain", 21900, "A fine everyday chain for simple modern styling.", "photo-1630019852942-f89202989a59", 8.2),
        ("Modern Pearl Bracelet", "Bracelets", "Pearls", "Modern bracelet", 9800, "A contemporary bracelet with pearls and gold accents.", "photo-1611652022419-a9419f74343d", 6.5),
        ("Contemporary Gold Fashion Ring", "Rings", "Gold plated", "Fashion ring", 6200, "A polished modern ring for everyday occasions.", "photo-1617038220319-276d3cfab638", 4.1),
        ("Peacock Bridal Vaddanam", "Vaddanam / Waist Belts", "Antique Gold", "Bridal waist belt", 76900, "A sculpted peacock waist belt with floral detailing.", "photo-1617038220319-276d3cfab638", 68.0),
        ("Mango Motif Vaddanam", "Vaddanam / Waist Belts", "Antique Gold", "Waist belt", 68400, "Repeating mango motifs with ruby-coloured accents.", "photo-1611652022419-a9419f74343d", 62.4),
        ("Ruby Chandbali Maang Tikka", "Maang Tikka", "Kundan", "Bridal head accessory", 14200, "A ruby chandbali maang tikka with pearl chain.", "photo-1630019852942-f89202989a59", 7.8),
        ("Kundan Bridal Maang Tikka", "Maang Tikka", "Kundan", "Head accessory", 11900, "A kundan centrepiece with an elegant pearl chain.", "photo-1617038220319-276d3cfab638", 6.9),
        ("Muhurtham Complete Bridal Set", "Bridal Combo Sets", "Kundan", "Complete bridal set", 92500, "A coordinated bridal necklace, earrings and headpiece set.", "photo-1611652022419-a9419f74343d", 88.0),
        ("Ananya Antique Bridal Set", "Bridal Jewellery", "Antique Gold", "Bridal set", 81900, "Antique necklace and earrings inspired by royal South Indian brides.", "photo-1617038220319-276d3cfab638", 74.5),
        ("Classic South Indian Choker", "Choker Sets", "Antique Gold", "Bridal choker", 41200, "A close-fitting traditional choker with stonework.", "photo-1630019852942-f89202989a59", 26.0),
        ("Goddess Lakshmi Necklace", "Temple Jewellery", "Antique Gold", "Temple necklace", 37900, "A detailed Lakshmi pendant with antique finish.", "photo-1617038220319-276d3cfab638", 22.6),
        ("Pearl Layered Bridal Haram", "Haram", "Pearls", "Bridal haram", 55200, "A layered haram finished with delicate pearl details.", "photo-1611652022419-a9419f74343d", 45.2),
        ("Heritage Kasu Haram Set", "Haram", "Antique Gold", "Lakshmi kasu haram", 63800, "Layered kasu coins and a traditional pendant for celebrations.", "photo-1617038220319-276d3cfab638", 48.8),
        ("Traditional Silver Anklets", "Anklets", "Silver", "Anklets", 8900, "Engraved silver anklets with soft bells.", "photo-1630019852942-f89202989a59", 58.0),
        ("Silver Nose Pin with Pearl", "Nose Pins", "Silver", "Nose pin", 2100, "A delicate silver nose pin with a pearl accent.", "photo-1611652022419-a9419f74343d", 1.2),
        ("Diamond-Style Minimal Mangalsutra", "Mangalsutra", "Gold plated", "Mangalsutra", 16800, "A modern mangalsutra with a South Indian pendant profile.", "photo-1617038220319-276d3cfab638", 9.4),
        ("Kids Gold-Plated Peacock Bangles", "Kids Jewellery", "Gold plated", "Kids bangles", 4800, "Lightweight peacock bangles made for young celebrations.", "photo-1630019852942-f89202989a59", 12.0),
        ("Men's Antique Gold Chain", "Men's Jewellery", "Antique Gold", "Men's chain", 24500, "A bold antique gold chain with a temple-inspired clasp.", "photo-1611652022419-a9419f74343d", 20.2),
        ("Polki Peacock Necklace Set", "Polki Jewellery", "Polki", "Polki necklace set", 58400, "A polished Polki set featuring a peacock centrepiece.", "photo-1617038220319-276d3cfab638", 38.0),
        ("Kundan Mango Mala Necklace Set", "Kundan Jewellery", "Kundan", "Kundan necklace set", 49600, "Mango motifs in Kundan setting with matching earrings.", "photo-1630019852942-f89202989a59", 34.0),
        ("Bridal Diamond-Effect Necklace Set", "Necklace Sets", "Gold plated", "Bridal necklace set", 34900, "A crystal necklace set with an elegant bridal finish.", "photo-1611652022419-a9419f74343d", 29.0),
        ("Antique Lakshmi Coin Chain", "Antique Jewellery", "Antique Gold", "Coin chain", 28800, "A compact Lakshmi coin chain in antique finish.", "photo-1617038220319-276d3cfab638", 19.6),
    ]
    entries.extend([
        ("Kanchipuram Temple Necklace", "Gold Necklaces", "22K Gold", "Temple necklace", 78400, "A sculpted temple necklace with a central Lakshmi pendant and fine granulation.", "", 34.8),
        ("Lakshmi Kasu Heritage Haram", "Gold Necklaces", "22K Gold", "Lakshmi kasu haram", 96800, "A long coin haram finished with a traditional Lakshmi motif for muhurtham wear.", "", 42.6),
        ("Mango Motif Gold Mala", "Gold Necklaces", "22K Gold", "Mango mala", 72600, "Articulated mango motifs create a graceful heirloom-inspired necklace.", "", 31.2),
        ("Antique Kasu Coin Necklace", "Gold Necklaces", "Antique Gold", "Kasu mala", 64900, "A close-set row of antique-finish coins with a finely detailed clasp.", "", 28.7),
        ("Pearl Guttapusalu Necklace", "Gold Necklaces", "22K Gold", "Guttapusalu necklace", 83500, "A layered gold necklace with pearl drops inspired by classic Guttapusalu work.", "", 36.1),
        ("Palakka Leaf Gold Necklace", "Gold Necklaces", "22K Gold", "Palakka mala", 69200, "Leaf-shaped settings and polished gold links bring a soft traditional sparkle.", "", 25.4),
        ("Ruby Kemp Bridal Choker", "Gold Necklaces", "Antique Gold", "Kemp choker", 57800, "A rich ruby-red kemp choker with sculpted floral gold detailing.", "", 22.9),
        ("Classic Coin Collar Necklace", "Gold Necklaces", "22K Gold", "Coin necklace", 51600, "A versatile collar necklace of small coin motifs for festive styling.", "", 19.8),

        ("Temple Bell Jhumka Earrings", "Gold Earrings", "Antique Gold", "Jhumka earrings", 24800, "Bell-shaped jhumkas with hand-detailed temple-inspired borders.", "", 12.4),
        ("Ruby Chandbali Gold Earrings", "Gold Earrings", "22K Gold", "Chandbali earrings", 32600, "Crescent-shaped earrings set with ruby-coloured stones and tiny gold drops.", "", 15.1),
        ("Lakshmi Stud Gold Earrings", "Gold Earrings", "22K Gold", "Temple studs", 18400, "Compact Lakshmi studs with a secure push-back fitting for celebratory wear.", "", 7.6),
        ("Pearl Cascade Hanging Earrings", "Gold Earrings", "22K Gold", "Hanging earrings", 28900, "A graceful gold frame finished with a soft cascade of pearl drops.", "", 11.8),
        ("Antique Peacock Jhumkas", "Gold Earrings", "Antique Gold", "Peacock jhumkas", 31200, "Peacock scrollwork and granulated bells give these jhumkas heirloom character.", "", 14.6),
        ("Mango Motif Drop Earrings", "Gold Earrings", "22K Gold", "Mango drop earrings", 21900, "Light-catching mango-shaped drops with a polished 22K gold finish.", "", 8.9),
        ("Kemp Stone Bridal Earrings", "Gold Earrings", "Antique Gold", "Kemp bridal earrings", 36700, "A statement bridal pair with deep red kemp stones and delicate beadwork.", "", 17.2),
        ("Everyday Floral Gold Studs", "Gold Earrings", "22K Gold", "Gold studs", 12600, "Petite floral studs designed for comfortable everyday occasions.", "", 5.3),

        ("Nakshi Heritage Gold Bangles", "Gold Bangles", "22K Gold", "Traditional bangles", 58900, "A pair of engraved gold bangles with fine nakshi floral work.", "", 24.8),
        ("Antique Lakshmi Bridal Bangles", "Gold Bangles", "Antique Gold", "Antique bangles", 73400, "Lakshmi motifs and an antique finish make this pair a bridal favourite.", "", 31.5),
        ("Classic Smooth Gold Kada", "Gold Bangles", "22K Gold", "Gold kada", 42600, "A smooth, rounded kada with a secure hinged clasp and understated polish.", "", 18.6),
        ("Ruby Vanki Wedding Bangles", "Gold Bangles", "22K Gold", "Bridal bangles", 81200, "Traditional vanki curves meet ruby-coloured accents in a wedding-ready pair.", "", 35.2),
        ("Mango Link Gold Bangle Pair", "Gold Bangles", "22K Gold", "Mango bangles", 66700, "Interlocking mango motifs create texture while keeping a balanced profile.", "", 27.1),
        ("Peacock Antique Gold Kadas", "Gold Bangles", "Antique Gold", "Peacock kada", 75800, "Raised peacock details and a warm antique finish define these statement kadas.", "", 32.4),
        ("Filigree Openable Gold Bangles", "Gold Bangles", "22K Gold", "Filigree bangles", 54300, "Fine openwork filigree on a hinged frame for an easy, elegant fit.", "", 22.3),
        ("Kemp Stone Bridal Kada Pair", "Gold Bangles", "Antique Gold", "Kemp bridal kada", 89500, "Bold kemp stones sit within sculpted gold borders for bridal celebrations.", "", 38.7),

        ("Floral Diamond Gold Ring", "Gold Rings", "22K Gold", "Diamond gold ring", 40000, "A floral gold setting with a bright centre stone and tapered shoulders.", "", 5.8),
        ("Traditional Bridal Vanki Ring", "Gold Rings", "22K Gold", "Bridal ring", 29600, "A vanki-inspired finger ring with delicate temple-style engraving.", "", 4.9),
        ("Daily Wear Beaded Gold Band", "Gold Rings", "22K Gold", "Daily wear ring", 16800, "A slim gold band with subtle bead detailing for everyday comfort.", "", 3.2),
        ("Ruby Halo Gold Engagement Ring", "Gold Rings", "22K Gold", "Ruby gold ring", 41200, "A ruby-coloured centre stone framed by a polished gold halo.", "", 5.1),
        ("Antique Nakshi Couple Ring", "Gold Rings", "Antique Gold", "Nakshi ring", 24300, "A sculpted antique-finish ring with fine nakshi detailing across the band.", "", 4.4),
        ("Minimal Twist Gold Ring", "Gold Rings", "22K Gold", "Modern gold ring", 19500, "Two flowing gold lines meet in a light, contemporary ring silhouette.", "", 3.8),
        ("Kemp Floral Gold Cocktail Ring", "Gold Rings", "22K Gold", "Kemp cocktail ring", 33700, "Ruby and green accents add colour to this floral occasion ring.", "", 6.3),
        ("Classic Signet Gold Ring", "Gold Rings", "22K Gold", "Signet ring", 22100, "A softly rounded signet face with clean lines and a comfortable inner band.", "", 4.7),

        ("Rope Twist Gold Chain", "Gold Chains", "22K Gold", "Rope chain", 31800, "A finely twisted rope chain that catches light with every movement.", "", 10.2),
        ("Everyday Box Link Gold Chain", "Gold Chains", "22K Gold", "Box chain", 28600, "Neat box links create a smooth, durable chain for daily styling.", "", 9.4),
        ("South Indian Filigree Chain", "Gold Chains", "22K Gold", "Traditional chain", 45200, "Traditional filigree links add handcrafted detail to a classic gold chain.", "", 14.8),
        ("Fine Cable Gold Chain", "Gold Chains", "22K Gold", "Cable chain", 19400, "A delicate cable-link chain with a polished clasp and versatile length.", "", 6.7),
        ("Antique Bead Link Gold Chain", "Gold Chains", "Antique Gold", "Beaded chain", 37900, "Small antique-finish beads alternate with smooth links for a heritage look.", "", 12.6),
        ("Double Layer Gold Rope Chain", "Gold Chains", "22K Gold", "Layered rope chain", 53600, "Two fine rope strands create a layered look in one easy-to-wear chain.", "", 17.1),
        ("Classic Curb Link Gold Chain", "Gold Chains", "22K Gold", "Curb chain", 41800, "Interlocking curb links make a bold yet comfortable traditional chain.", "", 13.5),
        ("Petite Pendant Box Gold Chain", "Gold Chains", "22K Gold", "Pendant chain", 23700, "A petite box chain finished with a small gold floral pendant.", "", 7.9),

        ("Muhurtham Temple Bridal Set", "Bridal Jewellery Sets", "Antique Gold", "Temple bridal set", 148000, "A coordinated temple necklace and earring set with a sculpted Lakshmi centrepiece.", "", 78.4),
        ("Lakshmi Kasu Wedding Set", "Bridal Jewellery Sets", "22K Gold", "Kasu bridal set", 172000, "Layered kasu necklaces and matching earrings form a complete wedding look.", "", 91.2),
        ("Ruby Kemp Grand Bridal Set", "Bridal Jewellery Sets", "Antique Gold", "Kemp bridal set", 126000, "A ruby kemp necklace, matching jhumkas and a coordinated pendant detail.", "", 68.7),
        ("Mango Mala Bridal Collection", "Bridal Jewellery Sets", "22K Gold", "Mango bridal set", 139000, "A mango-motif necklace with matching drops, designed for South Indian ceremonies.", "", 74.3),
        ("Pearl Guttapusalu Bridal Set", "Bridal Jewellery Sets", "22K Gold", "Pearl bridal set", 119000, "A pearl-edged Guttapusalu necklace paired with elegant gold earrings.", "", 63.8),
        ("Antique Peacock Wedding Set", "Bridal Jewellery Sets", "Antique Gold", "Peacock bridal set", 158000, "Peacock carving and antique gold details bring a regal finish to this set.", "", 82.6),
        ("Kundan Meenakari Bridal Set", "Bridal Jewellery Sets", "Kundan", "Kundan bridal set", 112000, "A colourful Kundan necklace and earring pairing with traditional meenakari accents.", "", 58.9),
        ("Heritage Choker and Haram Set", "Bridal Jewellery Sets", "22K Gold", "Choker and haram set", 186000, "A close-fitting choker and long haram styled together for a complete bridal look.", "", 96.5),

        ("Peacock Nakshi Vaddanam", "Gold Waist Belts", "Antique Gold", "Vaddanam", 138000, "A traditional waist belt with sculpted peacock panels and secure side hooks.", "", 72.8),
        ("Lakshmi Kasu Bridal Vaddanam", "Gold Waist Belts", "22K Gold", "Kasu waist belt", 164000, "A row of Lakshmi kasu motifs creates a striking bridal waist ornament.", "", 84.6),
        ("Mango Motif Gold Waist Belt", "Gold Waist Belts", "22K Gold", "Mango waist belt", 126000, "Linked mango motifs form a flexible waist belt with an ornate centre.", "", 66.3),
        ("Ruby Kemp Temple Vaddanam", "Gold Waist Belts", "Antique Gold", "Temple waist belt", 152000, "Ruby-coloured stones and temple relief work make a ceremonial vaddanam.", "", 79.5),
        ("Floral Nakshi Gold Vaddanam", "Gold Waist Belts", "22K Gold", "Nakshi vaddanam", 117000, "An adjustable belt with repeating floral nakshi panels and a smooth lining.", "", 61.7),
        ("Classic Lakshmi Bridal Belt", "Gold Waist Belts", "Antique Gold", "Lakshmi waist belt", 178000, "A broad Lakshmi centrepiece and articulated gold links anchor this bridal belt.", "", 93.4),
        ("Pearl Drop Gold Waist Belt", "Gold Waist Belts", "22K Gold", "Pearl waist belt", 109000, "A graceful gold belt finished with small pearl drops along the lower edge.", "", 56.8),
        ("Heritage Coin Motif Vaddanam", "Gold Waist Belts", "22K Gold", "Coin vaddanam", 145000, "Coin medallions and a finely worked clasp lend a classic South Indian finish.", "", 76.2),

        ("Tiny Star Baby Gold Chain", "Kids Jewellery", "22K Gold", "Baby chain", 12800, "A lightweight baby chain with a smooth star charm and child-safe rounded links.", "", 4.1),
        ("Little Lakshmi Kids Bangles", "Kids Jewellery", "22K Gold", "Kids bangles", 21600, "A petite pair of smooth gold bangles with a small Lakshmi motif.", "", 7.3),
        ("Mini Floral Kids Gold Earrings", "Kids Jewellery", "22K Gold", "Kids earrings", 11400, "Small floral gold earrings with secure screw backs for a comfortable fit.", "", 2.8),
        ("Baby Pearl Drop Gold Chain", "Kids Jewellery", "22K Gold", "Baby pendant chain", 15900, "A fine baby chain with a tiny pearl-accented gold pendant.", "", 4.7),
        ("Tiny Peacock Kids Kada Pair", "Kids Jewellery", "22K Gold", "Kids kada", 23800, "Lightweight openable kadas with a petite peacock detail and rounded edges.", "", 8.1),
        ("Little Mango Gold Studs", "Kids Jewellery", "22K Gold", "Kids gold studs", 9200, "Tiny mango-shaped studs with smooth edges and secure screw-back fittings.", "", 2.2),
        ("Baby Bead Gold Bracelet", "Kids Jewellery", "22K Gold", "Baby bracelet", 13700, "A delicate gold bracelet with polished beads and a secure adjustable clasp.", "", 3.8),
        ("Tiny Temple Kids Pendant Set", "Kids Jewellery", "22K Gold", "Kids pendant set", 18900, "A petite temple pendant and matching light chain sized for young wearers.", "", 5.4),

        ("Rajwadi Lakshmi Gold Bridal Haram", "Bridal Gold Haram", "22K Gold", "Long bridal haram", 124000, "A ceremonial long haram with a Lakshmi centrepiece, ruby accents and fine coin detailing.", "", 58.2),
        ("Ruby Peacock Bridal Gold Haram", "Bridal Gold Haram", "Antique Gold", "Peacock bridal haram", 138000, "Antique peacock panels and deep ruby-coloured stones create a statement bridal silhouette.", "", 64.7),
        ("Lakshmi Kasu Heritage Mala", "Kasu Mala", "22K Gold", "Kasu coin mala", 72500, "A close-set string of Lakshmi kasu coins finished with a traditional clasp.", "", 32.6),
        ("Twin Row Kasu Coin Mala", "Kasu Mala", "Antique Gold", "Double kasu mala", 89400, "Two graceful rows of antique-finish coins bring heirloom character to festive wear.", "", 40.3),
        ("Antique Mango Motif Mala", "Mango Mala", "Antique Gold", "Mango motif mala", 68200, "Hand-finished mango links form a flexible mala with a sculpted centre drop.", "", 29.4),
        ("Ruby Mango Temple Mala", "Mango Mala", "22K Gold", "Kemp mango mala", 81700, "Classic mango motifs with ruby-coloured kemp details inspired by temple craft.", "", 35.8),
        ("Lakshmi Kasu Pendant Necklace", "Lakshmi Kasu Necklace", "22K Gold", "Lakshmi kasu necklace", 59300, "A Lakshmi pendant anchors a delicate line of coin motifs for weddings and celebrations.", "", 25.7),
        ("Antique Lakshmi Coin Necklace", "Lakshmi Kasu Necklace", "Antique Gold", "Coin pendant necklace", 64800, "Detailed Lakshmi coins and a sculpted pendant give this necklace a rich antique finish.", "", 28.9),
        ("Antique Temple Coin Necklace", "Antique Gold Jewellery", "Antique Gold", "Temple coin necklace", 74800, "Temple-inspired coin work and a warm antique finish create a graceful occasion piece.", "", 33.4),
        ("Peacock Nakshi Antique Gold Set", "Antique Gold Jewellery", "Antique Gold", "Nakshi jewellery set", 109000, "A coordinated necklace and earring set with raised peacock and floral nakshi work.", "", 52.1),
        ("Ruby Kemp Bridal Choker Set", "Bridal Choker Sets", "Antique Gold", "Kemp bridal choker set", 96700, "A ruby kemp choker paired with matching drops for a richly traditional bridal look.", "", 42.8),
        ("Pearl Temple Bridal Choker Set", "Bridal Choker Sets", "22K Gold", "Pearl temple choker set", 88200, "Temple relief details and pearl drops make this choker set elegant for muhurtham wear.", "", 38.6),
        ("Mayura Bridal Vaddanam", "Vaddanam (Waist Belt)", "Antique Gold", "Peacock waist belt", 154000, "Sculpted mayura panels and articulated links create a traditional bridal waist belt.", "", 75.3),
        ("Lakshmi Motif Wedding Waist Belt", "Vaddanam (Waist Belt)", "22K Gold", "Lakshmi vaddanam", 169000, "A finely detailed Lakshmi centrepiece and secure side hooks complete this wedding belt.", "", 82.4),
        ("Temple Nakshi Bridal Jhumkas", "Jhumkas and Earrings", "Antique Gold", "Temple jhumka earrings", 27800, "Bell-shaped jhumkas with nakshi texture, ruby-coloured accents and pearl drops.", "", 13.2),
        ("Chandbali Pearl Drop Earrings", "Jhumkas and Earrings", "22K Gold", "Chandbali earrings", 34200, "Crescent-shaped gold earrings finished with delicate pearl drops for festive styling.", "", 16.4),
        ("Ruby Floral Bridal Necklace", "Bridal Necklaces", "22K Gold", "Floral bridal necklace", 104000, "A graceful bridal necklace with ruby-coloured floral details and a statement centre.", "", 46.5),
        ("Kemp Stone Wedding Necklace", "Bridal Necklaces", "Antique Gold", "Kemp wedding necklace", 118000, "Antique gold relief and vivid kemp accents create a classic South Indian wedding necklace.", "", 51.8),
        ("Lakshmi Nakshi Oddiyanam", "Oddiyanam", "Antique Gold", "Lakshmi oddiyanam", 171000, "A broad Lakshmi centre panel with traditional nakshi work and an adjustable fit.", "", 84.9),
        ("Peacock Bridal Oddiyanam", "Oddiyanam", "22K Gold", "Peacock waist ornament", 162000, "Paired peacock motifs and fine gold links form a ceremonial oddiyanam.", "", 79.6),
        ("Long Temple Gold Chain", "Traditional Long Chains", "22K Gold", "Long temple chain", 74800, "A long traditional chain with temple-inspired links and a finely finished clasp.", "", 31.7),
        ("Traditional Mango Link Long Chain", "Traditional Long Chains", "Antique Gold", "Mango long chain", 86200, "Linked mango motifs create an elegant long chain designed for layered bridal styling.", "", 37.9),
        ("Kalyana South Indian Bridal Set", "South Indian Bridal Jewellery Sets", "Antique Gold", "Complete bridal set", 196000, "A coordinated necklace, earrings and headpiece set inspired by South Indian wedding adornment.", "", 94.2),
        ("Heritage Temple Wedding Jewellery Set", "South Indian Bridal Jewellery Sets", "22K Gold", "Temple wedding set", 218000, "A grand temple necklace and matching earrings set with a detailed Lakshmi pendant.", "", 102.6),
    ])
    products = []
    for index, (name, category, material, jewellery_type, price, description, photo, weight) in enumerate(entries):
        original = price + round(price * (0.12 + (index % 4) * 0.04))
        discount = round((original - price) * 100 / original)
        product_id = "jewel-%02d" % (index + 1)
        image = (
            "/product-art/%s.svg" % product_id
            if index >= 31
            else "https://images.unsplash.com/%s?auto=format&fit=crop&w=900&q=85" % photo
        )
        products.append({
            "id": product_id,
            "productId": product_id,
            "recordType": "product",
            "name": name,
            "category": category,
            "jewelleryType": jewellery_type,
            "material": material,
            "weight": weight,
            "designs": ["Classic", "Bridal", "Contemporary"] if index % 3 == 0 else ["Classic", "Bridal"],
            "searchTerms": SEARCH_TERMS_BY_CATEGORY.get(category, [jewellery_type, name]) + [name],
            "price": price,
            "originalPrice": original,
            "discountPercent": discount,
            "description": description,
            "image": image,
            "images": [image] if index >= 31 else [
                image,
                "https://images.unsplash.com/%s?auto=format&fit=crop&w=900&q=82" % ("photo-1617038220319-276d3cfab638" if index % 2 == 0 else "photo-1630019852942-f89202989a59"),
            ],
            "stock": 0 if index in (7, 21) else 3 + (index % 12),
            "featured": index < 12,
            "newArrival": index >= 22,
            "bestSeller": index in (0, 1, 2, 5, 7, 12, 16, 17, 19, 21),
            "trending": index in (0, 3, 5, 12, 15, 16, 27, 28),
            "popularity": 100 - index,
            "rating": round(4.2 + (index % 8) * 0.1, 1),
            "reviews": [],
            "sampleInventory": True,
            "createdAt": (datetime.now(timezone.utc) - timedelta(days=index)).isoformat(),
        })
    return products


def make_app(test_config: Optional[Dict[str, Any]] = None) -> Flask:
    app = Flask(__name__)
    app_environment = os.getenv("APP_ENV", os.getenv("FLASK_ENV", "development")).lower()
    production_environment = app_environment in ("production", "prod") or os.getenv("FLASK_ENV") == "production"
    app.config.update(
        APP_ENV=app_environment,
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_urlsafe(48),
        DATABASE_PATH=os.getenv("DATABASE_PATH", str(ROOT / "instance" / "store.db")),
        STORAGE_BACKEND=os.getenv("STORAGE_BACKEND", "sqlite").lower(),
        DYNAMODB_TABLE=os.getenv("DYNAMODB_TABLE", "SriLakshmiJewels"),
        AWS_REGION=os.getenv("AWS_REGION", "ap-south-1"),
        ADMIN_EMAIL=os.getenv("ADMIN_EMAIL", "admin@srilakshmijewels.com").lower(),
        ADMIN_PASSWORD=os.getenv("ADMIN_PASSWORD") or None,
        UPLOAD_FOLDER=os.getenv("UPLOAD_FOLDER", str(ROOT / "instance" / "uploads")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv(
            "COOKIE_SECURE",
            "true" if production_environment else "false",
        ).lower() == "true",
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    production_environment = (
        app.config["APP_ENV"] in ("production", "prod")
        or os.getenv("FLASK_ENV") == "production"
    )
    secret_was_configured = bool(os.getenv("SECRET_KEY") or (test_config and test_config.get("SECRET_KEY")))
    admin_password_was_configured = bool(
        os.getenv("ADMIN_PASSWORD") or (test_config and test_config.get("ADMIN_PASSWORD"))
    )
    if app.config["ADMIN_PASSWORD"] and (
        len(app.config["ADMIN_PASSWORD"]) < 12
        or app.config["ADMIN_PASSWORD"] == LEGACY_DEFAULT_ADMIN_PASSWORD
    ):
        raise RuntimeError("ADMIN_PASSWORD must be at least 12 characters and not a known default.")
    if production_environment and (
        not secret_was_configured
        or len(str(app.config["SECRET_KEY"])) < 32
        or not admin_password_was_configured
        or not app.config["ADMIN_PASSWORD"]
        or not app.config["SESSION_COOKIE_SECURE"]
    ):
        raise RuntimeError(
            "Production requires a configured SECRET_KEY (32+ characters), a unique ADMIN_PASSWORD, and COOKIE_SECURE=true."
        )
    if production_environment:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    if app.config["STORAGE_BACKEND"] == "dynamodb":
        store = DynamoStore(app.config["DYNAMODB_TABLE"], app.config["AWS_REGION"])
    else:
        store = SQLiteStore(app.config["DATABASE_PATH"])
    app.extensions["jewels_store"] = store

    def key_for(entity: str, item: Dict[str, Any]) -> Tuple[str, str]:
        pk_field, sk_field = TABLES[entity]
        return str(item[pk_field]), str(item.get(sk_field, sk_field))

    def save(entity: str, item: Dict[str, Any]) -> None:
        pk, sk = key_for(entity, item)
        store.put(entity, pk, sk, item)

    def find(entity: str, pk: str, sk: str) -> Optional[Dict[str, Any]]:
        return store.get(entity, pk, sk)

    def remove(entity: str, pk: str, sk: str) -> None:
        store.delete(entity, pk, sk)

    def user_by_email(email: str) -> Optional[Dict[str, Any]]:
        return next(
            (user for user in store.all("users") if user.get("email") == email.lower()),
            None,
        )

    def current_user() -> Optional[Dict[str, Any]]:
        user_id = session.get("user_id")
        return find("users", user_id, "profile") if user_id else None

    def api_error(message: str, status: int = 400) -> Any:
        return jsonify({"error": message}), status

    def admin_required(handler: Any) -> Any:
        @wraps(handler)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            user = current_user()
            if not user or user.get("role") != "admin":
                return api_error("Administrator access required.", 403)
            return handler(*args, **kwargs)

        return wrapped

    def cart_items() -> Dict[str, int]:
        user = current_user()
        if user:
            items = {
                row["productId"]: int(row["quantity"])
                for row in store.all("cart")
                if row["userId"] == user["userId"]
            }
            return items
        return {str(product_id): int(quantity) for product_id, quantity in session.get("cart", {}).items()}

    def wishlist_ids() -> List[str]:
        user = current_user()
        if user:
            return [
                row["productId"]
                for row in store.all("wishlists")
                if row["userId"] == user["userId"]
            ]
        return list(session.get("wishlist", []))

    def persist_cart(items: Dict[str, int]) -> None:
        user = current_user()
        if user:
            existing = [row for row in store.all("cart") if row["userId"] == user["userId"]]
            for row in existing:
                remove("cart", row["userId"], row["productId"])
            for product_id, quantity in items.items():
                save("cart", {"userId": user["userId"], "productId": product_id, "quantity": quantity})
        else:
            session["cart"] = items

    def persist_wishlist(ids: List[str]) -> None:
        user = current_user()
        if user:
            existing = [row for row in store.all("wishlists") if row["userId"] == user["userId"]]
            for row in existing:
                remove("wishlists", row["userId"], row["productId"])
            for product_id in ids:
                save("wishlists", {"userId": user["userId"], "productId": product_id})
        else:
            session["wishlist"] = ids

    def priced_cart() -> List[Dict[str, Any]]:
        products = {p["id"]: p for p in store.all("products")}
        result = []
        for product_id, quantity in cart_items().items():
            product = products.get(product_id)
            if product:
                result.append({**product, "quantity": quantity, "lineTotal": product["price"] * quantity})
        return result

    def valid_coupon(code: str, subtotal: int) -> Tuple[Optional[Dict[str, Any]], str]:
        coupon = find("coupons", code.upper(), code.upper())
        if not coupon:
            return None, "That coupon code was not recognised."
        if coupon.get("expiresAt") and datetime.fromisoformat(coupon["expiresAt"]) < datetime.now(timezone.utc):
            return None, "This coupon has expired."
        user = current_user()
        if coupon.get("userId") and (not user or coupon["userId"] != user["userId"]):
            return None, "This coupon belongs to another account."
        if subtotal < int(coupon.get("minOrder", 0)):
            return None, "Add a little more to your cart to use this coupon."
        if coupon.get("usedBy"):
            return None, "This coupon has already been used."
        return coupon, ""

    def totals(items: List[Dict[str, Any]], coupon_code: Optional[str]) -> Dict[str, Any]:
        subtotal = sum(item["lineTotal"] for item in items)
        coupon = None
        discount = 0
        if coupon_code:
            coupon, _ = valid_coupon(coupon_code, subtotal)
            if coupon:
                discount = min(subtotal, round(subtotal * int(coupon["percent"]) / 100))
        return {
            "subtotal": subtotal,
            "discount": discount,
            "total": subtotal - discount,
            "coupon": coupon,
        }

    def response_cart() -> Dict[str, Any]:
        items = priced_cart()
        coupon_code = session.get("coupon_code")
        amounts = totals(items, coupon_code)
        if coupon_code and not amounts["coupon"]:
            session.pop("coupon_code", None)
            amounts = totals(items, None)
        return {
            "items": items,
            "subtotal": amounts["subtotal"],
            "discount": amounts["discount"],
            "total": amounts["total"],
            "coupon": amounts["coupon"],
            "couponCode": amounts["coupon"]["code"] if amounts["coupon"] else None,
        }

    @app.before_request
    def protect_mutations() -> Optional[Any]:
        g.csp_nonce = secrets.token_urlsafe(18)
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            supplied = request.headers.get("X-CSRF-Token", "")
            expected = session.get("csrf_token", "")
            if not expected or not hmac.compare_digest(supplied, expected):
                return api_error("Your session expired. Refresh the page and try again.", 403)
        return None

    @app.after_request
    def add_security_headers(response: Any) -> Any:
        nonce = getattr(g, "csp_nonce", "")
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
            "form-action 'self'; connect-src 'self'; img-src 'self' https: data: blob:; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
            "script-src 'self' https://cdn.jsdelivr.net 'nonce-%s'; "
            "script-src-attr 'none'"
        ) % nonce
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.get("/")
    def home() -> Any:
        session.setdefault("csrf_token", secrets.token_urlsafe(24))
        return render_template("index.html", csrf_token=session["csrf_token"])

    @app.get("/admin")
    def admin_portal() -> Any:
        user = current_user()
        if not user or user.get("role") != "admin":
            return redirect("/")
        session.setdefault("csrf_token", secrets.token_urlsafe(24))
        return render_template(
            "admin.html",
            csrf_token=session["csrf_token"],
            admin_name=user.get("name", "Administrator"),
            categories=JEWELLERY_CATEGORIES,
        )

    @app.get("/products/<product_id>")
    def product_page(product_id: str) -> Any:
        product = find("products", product_id, "product")
        if not product:
            abort(404)
        session.setdefault("csrf_token", secrets.token_urlsafe(24))
        related = [
            item for item in store.all("products")
            if item["id"] != product_id and item.get("category") == product.get("category")
        ][:4]
        reviews = [item for item in store.all("reviews") if item.get("productId") == product_id]
        return render_template(
            "product_detail.html",
            product=product,
            related=related,
            reviews=reviews,
            user=current_user(),
            csrf_token=session["csrf_token"],
            csp_nonce=g.csp_nonce,
        )

    @app.get("/product-art/<product_id>.svg")
    def product_art(product_id: str) -> Any:
        product = find("products", product_id, "product")
        if not product:
            abort(404)
        digest = hashlib.sha256(product_id.encode("utf-8")).digest()
        gold = ("#b58a3d", "#d4ae63", "#a97825", "#c99a45")[digest[0] % 4]
        gem = ("#8e2738", "#386b57", "#704784", "#c16b38")[digest[1] % 4]
        category = str(product.get("category", "")).casefold()
        jewellery_type = str(product.get("jewelleryType", "")).casefold()
        title = html.escape(str(product.get("name", "Sri Lakshmi Jewels")))
        if "ring" in jewellery_type:
            ornament = f'<ellipse cx="300" cy="370" rx="118" ry="76" fill="none" stroke="{gold}" stroke-width="31"/><ellipse cx="300" cy="333" rx="30" ry="23" fill="{gem}" stroke="{gold}" stroke-width="12"/>'
        elif any(term in jewellery_type for term in ("bangle", "kada", "bracelet", "waist belt", "vaddanam", "oddiyanam")) or any(term in category for term in ("waist belt", "oddiyanam")):
            ornament = (
                f'<ellipse cx="300" cy="365" rx="175" ry="105" fill="none" stroke="{gold}" stroke-width="30"/>'
                f'<ellipse cx="300" cy="365" rx="175" ry="105" fill="none" stroke="{gem}" stroke-width="5" stroke-dasharray="5 24"/>'
                f'<path d="M245 365 Q300 300 355 365 Q300 430 245 365Z" fill="{gold}" stroke="#8e6428" stroke-width="5"/>'
                f'<circle cx="300" cy="365" r="22" fill="{gem}" stroke="#f8e6bd" stroke-width="5"/>'
            )
        elif any(term in jewellery_type for term in ("earring", "jhumka", "stud", "chandbali")) or category == "gold earrings":
            ornament = "".join(
                f'<g transform="translate({x} 0)"><circle cx="0" cy="275" r="24" fill="{gem}" stroke="{gold}" stroke-width="9"/><path d="M-45 305 Q0 325 45 305 L35 390 Q0 455 -35 390Z" fill="{gold}" stroke="#8e6428" stroke-width="5"/><circle cx="0" cy="375" r="17" fill="{gem}"/></g>'
                for x in (230, 370)
            )
        else:
            drops = "".join(
                f'<circle cx="{190 + bead * 28}" cy="{418 + ((bead + digest[2] % 5) % 3) * 11}" r="{8 + digest[3] % 5}" fill="{gem}" stroke="{gold}" stroke-width="5"/>'
                for bead in range(9)
            )
            ornament = (
                f'<path d="M120 225 C155 480 445 480 480 225" fill="none" stroke="{gold}" stroke-width="22"/>'
                f'<path d="M150 250 C180 430 420 430 450 250" fill="none" stroke="{gem}" stroke-width="7" stroke-dasharray="4 19"/>'
                f'<path d="M250 395 Q300 355 350 395 L340 458 Q300 500 260 458Z" fill="{gold}" stroke="#8e6428" stroke-width="5"/>'
                f'<circle cx="300" cy="416" r="20" fill="{gem}" stroke="#f8e6bd" stroke-width="5"/>{drops}'
            )
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 700" role="img">'
            '<defs><linearGradient id="paper" x2="0" y2="1"><stop stop-color="#fffaf0"/><stop offset="1" stop-color="#eee1ca"/></linearGradient>'
            f'<radialGradient id="glow"><stop stop-color="#fff"/><stop offset="1" stop-color="{gold}"/></radialGradient></defs>'
            '<rect width="600" height="700" fill="url(#paper)"/><circle cx="300" cy="335" r="218" fill="none" stroke="#dac49b" stroke-width="1"/>'
            '<circle cx="300" cy="335" r="192" fill="none" stroke="#eadfc9" stroke-width="1"/>'
            f'<g stroke-linecap="round" stroke-linejoin="round">{ornament}</g>'
            '<path d="M282 164 Q300 145 318 164 L300 190Z" fill="url(#glow)"/>'
            '<text x="300" y="575" text-anchor="middle" fill="#682630" font-family="Georgia,serif" font-size="21">SRI LAKSHMI JEWELS</text>'
            f'<text x="300" y="610" text-anchor="middle" fill="#927c61" font-family="Arial,sans-serif" font-size="13" letter-spacing="3">{title}</text>'
            '<text x="300" y="651" text-anchor="middle" fill="#b48b48" font-family="Arial,sans-serif" font-size="10" letter-spacing="4">ILLUSTRATIVE SAMPLE ART</text></svg>'
        )
        return Response(svg, mimetype="image/svg+xml")

    @app.get("/api/products")
    def products_api() -> Any:
        all_products = store.all("products")
        items = list(all_products)
        category = request.args.get("category", "").strip()
        query = request.args.get("q", "").strip().casefold()
        material = request.args.get("material", "").strip()
        jewellery_type = request.args.get("jewelleryType", "").strip()
        max_price = request.args.get("maxPrice", type=int)
        min_price = request.args.get("minPrice", type=int)
        discount = request.args.get("discount", type=int)
        rating = request.args.get("rating", type=float)
        availability = request.args.get("availability", "").strip().lower()
        collection = request.args.get("collection", "").strip().lower()
        sort = request.args.get("sort", "featured").strip()
        page = max(request.args.get("page", 1, type=int), 1)
        limit = min(max(request.args.get("limit", 60, type=int), 1), 60)
        if len(query) > 120:
            return api_error("Search terms must be 120 characters or fewer.")
        if category and category != "All":
            items = [item for item in items if item.get("category") == category]
        if material:
            items = [item for item in items if item.get("material", "").casefold() == material.casefold()]
        if jewellery_type:
            items = [item for item in items if item.get("jewelleryType", "").casefold() == jewellery_type.casefold()]
        if min_price is not None:
            items = [item for item in items if int(item.get("price", 0)) >= min_price]
        if max_price is not None:
            items = [item for item in items if int(item.get("price", 0)) <= max_price]
        if discount is not None:
            items = [item for item in items if int(item.get("discountPercent", 0)) >= discount]
        if rating is not None:
            items = [item for item in items if float(item.get("rating", 0)) >= rating]
        if availability == "in-stock":
            items = [item for item in items if int(item.get("stock", 0)) > 0]
        elif availability == "out-of-stock":
            items = [item for item in items if int(item.get("stock", 0)) <= 0]
        if collection == "new-arrivals":
            items = [item for item in items if item.get("newArrival")]
        elif collection == "best-sellers":
            items = [item for item in items if item.get("bestSeller")]
        elif collection == "trending":
            items = [item for item in items if item.get("trending")]
        elif collection == "bridal":
            bridal_categories = {"Bridal Jewellery", "Bridal Jewellery Sets", "Bridal Combo Sets", "Haram", "Vaddanam / Waist Belts", "Gold Waist Belts", "Maang Tikka", "Choker Sets"}
            items = [item for item in items if item.get("category") in bridal_categories or "bridal" in item["name"].casefold()]
        if query:
            exact = [item for item in items if item["name"].casefold() == query]
            if exact:
                items = exact
            else:
                alias_categories = {
                    "gold necklace": {"Gold Necklaces", "Necklaces", "Necklace Sets", "Choker Sets", "Haram", "Temple Jewellery", "Bridal Necklaces", "Kasu Mala", "Mango Mala", "Lakshmi Kasu Necklace"},
                    "necklace": {"Gold Necklaces", "Necklaces", "Necklace Sets", "Choker Sets", "Haram", "Temple Jewellery", "Bridal Necklaces", "Kasu Mala", "Mango Mala", "Lakshmi Kasu Necklace", "Traditional Long Chains"},
                    "temple jewellery": {"Temple Jewellery"},
                    "bangle": {"Bangles", "Gold Bangles", "Kids Jewellery"},
                    "gold bangle": {"Bangles", "Gold Bangles"},
                    "gold bangles": {"Bangles", "Gold Bangles"},
                    "jhumka": {"Jhumkas", "Earrings", "Gold Earrings", "Jhumkas and Earrings"},
                    "jhumka earrings": {"Gold Earrings", "Jhumkas", "Earrings", "Jhumkas and Earrings"},
                    "vaddanam": {"Vaddanam / Waist Belts", "Vaddanam (Waist Belts)", "Vaddanam (Waist Belt)", "Gold Waist Belts", "Oddiyanam"},
                    "waist belt": {"Vaddanam / Waist Belts", "Vaddanam (Waist Belts)", "Vaddanam (Waist Belt)", "Gold Waist Belts", "Oddiyanam"},
                    "bridal haram": {"Haram", "Temple Jewellery", "Bridal Gold Haram"},
                    "haram": {"Haram", "Temple Jewellery", "Bridal Gold Haram"},
                    "maang tikka": {"Maang Tikka"},
                    "gold earrings": {"Gold Earrings", "Earrings", "Jhumkas"},
                    "gold chain": {"Gold Chains", "Chains", "Traditional Long Chains"},
                    "gold chains": {"Gold Chains", "Chains", "Traditional Long Chains"},
                    "gold ring": {"Gold Rings", "Rings"},
                    "gold rings": {"Gold Rings", "Rings"},
                    "bridal jewellery set": {"Bridal Jewellery Sets", "Bridal Combo Sets", "Bridal Jewellery", "South Indian Bridal Jewellery Sets"},
                    "bridal jewellery sets": {"Bridal Jewellery Sets", "Bridal Combo Sets", "Bridal Jewellery", "South Indian Bridal Jewellery Sets"},
                    "kids jewellery": {"Kids Jewellery"},
                }
                alias_match = alias_categories.get(query)
                if alias_match:
                    items = [item for item in items if item.get("category") in alias_match]
                    if query in {"haram", "bridal haram"}:
                        items = [
                            item for item in items
                            if item.get("category") == "Haram"
                            or "haram" in " ".join(
                                [item.get("name", ""), item.get("jewelleryType", "")]
                                + item.get("searchTerms", [])
                            ).casefold()
                        ]
                else:
                    tokens = query.split()

                    def matches(item: Dict[str, Any]) -> bool:
                        search_terms = item.get(
                            "searchTerms",
                            SEARCH_TERMS_BY_CATEGORY.get(item["category"], []),
                        )
                        if "haaram" in item["name"].casefold():
                            search_terms = list(search_terms) + ["Bridal Haram", "Bridal Haaram"]
                        searchable = " ".join(
                            [item["name"], item["category"], item.get("material", ""),
                             item.get("jewelleryType", ""), item.get("description", "")]
                            + search_terms
                        ).casefold()
                        return all(token in searchable for token in tokens)

                    items = [item for item in items if matches(item)]
                    items.sort(
                        key=lambda item: (
                            not item["name"].casefold().startswith(query),
                            item["name"].casefold(),
                        )
                    )
        if sort == "price-low":
            items.sort(key=lambda item: int(item["price"]))
        elif sort == "price-high":
            items.sort(key=lambda item: int(item["price"]), reverse=True)
        elif sort == "newest":
            items.sort(key=lambda item: item.get("createdAt", ""), reverse=True)
        elif sort == "popularity":
            items.sort(key=lambda item: int(item.get("popularity", 0)), reverse=True)
        elif sort == "rating":
            items.sort(key=lambda item: float(item.get("rating", 0)), reverse=True)
        elif sort == "discount":
            items.sort(key=lambda item: int(item.get("discountPercent", 0)), reverse=True)
        else:
            items.sort(key=lambda item: (item.get("featured", False), int(item.get("popularity", 0))), reverse=True)
        total = len(items)
        offset = (page - 1) * limit
        paged = items[offset:offset + limit]
        return jsonify({
            "products": paged,
            "categories": sorted({item["category"] for item in all_products}),
            "materials": sorted({item.get("material", "") for item in all_products if item.get("material")}),
            "jewelleryTypes": sorted({item.get("jewelleryType", "") for item in all_products if item.get("jewelleryType")}),
            "pagination": {"page": page, "limit": limit, "total": total, "pages": max(1, (total + limit - 1) // limit)},
        })

    @app.get("/api/products/<product_id>")
    def product_details(product_id: str) -> Any:
        product = find("products", product_id, "product")
        if not product:
            return api_error("Product not found.", 404)
        products = store.all("products")
        related = [
            item for item in products
            if item["id"] != product_id
            and (item.get("category") == product.get("category")
                 or item.get("jewelleryType") == product.get("jewelleryType"))
        ][:4]
        reviews = [row for row in store.all("reviews") if row.get("productId") == product_id]
        return jsonify({"product": {**product, "reviews": reviews}, "related": related})

    @app.post("/api/products/<product_id>/reviews")
    def add_review(product_id: str) -> Any:
        user = current_user()
        if not user:
            return api_error("Please sign in to write a review.", 401)
        product = find("products", product_id, "product")
        if not product:
            return api_error("Product not found.", 404)
        data = request.get_json(silent=True) or {}
        try:
            rating = int(data.get("rating", 0))
        except (TypeError, ValueError):
            return api_error("Rating must be a whole number.")
        comment = str(data.get("comment", "")).strip()
        if rating < 1 or rating > 5 or len(comment) < 3 or len(comment) > 600:
            return api_error("Choose a rating from 1 to 5 and write a 3–600 character review.")
        review = {
            "reviewId": str(uuid.uuid4()),
            "productId": product_id,
            "userId": user["userId"],
            "name": user["name"],
            "rating": rating,
            "comment": comment,
            "createdAt": utc_now(),
        }
        save("reviews", review)
        reviews = [row for row in store.all("reviews") if row.get("productId") == product_id]
        average = round(sum(int(row["rating"]) for row in reviews) / len(reviews), 1)
        product["rating"] = average
        save("products", product)
        return jsonify({"review": review, "rating": average}), 201

    @app.post("/api/auth/register")
    def register() -> Any:
        data = request.get_json(silent=True) or {}
        name, email, password = str(data.get("name", "")).strip(), str(data.get("email", "")).strip().lower(), str(data.get("password", ""))
        if len(name) < 2 or len(name) > 80:
            return api_error("Please enter a name between 2 and 80 characters.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return api_error("Please enter a valid email address.")
        if len(password) < 10:
            return api_error("Use a password with at least 10 characters.")
        if user_by_email(email):
            return api_error("An account already exists for that email.", 409)
        user = {
            "userId": str(uuid.uuid4()),
            "recordType": "profile",
            "name": name,
            "email": email,
            "passwordHash": generate_password_hash(password, method="pbkdf2:sha256:600000"),
            "role": "customer",
            "points": 0,
            "createdAt": utc_now(),
        }
        save("users", user)
        session.clear()
        session.update(user_id=user["userId"], csrf_token=secrets.token_urlsafe(24))
        return jsonify({"user": public_user(user), "csrfToken": session["csrf_token"]}), 201

    def public_user(user: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not user:
            return None
        return {key: user.get(key) for key in ("userId", "name", "email", "role", "points")}

    @app.post("/api/auth/login")
    def login() -> Any:
        data = request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()
        user = user_by_email(email)
        if (
            not user
            or user.get("passwordResetRequired")
            or not check_password_hash(user["passwordHash"], str(data.get("password", "")))
        ):
            return api_error("Email or password is incorrect.", 401)
        old_cart = session.get("cart", {})
        old_wishlist = session.get("wishlist", [])
        session.clear()
        session.update(user_id=user["userId"], csrf_token=secrets.token_urlsafe(24))
        existing_cart = cart_items()
        for product_id, quantity in old_cart.items():
            existing_cart[product_id] = min(20, existing_cart.get(product_id, 0) + int(quantity))
        persist_cart(existing_cart)
        persist_wishlist(list(set(wishlist_ids() + old_wishlist)))
        return jsonify({"user": public_user(user), "csrfToken": session["csrf_token"]})

    @app.post("/api/auth/logout")
    def logout() -> Any:
        session.clear()
        session["csrf_token"] = secrets.token_urlsafe(24)
        return jsonify({"ok": True, "csrfToken": session["csrf_token"]})

    @app.get("/api/me")
    def me() -> Any:
        user = current_user()
        return jsonify({"user": public_user(user), "csrfToken": session.get("csrf_token")})

    @app.patch("/api/me")
    def update_profile() -> Any:
        user = current_user()
        if not user:
            return api_error("Please sign in to update your profile.", 401)
        data = request.get_json(silent=True) or {}
        name = str(data.get("name", "")).strip()
        if len(name) < 2 or len(name) > 80:
            return api_error("Please enter a name between 2 and 80 characters.")
        user["name"] = name
        save("users", user)
        return jsonify({"user": public_user(user)})

    @app.get("/api/state")
    def app_state() -> Any:
        return jsonify({"user": public_user(current_user()), "wishlist": wishlist_ids(), "cart": response_cart()})

    @app.post("/api/cart/<product_id>")
    def add_to_cart(product_id: str) -> Any:
        product = find("products", product_id, "product")
        if not product:
            return api_error("Product not found.", 404)
        if int(product.get("stock", 0)) <= 0:
            return api_error("This piece is currently out of stock.", 409)
        data = request.get_json(silent=True) or {}
        try:
            requested_quantity = int(data.get("quantity", 1))
        except (TypeError, ValueError):
            return api_error("Quantity must be a whole number.")
        if requested_quantity < 1 or requested_quantity > 20:
            return api_error("Quantity must be between 1 and 20.")
        items = cart_items()
        quantity = items.get(product_id, 0) + requested_quantity
        if quantity > int(product.get("stock", 0)) or quantity > 20:
            return api_error("Only %d pieces are available." % int(product.get("stock", 0)), 409)
        items[product_id] = quantity
        persist_cart(items)
        return jsonify(response_cart())

    @app.patch("/api/cart/<product_id>")
    def update_cart(product_id: str) -> Any:
        data = request.get_json(silent=True) or {}
        try:
            quantity = int(data.get("quantity", 0))
        except (TypeError, ValueError):
            return api_error("Quantity must be a whole number.")
        if quantity < 0 or quantity > 20:
            return api_error("Quantity must be between 0 and 20.")
        items = cart_items()
        if quantity == 0:
            items.pop(product_id, None)
        elif find("products", product_id, "product"):
            product = find("products", product_id, "product")
            if quantity > int(product.get("stock", 0)):
                return api_error("Only %d pieces are available." % int(product.get("stock", 0)), 409)
            items[product_id] = quantity
        else:
            return api_error("Product not found.", 404)
        persist_cart(items)
        return jsonify(response_cart())

    @app.delete("/api/cart/<product_id>")
    def remove_from_cart(product_id: str) -> Any:
        items = cart_items()
        items.pop(product_id, None)
        persist_cart(items)
        return jsonify(response_cart())

    @app.post("/api/wishlist/<product_id>")
    def add_to_wishlist(product_id: str) -> Any:
        if not find("products", product_id, "product"):
            return api_error("Product not found.", 404)
        ids = wishlist_ids()
        if product_id not in ids:
            ids.append(product_id)
        persist_wishlist(ids)
        return jsonify({"wishlist": ids})

    @app.get("/api/wishlist")
    def get_wishlist() -> Any:
        saved_ids = set(wishlist_ids())
        products = [item for item in store.all("products") if item.get("id") in saved_ids]
        return jsonify({"products": products})

    @app.delete("/api/wishlist/<product_id>")
    def remove_from_wishlist(product_id: str) -> Any:
        persist_wishlist([item for item in wishlist_ids() if item != product_id])
        return jsonify({"wishlist": wishlist_ids()})

    @app.post("/api/coupons/apply")
    def apply_coupon() -> Any:
        data = request.get_json(silent=True) or {}
        code = str(data.get("code", "")).strip().upper()
        cart = priced_cart()
        if not cart:
            return api_error("Add a piece you love to your bag first.")
        coupon, error = valid_coupon(code, sum(item["lineTotal"] for item in cart))
        if not coupon:
            return api_error(error)
        session["coupon_code"] = code
        return jsonify(response_cart())

    @app.post("/api/quiz/submit")
    def quiz_submit() -> Any:
        data = request.get_json(silent=True) or {}
        answers = data.get("answers")
        if not isinstance(answers, list) or len(answers) != len(QUIZ_ANSWERS):
            return api_error("Please answer all five questions.")
        try:
            score = sum(int(answer) == correct for answer, correct in zip(answers, QUIZ_ANSWERS))
        except (TypeError, ValueError):
            return api_error("Please choose one answer for every question.")
        feedback = [
            {"answer": int(answer), "correct": int(answer) == correct, "correctAnswer": correct}
            for answer, correct in zip(answers, QUIZ_ANSWERS)
        ]
        reward = max((percent for threshold, percent in QUIZ_REWARDS if score >= threshold), default=0)
        code = None
        if reward:
            code = "SRI%d-%s" % (reward, secrets.token_hex(3).upper())
            user = current_user()
            coupon = {
                "couponCode": code,
                "code": code,
                "percent": reward,
                "minOrder": 10000,
                "userId": user["userId"] if user else None,
                "expiresAt": (datetime.now(timezone.utc) + timedelta(days=14)).isoformat(),
            }
            save("coupons", coupon)
        result_id = str(uuid.uuid4())
        result = {
            "quizId": result_id,
            "userId": current_user()["userId"] if current_user() else "guest",
            "score": score,
            "couponCode": code,
            "createdAt": utc_now(),
        }
        save("quizResults", result)
        return jsonify({
            "score": score,
            "total": len(QUIZ_ANSWERS),
            "percent": reward,
            "couponCode": code,
            "feedback": feedback,
        })

    @app.post("/api/checkout")
    def checkout() -> Any:
        data = request.get_json(silent=True) or {}
        required = ("name", "email", "phone", "address", "city", "postalCode")
        shipping = {field: str(data.get(field, "")).strip() for field in required}
        if any(not shipping[field] for field in required):
            return api_error("Please complete every shipping detail.")
        if len(shipping["name"]) > 80 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", shipping["email"]):
            return api_error("Please check the name and email address.")
        if not re.fullmatch(r"[0-9+()\-\s]{8,18}", shipping["phone"]):
            return api_error("Please enter a valid phone number.")
        if len(shipping["address"]) > 240 or len(shipping["city"]) > 80 or not re.fullmatch(r"[A-Za-z0-9 -]{4,10}", shipping["postalCode"]):
            return api_error("Please check the address, city and postal code.")
        cart = priced_cart()
        if not cart:
            return api_error("Your bag is empty.")
        payment_method = str(data.get("paymentMethod", ""))
        if payment_method not in ("online_demo", "cash_on_delivery"):
            return api_error("Choose a supported payment method.")
        coupon_code = session.get("coupon_code")
        amounts = totals(cart, coupon_code)
        if coupon_code and not amounts["coupon"]:
            session.pop("coupon_code", None)
            coupon_code = None
        user = current_user()
        order_id = "SLJ-" + uuid.uuid4().hex[:10].upper()
        order = {
            "orderId": order_id,
            "userId": user["userId"] if user else None,
            "shipping": shipping,
            "paymentMethod": payment_method,
            "paymentStatus": "not_configured" if payment_method == "online_demo" else "pending",
            "status": "Processing",
            "createdAt": utc_now(),
        }
        order, error = store.complete_checkout(order, cart_items(), coupon_code)
        if error or not order:
            return api_error(error or "Checkout could not be completed.", 409)
        persist_cart({})
        session.pop("coupon_code", None)
        return jsonify({"order": order, "user": public_user(current_user())}), 201

    @app.get("/api/orders")
    def order_history() -> Any:
        user = current_user()
        if not user:
            return api_error("Please sign in to view your order history.", 401)
        orders = [order for order in store.all("orders") if order.get("userId") == user["userId"]]
        return jsonify({"orders": sorted(orders, key=lambda order: order["createdAt"], reverse=True)})

    @app.patch("/api/orders/<order_id>/cancel")
    def cancel_order(order_id: str) -> Any:
        user = current_user()
        if not user:
            return api_error("Please sign in to manage an order.", 401)
        order = next(
            (item for item in store.all("orders")
             if item["orderId"] == order_id and item.get("userId") == user["userId"]),
            None,
        )
        if not order:
            return api_error("Order not found in your account.", 404)
        if order["status"] not in ("Processing", "Confirmed"):
            return api_error("This order can no longer be cancelled.", 409)
        updated, error = store.transition_order(order, "Cancelled")
        if error or not updated:
            return api_error(error or "This order can no longer be cancelled.", 409)
        return jsonify({"order": updated})

    @app.post("/api/orders/track")
    def track_order() -> Any:
        data = request.get_json(silent=True) or {}
        order_id, phone = str(data.get("orderId", "")).strip().upper(), re.sub(r"\D", "", str(data.get("phone", "")))
        order = find("orders", order_id, next((item["createdAt"] for item in store.all("orders") if item["orderId"] == order_id), ""))
        if not order or re.sub(r"\D", "", order["shipping"]["phone"]) != phone:
            return api_error("We could not find an order matching those details.", 404)
        return jsonify({
            "orderId": order["orderId"],
            "status": order["status"],
            "paymentStatus": order["paymentStatus"],
            "createdAt": order["createdAt"],
            "items": [{"name": item["name"], "quantity": item["quantity"]} for item in order["items"]],
        })

    @app.get("/api/recommendations")
    def recommendations() -> Any:
        products = store.all("products")
        cart_ids = set(cart_items())
        wishlist = set(wishlist_ids())
        chosen = cart_ids | wishlist
        if chosen:
            liked_categories = {
                product["category"] for product in products if product["id"] in chosen
            }
            products.sort(
                key=lambda product: (
                    product["id"] in chosen,
                    product["category"] in liked_categories,
                    product.get("featured", False),
                ),
                reverse=True,
            )
        else:
            products.sort(key=lambda product: product.get("featured", False), reverse=True)
        return jsonify({"products": [p for p in products if p["id"] not in chosen][:4]})

    @app.post("/api/products/<product_id>/view")
    def record_recently_viewed(product_id: str) -> Any:
        product = find("products", product_id, "product")
        if not product:
            return api_error("Product not found.", 404)
        viewed = [item for item in session.get("recentlyViewed", []) if item != product_id]
        session["recentlyViewed"] = ([product_id] + viewed)[:12]
        return jsonify({"ok": True})

    @app.get("/api/recently-viewed")
    def recently_viewed() -> Any:
        products = {item["id"]: item for item in store.all("products")}
        items = [products[product_id] for product_id in session.get("recentlyViewed", []) if product_id in products]
        return jsonify({"products": items})

    @app.post("/api/chat")
    def shop_chat() -> Any:
        message = str((request.get_json(silent=True) or {}).get("message", "")).strip()
        if not message or len(message) > 500:
            return api_error("Send a message of up to 500 characters.")
        text = message.lower()
        if any(word in text for word in ("track", "order status", "delivery")):
            answer = "You can track your order in the Order Tracking section with your order number and checkout phone number."
        elif any(word in text for word in ("return", "exchange", "refund")):
            answer = "We want every heirloom to feel just right. Contact our jewellery care team with your order number to arrange an exchange or return."
        elif any(word in text for word in ("gold", "material", "purity", "price")):
            answer = "Each piece includes its material and price in the product details. Our collection features traditional-inspired designs; please contact us to confirm gold purity for a specific piece."
        elif any(word in text for word in ("bridal", "wedding", "muhurtham")):
            answer = "For a bridal look, explore our Bridal Jewellery Sets and Temple Jewellery. A necklace, jhumkas and maang tikka create a beautiful traditional combination."
        elif any(word in text for word in ("coupon", "discount", "offer", "quiz")):
            answer = "Try our Jewellery Quiz to earn a personal discount coupon. You can apply it in your shopping bag on orders above ₹10,000."
        else:
            answer = "I can help with bridal picks, product materials, offers, and order tracking. What would you like to discover?"
        return jsonify({"reply": answer})

    @app.post("/api/newsletter")
    def subscribe_newsletter() -> Any:
        email = str((request.get_json(silent=True) or {}).get("email", "")).strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return api_error("Please enter a valid email address.")
        if find("subscribers", email, "subscription"):
            return jsonify({"ok": True, "message": "You are already on our list."})
        save("subscribers", {"email": email, "subscription": "subscription", "subscribedAt": utc_now()})
        return jsonify({"ok": True, "message": "Thank you for joining our list."}), 201

    @app.get("/api/admin/summary")
    @admin_required
    def admin_summary() -> Any:
        products = store.all("products")
        orders = store.all("orders")
        users = store.all("users")
        return jsonify({
            "productCount": len(products),
            "orderCount": len(orders),
            "customerCount": sum(user.get("role") == "customer" for user in users),
            "revenue": sum(int(order.get("total", 0)) for order in orders),
            "pendingOrders": sum(order.get("status") in ("Processing", "Confirmed") for order in orders),
            "orders": sorted(orders, key=lambda order: order["createdAt"], reverse=True)[:12],
            "products": products,
            "coupons": store.all("coupons"),
            "customers": [
                {key: user.get(key) for key in ("userId", "name", "email", "points", "createdAt")}
                for user in users if user.get("role") == "customer"
            ],
        })

    @app.get("/api/admin/users")
    @admin_required
    def admin_users() -> Any:
        return jsonify({
            "users": [
                {
                    "userId": user["userId"],
                    "name": user.get("name", ""),
                    "email": user.get("email", ""),
                    "createdAt": user.get("createdAt", ""),
                }
                for user in store.all("users")
                if user.get("role") == "admin"
            ],
        })

    @app.post("/api/admin/users")
    @admin_required
    def admin_create_user() -> Any:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return api_error("Account details must be sent as a JSON object.")
        name = str(data.get("name", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = data.get("password", "")
        password_confirmation = data.get("passwordConfirmation", "")
        if len(name) < 2 or len(name) > 80:
            return api_error("Enter a person's name between 2 and 80 characters.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return api_error("Use a valid email address as the person's username.")
        if user_by_email(email):
            return api_error("An account already exists for that username.", 409)
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            return api_error("Use a password between 12 and 128 characters.")
        if password != password_confirmation:
            return api_error("The password entries do not match.")
        user = {
            "userId": str(uuid.uuid4()),
            "recordType": "profile",
            "name": name,
            "email": email,
            "passwordHash": generate_password_hash(password, method="pbkdf2:sha256:600000"),
            "role": "admin",
            "points": 0,
            "createdAt": utc_now(),
        }
        save("users", user)
        return jsonify({
            "user": {
                "userId": user["userId"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
                "createdAt": user["createdAt"],
            },
        }), 201

    @app.get("/product-images/<filename>")
    def uploaded_product_image(filename: str) -> Any:
        if not re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|webp)", filename):
            abort(404)
        return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

    @app.post("/api/admin/product-images")
    @admin_required
    def admin_upload_product_image() -> Any:
        uploaded = request.files.get("image")
        if not uploaded or not uploaded.filename:
            return api_error("Choose a product image to upload.")
        raw_image = uploaded.read(PRODUCT_IMAGE_MAX_BYTES + 1)
        if not raw_image:
            return api_error("The selected image is empty.")
        if len(raw_image) > PRODUCT_IMAGE_MAX_BYTES:
            return api_error("Product images must be 5 MB or smaller.")
        try:
            with Image.open(BytesIO(raw_image)) as source:
                image_format = source.format
                width, height = source.size
                if image_format not in PRODUCT_IMAGE_FORMATS:
                    return api_error("Upload a JPEG, PNG or WebP image.")
                if width < 1 or height < 1 or width * height > PRODUCT_IMAGE_MAX_PIXELS:
                    return api_error("Image dimensions must be no larger than 25 megapixels.")
                source.verify()
            with Image.open(BytesIO(raw_image)) as source:
                source.load()
                _, save_format = PRODUCT_IMAGE_FORMATS[image_format]
                normalized = BytesIO()
                if save_format == "JPEG":
                    source.convert("RGB").save(normalized, format=save_format, quality=90, optimize=True)
                elif save_format == "PNG":
                    source.save(normalized, format=save_format, optimize=True)
                else:
                    source.save(normalized, format=save_format, quality=90, method=6)
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return api_error("The uploaded file is not a valid supported image.")
        if normalized.tell() > PRODUCT_IMAGE_MAX_BYTES:
            return api_error("The optimized product image must be 5 MB or smaller.")

        extension = PRODUCT_IMAGE_FORMATS[image_format][0]
        filename = "%s.%s" % (uuid.uuid4().hex, extension)
        upload_folder = Path(app.config["UPLOAD_FOLDER"])
        upload_folder.mkdir(parents=True, exist_ok=True)
        (upload_folder / filename).write_bytes(normalized.getvalue())
        image_url = "/product-images/" + filename
        return jsonify({"image": image_url}), 201

    @app.post("/api/admin/products")
    @admin_required
    def admin_create_product() -> Any:
        return save_product(None)

    @app.put("/api/admin/products/<product_id>")
    @admin_required
    def admin_update_product(product_id: str) -> Any:
        return save_product(product_id)

    def save_product(product_id: Optional[str]) -> Any:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return api_error("Product details must be sent as a JSON object.")
        name, category, description = (
            str(data.get("name", "")).strip(),
            str(data.get("category", "")).strip(),
            str(data.get("description", "")).strip(),
        )
        try:
            price = int(data.get("price", 0))
            stock = int(data.get("stock", 0))
            original_price = int(data.get("originalPrice", price or 0))
        except (TypeError, ValueError):
            return api_error("Price and stock must be whole numbers.")
        if not name or len(name) > 100 or not category or len(category) > 60 or price <= 0 or stock < 0 or len(description) > 600:
            return api_error("Please provide a name, category, valid price and stock, and a short description.")
        item = find("products", product_id, "product") if product_id else None
        if product_id and not item:
            return api_error("Product not found.", 404)
        image = data.get("image", item.get("image", "") if item else "")
        if not valid_image_source(image) and image != "":
            return api_error("Product images must use HTTPS or a local path.")
        identifier = product_id or "jewel-" + uuid.uuid4().hex[:10]
        original_price = max(original_price, price)
        discount_percent = round((original_price - price) * 100 / original_price) if original_price else 0
        supplied_image = image or "https://images.unsplash.com/photo-1611652022419-a9419f74343d?auto=format&fit=crop&w=900&q=85"
        if "images" in data:
            images = data["images"]
        elif item and supplied_image == item.get("image"):
            images = item.get("images", [supplied_image])
        else:
            images = [supplied_image]
        designs = data.get("designs", item.get("designs", ["Classic"]) if item else ["Classic"])
        if (
            not isinstance(images, list)
            or not 1 <= len(images) <= 8
            or any(not valid_image_source(source) for source in images)
        ):
            return api_error("Provide between 1 and 8 HTTPS or local product image paths.")
        if (
            not isinstance(designs, list)
            or not 1 <= len(designs) <= 20
            or any(not isinstance(design, str) or not design.strip() or len(design) > 80 for design in designs)
        ):
            return api_error("Provide between 1 and 20 design names, each no longer than 80 characters.")
        product = {
            "id": identifier,
            "productId": identifier,
            "recordType": "product",
            "name": name,
            "category": category,
            "searchTerms": SEARCH_TERMS_BY_CATEGORY.get(category, []),
            "jewelleryType": str(data.get("jewelleryType", category)).strip()[:80],
            "material": str(data.get("material", "22K Gold")).strip()[:80],
            "weight": float(data["weight"]) if str(data.get("weight", "")).strip() and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(data["weight"])) else (item.get("weight", 0) if item else 0),
            "designs": [design.strip() for design in designs],
            "price": price,
            "originalPrice": original_price,
            "discountPercent": discount_percent,
            "description": description,
            "image": supplied_image,
            "images": images,
            "stock": stock,
            "featured": bool(data.get("featured", False)),
            "newArrival": bool(data.get("newArrival", False)),
            "bestSeller": bool(data.get("bestSeller", False)),
            "trending": bool(data.get("trending", False)),
            "popularity": int(data.get("popularity", 50)),
            "rating": float(item.get("rating", 4.5)) if item else 4.5,
            "reviews": item.get("reviews", []) if item else [],
            "sampleInventory": bool(data.get("sampleInventory", True)),
            "createdAt": item.get("createdAt", utc_now()) if item else utc_now(),
        }
        save("products", product)
        return jsonify({"product": product}), 201 if not product_id else 200

    @app.delete("/api/admin/products/<product_id>")
    @admin_required
    def admin_delete_product(product_id: str) -> Any:
        if not find("products", product_id, "product"):
            return api_error("Product not found.", 404)
        remove("products", product_id, "product")
        return jsonify({"ok": True})

    @app.patch("/api/admin/orders/<order_id>")
    @admin_required
    def admin_update_order(order_id: str) -> Any:
        data = request.get_json(silent=True) or {}
        status = str(data.get("status", ""))
        if status not in ("Processing", "Confirmed", "Packed", "Shipped", "Delivered", "Cancelled"):
            return api_error("Choose a valid order status.")
        order = next((item for item in store.all("orders") if item["orderId"] == order_id), None)
        if not order:
            return api_error("Order not found.", 404)
        updated, error = store.transition_order(order, status)
        if error or not updated:
            return api_error(error or "Order status could not be updated.", 409)
        return jsonify({"order": updated})

    @app.post("/api/admin/coupons")
    @admin_required
    def admin_create_coupon() -> Any:
        data = request.get_json(silent=True) or {}
        code = re.sub(r"[^A-Za-z0-9-]", "", str(data.get("code", "")).strip().upper())
        try:
            percent = int(data.get("percent", 0))
            min_order = int(data.get("minOrder", 0))
        except (TypeError, ValueError):
            return api_error("Discount and minimum order must be whole numbers.")
        if not re.fullmatch(r"[A-Z0-9-]{4,20}", code) or not 1 <= percent <= 50 or min_order < 0:
            return api_error("Use a 4–20 character coupon code and a discount from 1–50%.")
        if find("coupons", code, code):
            return api_error("That coupon code already exists.", 409)
        coupon = {"couponCode": code, "code": code, "percent": percent, "minOrder": min_order, "expiresAt": (datetime.now(timezone.utc) + timedelta(days=90)).isoformat()}
        save("coupons", coupon)
        return jsonify({"coupon": coupon}), 201

    @app.delete("/api/admin/coupons/<code>")
    @admin_required
    def admin_delete_coupon(code: str) -> Any:
        coupon_code = code.strip().upper()
        if not find("coupons", coupon_code, coupon_code):
            return api_error("Coupon not found.", 404)
        remove("coupons", coupon_code, coupon_code)
        return jsonify({"ok": True})

    @app.errorhandler(413)
    def request_too_large(_: Any) -> Any:
        return api_error("Request is too large.", 413)

    def seed_data() -> None:
        if not store.all("products"):
            for product in product_seed():
                save("products", product)
        else:
            existing_ids = {item["id"] for item in store.all("products")}
            for product in product_seed():
                if product["id"] not in existing_ids:
                    save("products", product)
        admin = user_by_email(app.config["ADMIN_EMAIL"])
        configured_admin_password = app.config["ADMIN_PASSWORD"]
        if not admin and configured_admin_password:
            admin = {
                "userId": str(uuid.uuid4()),
                "recordType": "profile",
                "name": "Sri Lakshmi Jewels Admin",
                "email": app.config["ADMIN_EMAIL"],
                "passwordHash": generate_password_hash(
                    configured_admin_password, method="pbkdf2:sha256:600000"
                ),
                "role": "admin",
                "points": 0,
                "createdAt": utc_now(),
            }
            save("users", admin)
        elif admin and (
            admin.get("passwordResetRequired")
            or check_password_hash(admin["passwordHash"], LEGACY_DEFAULT_ADMIN_PASSWORD)
        ):
            admin["passwordHash"] = generate_password_hash(
                configured_admin_password or secrets.token_urlsafe(48),
                method="pbkdf2:sha256:600000",
            )
            admin.pop("passwordResetRequired", None)
            if not configured_admin_password:
                admin["passwordResetRequired"] = True
            save("users", admin)
        if not find("coupons", "FIRST10", "FIRST10"):
            save("coupons", {
                "couponCode": "FIRST10",
                "code": "FIRST10",
                "percent": 10,
                "minOrder": 10000,
                "expiresAt": (datetime.now(timezone.utc) + timedelta(days=365)).isoformat(),
            })

    seed_data()
    return app


app = make_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
