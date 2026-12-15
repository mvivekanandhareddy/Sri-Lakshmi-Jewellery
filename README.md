# Sri Lakshmi South Indian Bridal Jewellery

A responsive South Indian bridal-jewellery storefront built with Flask, Bootstrap 5, and vanilla JavaScript. SQLite is the default persistent database. The REST API also supports the existing optional DynamoDB configuration.

## What works

- Product catalogue, collection filters, search, product detail, wishlist, and quantity-aware shopping bag.
- Live, backend-backed product suggestions and exact/partial search across names, categories, and curated product keywords. Search results show only relevant matches, can be cleared, and open details only after the customer selects a product.
- Collapsible Amazon/Flipkart-style navigation drawer with main shop links and 25 jewellery categories.
- Backend-backed category, material, jewellery-type, price, discount, rating, availability and collection filters; sorting and load-more pagination.
- 119-piece sample catalogue covering 15 South Indian bridal categories, including multiple models of harams, temple jewellery, kasu and mango malas, Lakshmi kasu necklaces, antique jewellery, choker sets, vaddanam, jhumkas, bangles, bridal necklaces, maang tikka, oddiyanam, long chains and bridal sets. Sample products include price, stock, material, weight, design, rating and sample-inventory labels.
- Standalone product detail pages at `/products/<product-id>` with specifications, stock, quantity-aware cart actions, wishlist actions and related pieces. Every seeded product uses its own realistic local photo; existing admin-uploaded product photos are preserved.
- Product search covers names, descriptions, categories and curated jewellery terms, including the expanded gold categories.
- The catalog migration is additive: stable sample product IDs are inserted when missing, while existing product records and admin edits are left untouched.
- Profile editing, customer order history, and cancellation for Processing/Confirmed orders; private account and order APIs remain session-protected.
- Registration, login, logout, hashed passwords, session authentication, CSRF checks, profile, and order history.
- Five-question jewellery quiz with personal, expiring discount coupons; checkout validates coupons and calculates totals on the server.
- Shipping validation, test-mode online checkout (no payment is charged), cash-on-delivery orders, order confirmation, tracking by order number and checkout phone, and loyalty points.
- Admin dashboard for sales/order summaries, customers, order status updates, product CRUD, validated JPEG/PNG/WebP image uploads, and coupon creation/removal.
- Dedicated, admin-only portal at `/admin` for managing jewellery products and photos, plus creating separate staff admin logins with unique email usernames and hashed passwords.
- Jewellery guide chat and product recommendations run locally with curated rules; no customer conversation is sent to an AI provider.
- Browser-local photo preview with a simple jewellery overlay. Uploaded photos are not sent to the server.
- English, Telugu, and Tamil language selector. The initial translations cover key navigation and storefront headings; catalogue copy and some secondary content remain in English.
- Newsletter addresses are stored locally/DynamoDB. No email is sent.
- Responsive layouts for phone, tablet and desktop widths; touch-friendly product detail actions, mobile-visible quick view, reduced-motion support and a custom favicon.

## Important integration boundaries

The storefront is functional for demonstration and order-management workflows, but it is **not ready to take real payments**. “Online payment · demo mode” creates a test order and never collects card details or charges a customer. Configure and verify a payment provider (for example, Razorpay or Stripe) and its webhook/signature validation before accepting real payments.

The chat and recommendation experiences are local rule-based implementations, not a hosted generative-AI model. The try-on is a visual browser preview, not AI or photorealistic fitting. Order email/SMS notifications and Amazon SNS are not connected. These provider integrations need credentials, privacy review, and production configuration.

The supplied South Indian jewellery grids have been split into 128 unique local photographs. Every seeded product (`jewel-01`–`jewel-119`) uses its own realistic local photograph. Generated 2D and 3D illustration routes are disabled, and custom admin uploads remain supported. Sample prices and stock counts are demonstration data, not live inventory.

## Run locally

Requires Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set a unique `SECRET_KEY` and `ADMIN_PASSWORD` in `.env`, then run:

```bash
flask --app app run --debug
```

Generate a secret with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` and set a unique `ADMIN_PASSWORD` with at least 12 characters. There is no default admin password: the configured admin account is created on first startup only when `ADMIN_PASSWORD` is set. Open <http://127.0.0.1:5000>. The app creates `instance/store.db`, seeds sample jewellery and a `FIRST10` coupon, and stores uploaded product images in `instance/uploads/`.

The app also starts directly with `python app.py`. In that case, export environment variables yourself or run Flask CLI to load `.env`.

### Open on a phone or another computer on your Wi-Fi

1. Start the app on the computer that contains this project with `PORT=5059 python3 app.py` (macOS/Linux) or `python app.py` (default port 5000).
2. Keep that computer awake and connected to Wi-Fi. On macOS, find its local address in **System Settings → Wi-Fi → Details → TCP/IP**.
3. On a phone or laptop connected to the same Wi-Fi, open `http://<computer-local-IP>:5059/` in Chrome (use `:5000` if you started the default port).
4. Allow the chosen port through the computer's firewall if asked. Do not expose this development server directly to the public internet.

The local address only works on that Wi-Fi and while the server is running. To open the store from other networks, deploy it to a public host with a domain and HTTPS; follow the EC2 outline below. The integrated browser preview at `127.0.0.1` is local to this computer and is not a shareable public URL.

### Admin product portal

Set `ADMIN_EMAIL` and a unique `ADMIN_PASSWORD` (at least 12 characters) in `.env`, then restart the app. Sign in to the storefront with those credentials and open <http://127.0.0.1:5000/admin> (use your configured host and port). Only an administrator can open the portal; signed-out visitors and customer accounts are redirected to the storefront, and management APIs independently require the admin role and CSRF token. From the portal you can add or edit product details and prices, upload JPEG/PNG/WebP photos up to 5 MB, update stock, and remove products. Products are stored in SQLite (or DynamoDB when configured) and appear in storefront listings and search.

To give a trusted staff member access, use **Add a person to the admin portal**. Their email address is their username; enter and confirm a password of at least 12 characters. Passwords are stored as salted hashes, never returned by the account API, and the staff member can then sign in through the regular storefront sign-in. Every staff login has full administrator permissions, so only create accounts for trusted people and share passwords securely.

## Run tests

```bash
python3 -m unittest discover -s tests -v
```

The tests use temporary SQLite databases and do not require AWS credentials.

## DynamoDB

Set:

```dotenv
STORAGE_BACKEND=dynamodb
DYNAMODB_TABLE=SriLakshmiJewels
AWS_REGION=ap-south-1
```

On startup, boto3 uses the standard AWS credential provider chain and creates on-demand tables if they do not exist. On EC2, attach an instance profile/role; do not place access keys in the repository or `.env`.

The configured base name is suffixed with the entity name. Each table uses physical string key attributes `pk` (partition) and `sk` (sort), plus a `data` map. Logical partition/sort key values are:

| Table | Partition value | Sort value |
| --- | --- | --- |
| `SriLakshmiJewelsUsers` | `userId` | `profile` |
| `SriLakshmiJewelsProducts` | `productId` | `product` |
| `SriLakshmiJewelsWishlists` | `userId` | `productId` |
| `SriLakshmiJewelsCart` | `userId` | `productId` |
| `SriLakshmiJewelsOrders` | `orderId` | `createdAt` |
| `SriLakshmiJewelsCoupons` | `couponCode` | `couponCode` |
| `SriLakshmiJewelsQuizResults` | `quizId` | `userId` |
| `SriLakshmiJewelsSubscribers` | `email` | `subscription` |

The current data access layer scans entity tables for list and secondary-lookups such as email, order history, and analytics. For a high-volume shop, add purpose-built GSIs and replace scans with indexed queries.

### IAM permissions

Grant the EC2 role only the required DynamoDB actions on the application table ARNs: `dynamodb:DescribeTable`, `dynamodb:CreateTable`, `dynamodb:GetItem`, `dynamodb:PutItem`, `dynamodb:DeleteItem`, and `dynamodb:Scan`. Remove `CreateTable` after provisioning tables if infrastructure is managed separately. Restrict resource ARNs to the eight `${DYNAMODB_TABLE}*` tables in the selected region/account.

## AWS EC2 deployment outline

1. Launch a supported Linux EC2 instance, attach an IAM instance profile for DynamoDB, and allow inbound HTTPS through a security group. Do not expose the Flask development server directly to the internet.
2. Install Python 3.9+, create a virtual environment, install `requirements.txt`, and deploy this project.
3. Configure `SECRET_KEY` (at least 32 random characters), a unique `ADMIN_PASSWORD`, `ADMIN_EMAIL`, `STORAGE_BACKEND=dynamodb`, `DYNAMODB_TABLE`, `AWS_REGION`, and `COOKIE_SECURE=true` in the service environment.
4. Configure HTTPS with a reverse proxy (for example, Nginx) and run `gunicorn --workers 2 --bind 127.0.0.1:8000 app:app` under a process manager such as systemd.
5. Provision/verify the DynamoDB tables and least-privilege IAM role. Test registration, account isolation, coupon redemption, checkout, tracking, and admin access before launch.
6. Configure a real payment provider, webhook verification, email/SNS, backups, monitoring, privacy/retention policies, and production security review before taking live orders.

Setting `APP_ENV=production` (or `FLASK_ENV=production`) requires a configured secret of at least 32 characters, a unique admin password, and `COOKIE_SECURE=true`. Keep the cookie secure flag enabled behind HTTPS. Do not deploy the Flask development server or use its HTTP preview for real customer accounts or data.

## REST API overview

- `GET /api/products?q=<search terms>`, `GET /api/products/<id>`, `GET /products/<id>`, `GET /api/recommendations`
- `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/me`
- `GET /api/state`, `GET /api/wishlist`; `POST/PATCH/DELETE /api/cart/<id>`; `POST/DELETE /api/wishlist/<id>`
- `POST /api/quiz/submit`, `POST /api/coupons/apply`, `POST /api/checkout`
- `GET /api/orders`, `POST /api/orders/track`, `POST /api/chat`, `POST /api/newsletter`
- Admin-only: `GET /api/admin/summary`, product `POST/PUT/DELETE`, order `PATCH`, coupon `POST/DELETE` under `/api/admin`

All mutating requests require the session CSRF token in the `X-CSRF-Token` header. The web client reads the token from the page meta tag and sends it automatically.
