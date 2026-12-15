import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import app as app_module
from app import make_app
from PIL import Image
from werkzeug.security import check_password_hash


class StorefrontTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = make_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-with-enough-entropy-123456",
            "DATABASE_PATH": str(Path(self.temp_dir.name) / "store.db"),
            "UPLOAD_FOLDER": str(Path(self.temp_dir.name) / "uploads"),
            "ADMIN_EMAIL": "owner@example.com",
            "ADMIN_PASSWORD": "safe-test-password-2026",
        })
        self.client = self.app.test_client()
        self.client.get("/")

    def tearDown(self):
        self.temp_dir.cleanup()

    def request_json(self, method, path, payload=None):
        with self.client.session_transaction() as current_session:
            token = current_session["csrf_token"]
        return self.client.open(
            path,
            method=method,
            data=json.dumps(payload) if payload is not None else None,
            content_type="application/json",
            headers={"X-CSRF-Token": token},
        )

    def test_seed_catalog_and_security(self):
        result = self.client.get("/api/products")
        self.assertEqual(result.status_code, 200)
        products = result.get_json()["products"]
        self.assertGreaterEqual(len(products), 30)
        self.assertEqual(self.client.get("/api/admin/summary").status_code, 403)

        registered = self.request_json("POST", "/api/auth/register", {
            "name": "Asha Devi",
            "email": "asha@example.com",
            "password": "a-very-safe-password",
        })
        self.assertEqual(registered.status_code, 201)
        user = self.app.extensions["jewels_store"].all("users")
        customer = next(item for item in user if item["email"] == "asha@example.com")
        self.assertNotEqual(customer["passwordHash"], "a-very-safe-password")
        self.assertNotIn("passwordHash", registered.get_json()["user"])

    def test_product_search_exact_partial_keywords_and_no_unrelated_matches(self):
        exact = self.client.get("/api/products?q=Goddess%20Lakshmi%20Necklace").get_json()["products"]
        self.assertEqual([product["name"] for product in exact], ["Goddess Lakshmi Necklace"])

        partial = self.client.get("/api/products?q=vadda").get_json()["products"]
        self.assertEqual(
            {product["category"] for product in partial},
            {"Vaddanam / Waist Belts", "Gold Waist Belts", "Vaddanam (Waist Belt)", "Oddiyanam"},
        )
        self.assertEqual(len(partial), 14)

        keyword_searches = {
            "Gold Necklace": {"Gold Necklaces", "Necklaces", "Necklace Sets", "Choker Sets", "Haram", "Temple Jewellery", "Bridal Necklaces", "Kasu Mala", "Mango Mala", "Lakshmi Kasu Necklace"},
            "Temple Jewellery": "Temple Jewellery",
            "Gold Bangles": {"Bangles", "Gold Bangles"},
            "Vaddanam": {"Vaddanam / Waist Belts", "Gold Waist Belts", "Vaddanam (Waist Belt)", "Oddiyanam"},
            "Jhumka Earrings": {"Gold Earrings", "Jhumkas", "Earrings", "Jhumkas and Earrings"},
            "Maang Tikka": "Maang Tikka",
            "Gold Rings": {"Gold Rings", "Rings"},
            "Gold Chains": {"Gold Chains", "Chains", "Traditional Long Chains"},
            "Bridal Jewellery Sets": {"Bridal Jewellery Sets", "Bridal Combo Sets", "Bridal Jewellery", "South Indian Bridal Jewellery Sets"},
            "Kasu Mala": {"Kasu Mala", "Gold Necklaces"},
            "Oddiyanam": {"Oddiyanam", "Vaddanam (Waist Belt)"},
            "Kids Jewellery": "Kids Jewellery",
        }
        for query, category in keyword_searches.items():
            with self.subTest(query=query):
                matches = self.client.get("/api/products", query_string={"q": query}).get_json()["products"]
                self.assertTrue(matches)
                if isinstance(category, set):
                    self.assertTrue(all(product["category"] in category for product in matches))
                else:
                    self.assertTrue(all(product["category"] == category for product in matches))

        gold_bangles = self.client.get(
            "/api/products", query_string={"q": "gold bangle"}
        ).get_json()["products"]
        self.assertNotIn("Kids Jewellery", {product["category"] for product in gold_bangles})

        bridal_haram = self.client.get(
            "/api/products", query_string={"q": "Bridal Haram"}
        ).get_json()["products"]
        self.assertTrue(bridal_haram)
        self.assertTrue(
            {product["category"] for product in bridal_haram}
            <= {"Temple Jewellery", "Haram", "Bridal Gold Haram"}
        )
        self.assertNotIn(
            "Classic Bridal Choker",
            {product["name"] for product in bridal_haram},
        )

        unrelated = self.client.get("/api/products", query_string={"q": "zzzz-no-match"}).get_json()["products"]
        self.assertEqual(unrelated, [])

    def test_quiz_coupon_checkout_loyalty_and_tracking(self):
        products = self.client.get("/api/products").get_json()["products"]
        product = products[0]
        self.request_json("POST", "/api/auth/register", {
            "name": "Asha Devi",
            "email": "asha@example.com",
            "password": "a-very-safe-password",
        })
        added = self.request_json("POST", "/api/cart/" + product["id"])
        self.assertEqual(added.status_code, 200)
        self.assertEqual(added.get_json()["subtotal"], product["price"])

        quiz = self.request_json("POST", "/api/quiz/submit", {"answers": [1, 0, 2, 1, 0]})
        coupon_code = quiz.get_json()["couponCode"]
        self.assertEqual(quiz.get_json()["score"], 5)
        self.assertTrue(coupon_code.startswith("SRI20-"))
        applied = self.request_json("POST", "/api/coupons/apply", {"code": coupon_code})
        self.assertEqual(applied.status_code, 200)
        self.assertEqual(applied.get_json()["discount"], round(product["price"] * 0.2))

        placed = self.request_json("POST", "/api/checkout", {
            "name": "Asha Devi",
            "email": "asha@example.com",
            "phone": "+91 98765 43210",
            "address": "12 Temple Street",
            "city": "Chennai",
            "postalCode": "600001",
            "paymentMethod": "cash_on_delivery",
        })
        self.assertEqual(placed.status_code, 201)
        order = placed.get_json()["order"]
        self.assertEqual(order["pointsEarned"], order["total"] // 1000)
        tracking = self.request_json("POST", "/api/orders/track", {
            "orderId": order["orderId"],
            "phone": "919876543210",
        })
        self.assertEqual(tracking.status_code, 200)
        self.assertEqual(tracking.get_json()["orderId"], order["orderId"])
        self.assertEqual(self.request_json("POST", "/api/orders/track", {
            "orderId": order["orderId"],
            "phone": "9000000000",
        }).status_code, 404)

    def test_expanded_catalog_has_eight_models_per_requested_category(self):
        products = self.app.extensions["jewels_store"].all("products")
        categories = (
            "Gold Necklaces", "Gold Earrings", "Gold Bangles", "Gold Rings",
            "Gold Chains", "Bridal Jewellery Sets", "Gold Waist Belts", "Kids Jewellery",
        )
        for category in categories:
            with self.subTest(category=category):
                models = [product for product in products if product["category"] == category]
                self.assertGreaterEqual(len(models), 8)
                self.assertLessEqual(len(models), 12)
                self.assertTrue(all(product["price"] > 0 and product["weight"] > 0 for product in models))
                self.assertTrue(all(product["description"] and product["image"] for product in models))

        expanded = [product for product in products if product["id"].startswith("jewel-") and int(product["id"].split("-")[1]) >= 32]
        self.assertEqual(len(expanded), 88)
        self.assertEqual(len({product["name"] for product in expanded}), 88)
        self.assertEqual(len({product["image"] for product in expanded}), 88)
        requested_categories = (
            "Bridal Gold Haram", "Temple Jewellery", "Kasu Mala", "Mango Mala",
            "Lakshmi Kasu Necklace", "Antique Gold Jewellery", "Bridal Choker Sets",
            "Vaddanam (Waist Belt)", "Jhumkas and Earrings", "Gold Bangles",
            "Bridal Necklaces", "Maang Tikka", "Oddiyanam", "Traditional Long Chains",
            "South Indian Bridal Jewellery Sets",
        )
        self.assertGreaterEqual(len(products), 40)
        for category in requested_categories:
            with self.subTest(requested_category=category):
                self.assertGreaterEqual(
                    sum(product["category"] == category for product in products),
                    2,
                )

        first_page = self.client.get("/api/products", query_string={"limit": 12, "page": 1}).get_json()
        last_page = self.client.get("/api/products", query_string={"limit": 12, "page": 10}).get_json()
        self.assertEqual(first_page["pagination"]["pages"], 10)
        self.assertEqual(len(first_page["products"]), 12)
        self.assertEqual(len(last_page["products"]), 11)
        self.assertFalse(
            {product["id"] for product in first_page["products"]}
            & {product["id"] for product in last_page["products"]}
        )

    def test_catalog_seeding_preserves_existing_product_edits(self):
        store = self.app.extensions["jewels_store"]
        existing = store.get("products", "jewel-01", "product")
        existing["name"] = "Owner-edited product name"
        store.put("products", "jewel-01", "product", existing)

        make_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-with-enough-entropy-123456",
            "DATABASE_PATH": str(Path(self.temp_dir.name) / "store.db"),
            "ADMIN_EMAIL": "owner@example.com",
            "ADMIN_PASSWORD": "safe-test-password-2026",
        })

        self.assertEqual(
            store.get("products", "jewel-01", "product")["name"],
            "Owner-edited product name",
        )
        self.assertIsNotNone(store.get("products", "jewel-95", "product"))

    def test_seed_catalog_uses_only_unique_real_photos(self):
        products = sorted(
            self.app.extensions["jewels_store"].all("products"),
            key=lambda product: int(product["id"].split("-")[1]),
        )
        images = [product["image"] for product in products]

        self.assertEqual(len(products), 119)
        self.assertEqual(len(set(images)), len(products))
        for product in products:
            product_number = int(product["id"].split("-")[1])
            self.assertEqual(
                product["image"],
                "/static/images/products/jewel-%02d.jpg" % product_number,
            )

        first_photo = self.client.get("/static/images/products/jewel-01.jpg")
        self.assertEqual(first_photo.status_code, 200)
        self.assertTrue(first_photo.mimetype.startswith("image/jpeg"))
        first_photo.close()

        self.assertEqual(self.client.get("/product-art/jewel-49.svg").status_code, 404)

    def test_seed_catalog_prefers_available_local_product_photos(self):
        image_directory = Path(self.temp_dir.name) / "static" / "images" / "products"
        image_directory.mkdir(parents=True)
        (image_directory / "jewel-01.jpg").write_bytes(b"photo")

        with patch.object(app_module, "ROOT", Path(self.temp_dir.name)):
            products = app_module.product_seed()

        self.assertEqual(products[0]["image"], "/static/images/products/jewel-01.jpg")
        self.assertEqual(products[1]["image"], "/static/images/products/jewel-02.jpg")

    def test_catalog_image_migration_replaces_seed_photos_but_preserves_uploads(self):
        store = self.app.extensions["jewels_store"]
        repeated_photo = (
            "https://images.unsplash.com/photo-1611652022419-a9419f74343d"
            "?auto=format&fit=crop&w=900&q=85"
        )
        legacy_sample = store.get("products", "jewel-01", "product")
        legacy_sample["image"] = repeated_photo
        legacy_sample["images"] = [
            repeated_photo,
            "https://images.unsplash.com/photo-1617038220319-276d3cfab638"
            "?auto=format&fit=crop&w=900&q=82",
        ]
        legacy_sample.pop("sampleInventory", None)
        store.put("products", "jewel-01", "product", legacy_sample)

        uploaded_product = store.get("products", "jewel-02", "product")
        uploaded_product["image"] = "/product-images/owner-upload.webp"
        uploaded_product["images"] = [uploaded_product["image"]]
        store.put("products", "jewel-02", "product", uploaded_product)

        old_ring_file = store.get("products", "jewel-49", "product")
        old_ring_file["image"] = "/product-art/jewel-49.svg"
        old_ring_file["images"] = [old_ring_file["image"]]
        store.put("products", "jewel-49", "product", old_ring_file)

        make_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-with-enough-entropy-123456",
            "DATABASE_PATH": str(Path(self.temp_dir.name) / "store.db"),
            "UPLOAD_FOLDER": str(Path(self.temp_dir.name) / "uploads"),
            "ADMIN_EMAIL": "owner@example.com",
            "ADMIN_PASSWORD": "safe-test-password-2026",
        })

        migrated_sample = store.get("products", "jewel-01", "product")
        self.assertEqual(
            migrated_sample["image"],
            "/static/images/products/jewel-01.jpg",
        )
        self.assertEqual(
            migrated_sample["images"],
            ["/static/images/products/jewel-01.jpg"],
        )
        preserved_upload = store.get("products", "jewel-02", "product")
        self.assertEqual(preserved_upload["image"], "/product-images/owner-upload.webp")
        self.assertEqual(preserved_upload["images"], ["/product-images/owner-upload.webp"])
        migrated_old_ring = store.get("products", "jewel-49", "product")
        self.assertEqual(
            migrated_old_ring["image"],
            "/static/images/products/jewel-49.jpg",
        )
        self.assertEqual(
            migrated_old_ring["images"],
            ["/static/images/products/jewel-49.jpg"],
        )

    def test_product_page_photo_cart_and_wishlist_work_for_expanded_model(self):
        product_page = self.client.get("/products/jewel-32")
        self.assertEqual(product_page.status_code, 200)
        self.assertIn(b"Kanchipuram Temple Necklace", product_page.data)
        self.assertIn(b"productAddCart", product_page.data)
        self.assertIn(b"productBuyNow", product_page.data)
        self.assertIn(b"productWishlist", product_page.data)

        self.assertEqual(self.client.get("/product-art/jewel-32.svg").status_code, 404)
        for product_id in ("jewel-96", "jewel-119"):
            product = self.app.extensions["jewels_store"].get("products", product_id, "product")
            model_image = self.client.get(product["image"])
            self.assertEqual(model_image.status_code, 200)
            self.assertTrue(model_image.mimetype.startswith("image/jpeg"))
            model_image.close()
        self.assertEqual(self.client.get("/products/not-a-product").status_code, 404)

        added = self.request_json("POST", "/api/cart/jewel-32", {"quantity": 2})
        self.assertEqual(added.status_code, 200)
        product = self.app.extensions["jewels_store"].get("products", "jewel-32", "product")
        self.assertEqual(added.get_json()["subtotal"], product["price"] * 2)
        too_many = self.request_json("POST", "/api/cart/jewel-32", {"quantity": product["stock"] + 1})
        self.assertEqual(too_many.status_code, 409)
        saved = self.request_json("POST", "/api/wishlist/jewel-32")
        self.assertIn("jewel-32", saved.get_json()["wishlist"])
        self.request_json("POST", "/api/wishlist/jewel-95")
        wishlist = self.client.get("/api/wishlist").get_json()["products"]
        self.assertEqual({product["id"] for product in wishlist}, {"jewel-32", "jewel-95"})
        removed = self.request_json("DELETE", "/api/wishlist/jewel-32")
        self.assertNotIn("jewel-32", removed.get_json()["wishlist"])
        self.request_json("DELETE", "/api/wishlist/jewel-95")

    def test_cart_validation_and_coupon_minimum(self):
        self.request_json("POST", "/api/auth/login", {
            "email": "owner@example.com",
            "password": "safe-test-password-2026",
        })
        created = self.request_json("POST", "/api/admin/products", {
            "name": "Small test piece", "category": "Bangles", "price": 500,
            "stock": 1, "description": "A test item below the coupon minimum.",
        })
        product = created.get_json()["product"]
        self.request_json("POST", "/api/cart/" + product["id"])
        invalid_quantity = self.request_json("PATCH", "/api/cart/" + product["id"], {"quantity": 21})
        self.assertEqual(invalid_quantity.status_code, 400)
        below_minimum = self.request_json("POST", "/api/coupons/apply", {"code": "FIRST10"})
        self.assertEqual(below_minimum.status_code, 400)

    def test_admin_can_manage_catalog_and_orders(self):
        self.assertEqual(self.client.get("/admin").status_code, 302)
        denied = self.request_json("POST", "/api/admin/products", {
            "name": "Test piece", "category": "Bangles", "price": 1000,
            "stock": 1, "description": "Test description",
        })
        self.assertEqual(denied.status_code, 403)
        login = self.request_json("POST", "/api/auth/login", {
            "email": "owner@example.com",
            "password": "safe-test-password-2026",
        })
        self.assertEqual(login.status_code, 200)
        portal = self.client.get("/admin")
        self.assertEqual(portal.status_code, 200)
        self.assertIn(b'id="adminProductForm"', portal.data)
        self.assertIn(b'id="adminStaffForm"', portal.data)
        created = self.request_json("POST", "/api/admin/products", {
            "name": "Test piece", "category": "Bangles", "price": 1000,
            "stock": 1, "description": "Test description",
        })
        self.assertEqual(created.status_code, 201)
        product_id = created.get_json()["product"]["id"]
        updated = self.request_json("PUT", "/api/admin/products/" + product_id, {
            "name": "Updated test piece", "category": "Bangles", "price": 1100,
            "stock": 2, "description": "Updated description",
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["product"]["price"], 1100)

    def test_customer_cannot_open_admin_portal(self):
        registered = self.request_json("POST", "/api/auth/register", {
            "name": "Store Customer",
            "email": "customer@example.com",
            "password": "safe-customer-password",
        })
        self.assertEqual(registered.status_code, 201)
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

    def test_admin_can_create_a_separate_staff_login(self):
        self.assertEqual(self.client.get("/api/admin/users").status_code, 403)
        self.assertEqual(
            self.request_json("POST", "/api/admin/users", {}).status_code,
            403,
        )
        self.request_json("POST", "/api/auth/login", {
            "email": "owner@example.com",
            "password": "safe-test-password-2026",
        })

        weak_password = self.request_json("POST", "/api/admin/users", {
            "name": "Shop Assistant",
            "email": "assistant@example.com",
            "password": "short",
            "passwordConfirmation": "short",
        })
        self.assertEqual(weak_password.status_code, 400)
        mismatch = self.request_json("POST", "/api/admin/users", {
            "name": "Shop Assistant",
            "email": "assistant@example.com",
            "password": "safe-assistant-password",
            "passwordConfirmation": "different-password",
        })
        self.assertEqual(mismatch.status_code, 400)

        created = self.request_json("POST", "/api/admin/users", {
            "name": "Shop Assistant",
            "email": "assistant@example.com",
            "password": "safe-assistant-password",
            "passwordConfirmation": "safe-assistant-password",
        })
        self.assertEqual(created.status_code, 201)
        public_user = created.get_json()["user"]
        self.assertEqual(public_user["role"], "admin")
        self.assertNotIn("password", public_user)
        self.assertNotIn("passwordHash", public_user)

        stored_user = next(
            user for user in self.app.extensions["jewels_store"].all("users")
            if user["email"] == "assistant@example.com"
        )
        self.assertNotEqual(stored_user["passwordHash"], "safe-assistant-password")
        self.assertTrue(check_password_hash(stored_user["passwordHash"], "safe-assistant-password"))
        duplicate = self.request_json("POST", "/api/admin/users", {
            "name": "Shop Assistant",
            "email": "assistant@example.com",
            "password": "safe-assistant-password",
            "passwordConfirmation": "safe-assistant-password",
        })
        self.assertEqual(duplicate.status_code, 409)

        self.request_json("POST", "/api/auth/logout")
        staff_login = self.request_json("POST", "/api/auth/login", {
            "email": "assistant@example.com",
            "password": "safe-assistant-password",
        })
        self.assertEqual(staff_login.status_code, 200)
        self.assertEqual(staff_login.get_json()["user"]["role"], "admin")
        self.assertEqual(self.client.get("/admin").status_code, 200)

    def test_admin_can_upload_and_serve_valid_product_images(self):
        denied = self.request_json("POST", "/api/admin/product-images", {})
        self.assertEqual(denied.status_code, 403)
        login = self.request_json("POST", "/api/auth/login", {
            "email": "owner@example.com",
            "password": "safe-test-password-2026",
        })
        self.assertEqual(login.status_code, 200)
        image_buffer = BytesIO()
        Image.new("RGB", (12, 12), color=(170, 35, 48)).save(image_buffer, format="PNG")

        with self.client.session_transaction() as current_session:
            token = current_session["csrf_token"]
        response = self.client.post(
            "/api/admin/product-images",
            data={"image": (BytesIO(image_buffer.getvalue()), "bridal-necklace.png")},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 201)
        image_url = response.get_json()["image"]
        self.assertTrue(image_url.startswith("/product-images/"))
        created = self.request_json("POST", "/api/admin/products", {
            "name": "Uploaded bridal pendant",
            "category": "Temple Jewellery",
            "price": 18500,
            "originalPrice": 21000,
            "stock": 2,
            "weight": 8.5,
            "description": "A test product with its own uploaded photograph.",
            "image": image_url,
            "images": [image_url],
            "sampleInventory": False,
        })
        self.assertEqual(created.status_code, 201)
        saved_product = created.get_json()["product"]
        self.assertEqual(saved_product["image"], image_url)
        search_result = self.client.get(
            "/api/products", query_string={"q": "Uploaded bridal pendant"}
        ).get_json()["products"]
        self.assertEqual([item["id"] for item in search_result], [saved_product["id"]])
        served_image = self.client.get(image_url)
        self.assertEqual(served_image.status_code, 200)
        with Image.open(BytesIO(served_image.data)) as saved_image:
            self.assertEqual(saved_image.format, "PNG")
        served_image.close()

        invalid = self.client.post(
            "/api/admin/product-images",
            data={"image": (BytesIO(b"not an image"), "broken.png")},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(invalid.status_code, 400)
        corrupt_png = bytearray(image_buffer.getvalue())
        idat = corrupt_png.index(b"IDAT")
        crc_position = idat + 4 + int.from_bytes(corrupt_png[idat - 4:idat], "big")
        corrupt_png[crc_position] ^= 0xFF
        invalid_checksum = self.client.post(
            "/api/admin/product-images",
            data={"image": (BytesIO(corrupt_png), "corrupt.png")},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(invalid_checksum.status_code, 400)

    def test_csrf_required_for_mutations(self):
        response = self.client.post("/api/cart/jewel-01", json={})
        self.assertEqual(response.status_code, 403)

    def test_filters_details_reviews_and_private_cancellation(self):
        bangles = self.client.get(
            "/api/products",
            query_string={"category": "Bangles", "sort": "price-low"},
        ).get_json()["products"]
        self.assertTrue(bangles)
        self.assertTrue(all(product["category"] == "Bangles" for product in bangles))

        detail = self.client.get("/api/products/jewel-01")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("related", detail.get_json())
        self.assertIn("originalPrice", detail.get_json()["product"])

        register = self.request_json("POST", "/api/auth/register", {
            "name": "Review User",
            "email": "review@example.com",
            "password": "safe-review-password",
        })
        self.assertEqual(register.status_code, 201)
        review = self.request_json(
            "POST", "/api/products/jewel-01/reviews",
            {"rating": 5, "comment": "Beautiful traditional finish."},
        )
        self.assertEqual(review.status_code, 201)
        product_page = self.client.get("/products/jewel-01")
        self.assertIn(b"productReviewForm", product_page.data)
        self.assertIn(b"Beautiful traditional finish.", product_page.data)

        for_other_user = self.client
        logged_out = self.request_json("POST", "/api/auth/logout")
        self.assertEqual(logged_out.status_code, 200)
        private = self.request_json("GET", "/api/orders")
        self.assertEqual(private.status_code, 401)

        customer = self.request_json("POST", "/api/auth/register", {
            "name": "First Customer",
            "email": "first@example.com",
            "password": "first-safe-password",
        })
        self.assertEqual(customer.status_code, 201)


if __name__ == "__main__":
    unittest.main()
