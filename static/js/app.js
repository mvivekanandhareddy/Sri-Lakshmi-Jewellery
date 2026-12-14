(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const money = (value) => new Intl.NumberFormat("en-IN", {
    style: "currency", currency: "INR", maximumFractionDigits: 0,
  }).format(value || 0);
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const csrf = () => $('meta[name="csrf-token"]').content;
  const modal = new bootstrap.Modal($("#appModal"));
  const state = {
    products: [], categories: [], materials: [], jewelleryTypes: [],
    wishlist: [], cart: null, user: null, category: "All", query: "",
    searchResults: [], pageSize: 12, pagination: null, collection: "",
    filters: {}, adminData: null,
  };
  let suggestionTimer;
  let suggestionRequest = 0;
  const translations = {
    en: {},
    te: {
      navCollections: "ఆభరణాల సేకరణ", navStory: "మా కథ", navQuiz: "ఆభరణాల క్విజ్", navTryOn: "వర్చువల్ ట్రై-ఆన్",
      heroTitle: "మీ సంప్రదాయాన్ని శాశ్వత ఆభరణాలతో జరుపుకోండి", shopNow: "ఇప్పుడే కొనండి", explore: "సేకరణలను చూడండి",
      collectionTitle: "మీ శాశ్వత ఆభరణాన్ని కనుగొనండి",
    },
    ta: {
      navCollections: "நகைத் தொகுப்புகள்", navStory: "எங்கள் கதை", navQuiz: "நகை வினாடி வினா", navTryOn: "மெய்நிகர் அணிதல்",
      heroTitle: "காலத்தால் அழியாத நகைகளுடன் உங்கள் பாரம்பரியத்தைக் கொண்டாடுங்கள்", shopNow: "இப்போதே வாங்குங்கள்", explore: "தொகுப்புகளைப் பாருங்கள்",
      collectionTitle: "உங்கள் நிரந்தர நகையைக் கண்டறியுங்கள்",
    },
  };

  async function api(url, options = {}) {
    const formDataBody = options.body instanceof FormData;
    const config = {
      ...options,
      headers: {
        ...(!formDataBody && options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {}),
      },
    };
    if (["POST", "PUT", "PATCH", "DELETE"].includes((config.method || "GET").toUpperCase())) {
      config.headers["X-CSRF-Token"] = csrf();
    }
    let response;
    try {
      response = await fetch(url, config);
    } catch {
      throw new Error("We couldn't reach the shop. Check your connection and try again.");
    }
    let result;
    try { result = await response.json(); } catch { result = {}; }
    if (!response.ok) throw new Error(result.error || "Something went wrong. Please try again.");
    if (result.csrfToken) $('meta[name="csrf-token"]').content = result.csrfToken;
    return result;
  }

  function toast(message) {
    const item = document.createElement("div");
    item.className = "toast show";
    item.setAttribute("role", "status");
    item.innerHTML = `<div class="d-flex"><div class="toast-body">${escapeHtml(message)}</div><button class="btn-close me-2 m-auto" aria-label="Close"></button></div>`;
    $("#toastContainer").append(item);
    $(".btn-close", item).addEventListener("click", () => item.remove());
    window.setTimeout(() => item.remove(), 3200);
  }

  function showModal(title, content) {
    $("#modalTitle").textContent = title;
    $("#modalBody").innerHTML = content;
    modal.show();
  }

  async function refreshState() {
    const result = await api("/api/state");
    state.user = result.user;
    state.wishlist = result.wishlist;
    state.cart = result.cart;
    $("#cartCount").textContent = state.cart.items.reduce((total, item) => total + item.quantity, 0);
    $("#wishlistCount").textContent = state.wishlist.length;
    $("#accountOpen").textContent = state.user ? state.user.name.split(" ")[0] : "Sign in";
  }

  function productCard(product, index) {
    const wished = state.wishlist.includes(product.id);
    const originalPrice = product.originalPrice || product.price;
    const discount = product.discountPercent || 0;
    const detailsUrl = `/products/${encodeURIComponent(product.id)}`;
    return `<article class="product-card" style="animation-delay:${Math.min(index, 9) * 35}ms">
      <div class="product-image-wrap"><a class="product-image-link" href="${detailsUrl}" aria-label="View ${escapeHtml(product.name)} details"><img class="product-image" src="${escapeHtml(product.image)}" alt="${escapeHtml(product.name)}" loading="lazy"></a>
        ${product.featured ? '<span class="product-label">A FAVOURITE</span>' : ""}
        <button class="wish-button ${wished ? "active" : ""}" data-action="wishlist" data-id="${escapeHtml(product.id)}" aria-label="${wished ? "Remove from" : "Add to"} wishlist">${wished ? "♥" : "♡"}</button>
        <a class="quick-view" data-action="details" data-id="${escapeHtml(product.id)}" href="${detailsUrl}">View the details ↗</a>
      </div>
      <div class="product-info"><span class="product-category">${escapeHtml(product.category)}</span>
        <div class="product-name-row"><a class="product-name" href="${detailsUrl}">${escapeHtml(product.name)}</a><span class="product-price">${money(product.price)}${originalPrice > product.price ? `<small class="card-original"><del>${money(originalPrice)}</del> ${discount}% off</small>` : ""}</span></div>
        <p class="product-description">${escapeHtml(product.description)}</p>
        <p class="card-stock ${product.stock > 0 ? "" : "out"}">${product.stock > 0 ? `${product.stock} in stock` : "Out of stock"}</p>
        ${product.stock > 0 ? '<button class="add-cart" data-action="add-cart" data-id="' + escapeHtml(product.id) + '">Add to your bag&nbsp; +</button>' : '<button class="add-cart" disabled>Currently unavailable</button>'}
      </div>
    </article>`;
  }

  function renderProducts() {
    let products = [...state.products];
    if (state.category !== "All") products = products.filter((item) => item.category === state.category);
    $("#productHeading").textContent = state.category === "All" ? "Handpicked for you" : state.category;
    const sort = $("#sortSelect").value;
    if (sort === "price-low") products.sort((a, b) => a.price - b.price);
    if (sort === "price-high") products.sort((a, b) => b.price - a.price);
    $("#searchResults").hidden = !state.query;
    $("#productGrid").hidden = Boolean(state.query);
    $(".center-action").hidden = Boolean(state.query) || !state.pagination
      || state.pagination.page >= state.pagination.pages;
    $("#recommendationSection").hidden = Boolean(state.query);
    if (state.query) {
      $("#productHeading").textContent = `Search results for “${state.query}”`;
      renderSearchResults();
      return;
    }
    $("#productGrid").innerHTML = products.map(productCard).join("")
      || '<p class="text-muted">No pieces found.</p>';
  }

  function renderSearchResults() {
    let products = [...state.searchResults];
    const sort = $("#sortSelect").value;
    if (sort === "price-low") products.sort((a, b) => a.price - b.price);
    if (sort === "price-high") products.sort((a, b) => b.price - a.price);
    const clearButton = '<button class="text-link clear-results" data-action="clear-search" type="button">Clear search ×</button>';
    if (!products.length) {
      $("#searchResults").innerHTML = `<p class="no-search-results">No products found</p>${clearButton}`;
      return;
    }
    $("#searchResults").innerHTML = `<div class="search-results-heading"><span>${products.length} ${products.length === 1 ? "matching piece" : "matching pieces"}</span>${clearButton}</div><div class="search-result-grid">${products.map((product) => `<article class="search-result-card">
      <a class="search-result-product" href="/products/${encodeURIComponent(product.id)}" aria-label="View ${escapeHtml(product.name)} details"><img src="${escapeHtml(product.image)}" alt="${escapeHtml(product.name)}" loading="lazy"><span>${escapeHtml(product.name)}</span></a>
      <div class="search-result-meta"><span>${money(product.price)}</span><a class="btn btn-outline-maroon" href="/products/${encodeURIComponent(product.id)}">View Details</a></div>
    </article>`).join("")}</div>`;
  }

  function renderSuggestions(products, query) {
    const suggestions = $("#searchSuggestions");
    if ($("#searchInput").value.trim() !== query || !query) return;
    if (!products.length) {
      suggestions.innerHTML = '<div class="suggestion-empty">No products found</div>';
      suggestions.hidden = false;
      return;
    }
    suggestions.innerHTML = products.slice(0, 6).map((product) =>
      `<button class="suggestion-item" type="button" role="option" data-action="search-suggestion" data-id="${escapeHtml(product.id)}"><img src="${escapeHtml(product.image)}" alt=""><span>${escapeHtml(product.name)}<small>${escapeHtml(product.category)}</small></span><strong>${money(product.price)}</strong></button>`
    ).join("");
    suggestions.hidden = false;
  }

  function resetSearchState() {
    $("#searchInput").value = "";
    $("#searchSuggestions").hidden = true;
    $("#searchSuggestions").replaceChildren();
    state.query = "";
    state.searchResults = [];
  }

  async function submitSearch() {
    const query = $("#searchInput").value.trim();
    if (!query) {
      resetSearchState();
      state.category = "All";
      renderCategories();
      renderProducts();
      return;
    }
    state.query = query;
    state.category = "All";
    state.searchResults = [];
    $("#searchSuggestions").hidden = true;
    renderCategories();
    renderProducts();
    try {
      const result = await api(`/api/products?q=${encodeURIComponent(query)}`);
      state.searchResults = result.products;
      renderProducts();
      $("#collections").scrollIntoView({ behavior: "smooth" });
    } catch (error) {
      state.searchResults = [];
      renderProducts();
      toast(error.message);
    }
  }

  function renderCategories() {
    $("#categoryList").innerHTML = ["All", ...state.categories].map((category) =>
      `<button class="category-pill ${state.category === category ? "active" : ""}" data-category="${escapeHtml(category)}">${escapeHtml(category)}</button>`
    ).join("");
  }

  function renderFilterOptions() {
    const category = $("#filterCategory");
    const material = $("#filterMaterial");
    const type = $("#filterType");
    if (!category || !material || !type) return;
    const oldCategory = state.filters.category || "";
    const oldMaterial = state.filters.material || "";
    const oldType = state.filters.jewelleryType || "";
    category.innerHTML = '<option value="">All categories</option>' + state.categories.map((item) => `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`).join("");
    material.innerHTML = '<option value="">All materials</option>' + state.materials.map((item) => `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`).join("");
    type.innerHTML = '<option value="">All types</option>' + state.jewelleryTypes.map((item) => `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`).join("");
    category.value = oldCategory;
    material.value = oldMaterial;
    type.value = oldType;
  }

  function renderRecommendations(products) {
    $("#recommendationGrid").innerHTML = products.map((product) =>
      `<a class="mini-product" href="/products/${encodeURIComponent(product.id)}"><img src="${escapeHtml(product.image)}" alt="${escapeHtml(product.name)}" loading="lazy"><span>${escapeHtml(product.name)}</span><small>${money(product.price)}</small></a>`
    ).join("");
  }

  async function loadRecommendations() {
    try { renderRecommendations((await api("/api/recommendations")).products); } catch (error) { toast(error.message); }
  }

  async function loadProducts(append = false) {
    const params = new URLSearchParams();
    if (state.category && state.category !== "All") params.set("category", state.category);
    if (state.collection) params.set("collection", state.collection);
    if (state.query) params.set("q", state.query);
    if (state.filters.material) params.set("material", state.filters.material);
    if (state.filters.jewelleryType) params.set("jewelleryType", state.filters.jewelleryType);
    if (state.filters.minPrice) params.set("minPrice", state.filters.minPrice);
    if (state.filters.maxPrice) params.set("maxPrice", state.filters.maxPrice);
    if (state.filters.discount) params.set("discount", state.filters.discount);
    if (state.filters.rating) params.set("rating", state.filters.rating);
    if (state.filters.availability) params.set("availability", state.filters.availability);
    params.set("sort", $("#sortSelect").value || "featured");
    params.set("limit", state.pageSize);
    params.set("page", append && state.pagination ? state.pagination.page + 1 : 1);
    const result = await api(`/api/products?${params.toString()}`);
    state.products = append ? [...state.products, ...result.products] : result.products;
    state.categories = result.categories;
    state.materials = result.materials || [];
    state.jewelleryTypes = result.jewelleryTypes || [];
    state.pagination = result.pagination;
    renderCategories();
    renderFilterOptions();
    renderProducts();
    fillTryOnProducts();
    await loadRecommendations();
  }

  async function details(product) {
    if (!product?.id) return;
    let related = [];
    try {
      await api(`/api/products/${encodeURIComponent(product.id)}/view`, { method: "POST" });
      const response = await api(`/api/products/${encodeURIComponent(product.id)}`);
      product = response.product;
      related = response.related || [];
    } catch (error) {
      toast(error.message);
    }
    const originalPrice = product.originalPrice || product.price;
    const discount = product.discountPercent || (originalPrice > product.price ? Math.round((originalPrice - product.price) * 100 / originalPrice) : 0);
    const images = product.images?.length ? product.images : [product.image];
    const reviews = product.reviews || [];
    showModal(product.name, `<div class="product-detail-layout">
      <div class="detail-gallery">${images.map((image, index) => `<img class="${index === 0 ? "active" : ""}" src="${escapeHtml(image)}" alt="${escapeHtml(product.name)} view ${index + 1}">`).join("")}</div>
      <div class="detail-info">
        <span class="product-category">${escapeHtml(product.category)}</span>
        <h3>${escapeHtml(product.name)}</h3>
        <div class="detail-rating"><strong>${escapeHtml(Number(product.rating || 4.5).toFixed(1))} ★</strong><span>${reviews.length ? `${reviews.length} verified review${reviews.length === 1 ? "" : "s"}` : "Sample collection · be the first to review"}</span></div>
        <div class="detail-price"><strong>${money(product.price)}</strong>${originalPrice > product.price ? `<del>${money(originalPrice)}</del><span>${discount}% off</span>` : ""}</div>
        <p>${escapeHtml(product.description)}</p>
        <dl class="detail-specs"><div><dt>Product ID</dt><dd>${escapeHtml(product.id)}</dd></div><div><dt>Material</dt><dd>${escapeHtml(product.material || "22K Gold")}</dd></div><div><dt>Jewellery type</dt><dd>${escapeHtml(product.jewelleryType || product.category)}</dd></div><div><dt>Weight</dt><dd>${product.weight ? `${escapeHtml(product.weight)} g` : "Varies by design"}</dd></div><div><dt>Designs</dt><dd>${escapeHtml((product.designs || ["Classic"]).join(", "))}</dd></div><div><dt>Availability</dt><dd>${product.stock > 0 ? `${product.stock} in stock` : "Out of stock"}</dd></div></dl>
        ${product.sampleInventory ? '<p class="sample-data-note">Sample inventory · clearly marked for demo and configuration purposes.</p>' : ""}
        <div class="detail-actions"><div class="detail-quantity"><button type="button" data-action="detail-quantity" data-change="-1" ${product.stock <= 0 ? "disabled" : ""}>−</button><span id="detailQuantity">1</span><button type="button" data-action="detail-quantity" data-change="1" ${product.stock <= 0 ? "disabled" : ""}>+</button></div><button class="btn btn-maroon" data-action="buy-now" data-id="${escapeHtml(product.id)}" ${product.stock <= 0 ? "disabled" : ""}>Buy Now</button><button class="btn btn-outline-maroon" data-action="wishlist" data-id="${escapeHtml(product.id)}">♡ Save</button></div>
      </div>
    </div>
    <div class="detail-related"><h3>Similar jewellery</h3><div id="detailRelatedGrid">${related.map((item) => `<button type="button" data-action="search-details" data-id="${escapeHtml(item.id)}"><img src="${escapeHtml(item.image)}" alt="${escapeHtml(item.name)}"><span>${escapeHtml(item.name)}</span><strong>${money(item.price)}</strong></button>`).join("")}</div></div>
    ${state.user ? `<form id="reviewForm" class="review-form" data-id="${escapeHtml(product.id)}"><strong>Share your experience</strong><label>Rating<select name="rating"><option value="5">5 - Excellent</option><option value="4">4 - Very good</option><option value="3">3 - Good</option><option value="2">2 - Fair</option><option value="1">1 - Needs improvement</option></select></label><textarea name="comment" minlength="3" maxlength="600" placeholder="Write your review" required></textarea><button class="btn btn-outline-maroon" type="submit">Submit review</button></form>` : '<p class="review-login">Sign in to write a review.</p>'}`);
  }

  function cartMarkup() {
    if (!state.cart.items.length) return '<p>Your bag is waiting for something lovely.</p><a class="btn btn-maroon" href="#collections" data-bs-dismiss="modal">Explore the collection</a>';
    const lines = state.cart.items.map((item) => `<div class="modal-product"><img src="${escapeHtml(item.image)}" alt="${escapeHtml(item.name)}"><div><h3>${escapeHtml(item.name)}</h3><p>${money(item.price)} each</p><div class="cart-line"><button data-action="quantity" data-id="${escapeHtml(item.id)}" data-quantity="${item.quantity - 1}" aria-label="Decrease quantity">−</button><span>${item.quantity}</span><button data-action="quantity" data-id="${escapeHtml(item.id)}" data-quantity="${item.quantity + 1}" aria-label="Increase quantity">+</button><strong>${money(item.lineTotal)}</strong><button class="remove-line" data-action="remove-cart" data-id="${escapeHtml(item.id)}" aria-label="Remove item">Remove</button></div></div></div>`).join("");
    return `${lines}<form id="couponForm" class="coupon-form"><input class="form-control" name="code" placeholder="Have a coupon code?" value="${escapeHtml(state.cart.couponCode || "")}"><button class="btn btn-outline-maroon">Apply</button></form>
      <div class="cart-summary"><span>Subtotal</span><strong>${money(state.cart.subtotal)}</strong></div>
      ${state.cart.discount ? `<div class="cart-summary"><span>Coupon (${escapeHtml(state.cart.couponCode)})</span><strong>−${money(state.cart.discount)}</strong></div>` : ""}
      <div class="cart-summary total"><span>Total</span><strong>${money(state.cart.total)}</strong></div>
      <p class="small text-muted">Shipping is confirmed with your order details.</p><button class="btn btn-maroon w-100" data-action="checkout">Continue to checkout <span>→</span></button>`;
  }

  async function openCart() {
    try { await refreshState(); showModal("Your shopping bag", cartMarkup()); }
    catch (error) { toast(error.message); }
  }

  async function openOrders() {
    await refreshState();
    if (!state.user) { authModal(); return; }
    try {
      const result = await api("/api/orders");
      showModal("Your order history", result.orders.length ? result.orders.map((order) => `<div class="cart-summary"><span><strong>${escapeHtml(order.orderId)}</strong><br><small>${new Date(order.createdAt).toLocaleDateString()} · ${escapeHtml(order.status)}</small></span><span><strong>${money(order.total)}</strong>${["Processing", "Confirmed"].includes(order.status) ? `<button class="btn btn-sm btn-outline-maroon ms-2" data-action="cancel-order" data-id="${escapeHtml(order.orderId)}">Cancel</button>` : ""}</span></div>`).join("") : "<p>Your first order is just waiting to happen.</p>");
    } catch (error) { toast(error.message); }
  }

  async function openWishlist() {
    await refreshState();
    let products = [];
    try {
      products = (await api("/api/wishlist")).products;
    } catch (error) {
      toast(error.message);
    }
    const content = products.length ? products.map((item) => `<div class="wishlist-row"><img src="${escapeHtml(item.image)}" alt="${escapeHtml(item.name)}"><span><strong>${escapeHtml(item.name)}</strong><small>${money(item.price)}</small></span><span><button class="btn btn-outline-maroon" data-action="wishlist-to-cart" data-id="${escapeHtml(item.id)}">Add to bag</button><button class="btn" data-action="wishlist-remove" data-id="${escapeHtml(item.id)}" aria-label="Remove ${escapeHtml(item.name)}">×</button></span></div>`).join("") : "<p>Pieces you save will be waiting here.</p>";
    showModal("Pieces you love", content);
  }

  function authModal(mode = "login") {
    const registering = mode === "register";
    showModal(registering ? "Create your account" : "Welcome back", `<form id="authForm">
      ${registering ? '<label class="form-label" for="authName">Your name</label><input class="form-control mb-3" id="authName" name="name" minlength="2" maxlength="80" required>' : ""}
      <label class="form-label" for="authEmail">Email address</label><input class="form-control mb-3" id="authEmail" name="email" type="email" autocomplete="email" required>
      <label class="form-label" for="authPassword">Password</label><input class="form-control mb-2" id="authPassword" name="password" type="password" minlength="${registering ? 10 : 1}" autocomplete="${registering ? "new-password" : "current-password"}" required>
      ${registering ? '<small class="text-muted">Please use at least 10 characters.</small>' : ""}
      <button class="btn btn-maroon w-100 mt-3">${registering ? "Create account" : "Sign in"}</button>
      <p class="text-center mt-3 mb-0"><button type="button" class="btn btn-link p-0" data-action="auth-mode" data-mode="${registering ? "login" : "register"}">${registering ? "Already have an account? Sign in" : "New here? Create an account"}</button></p>
    </form>`);
  }

  async function openAccount() {
    await refreshState();
    if (!state.user) { authModal(); return; }
    const adminButton = state.user.role === "admin" ? '<a class="btn btn-outline-maroon w-100 mt-2" href="/admin">Open admin portal</a><button class="btn btn-outline-maroon w-100 mt-2" data-action="admin">Open shop dashboard</button>' : "";
    const orderButton = state.user.role !== "admin" ? '<button class="btn btn-outline-maroon w-100 mt-2" data-action="orders">View my orders</button>' : "";
    showModal(`Vanakkam, ${state.user.name.split(" ")[0]}`, `<div class="cart-summary"><span>Name</span><strong>${escapeHtml(state.user.name)}</strong></div><div class="cart-summary"><span>Email</span><strong>${escapeHtml(state.user.email)}</strong></div><div class="cart-summary"><span>Your loyalty points</span><strong>${state.user.points || 0} pts</strong></div><button class="btn btn-outline-maroon w-100 mt-2" data-action="profile-edit">Edit profile</button><p class="small text-muted">Earn 1 point for every ₹1,000 spent. Keep collecting for a little reward.</p>${orderButton}${adminButton}<button class="btn btn-maroon w-100 mt-3" data-action="logout">Sign out</button>`);
  }

  function checkoutModal() {
    const user = state.user || {};
    showModal("Your details, and we're almost there", `<div class="checkout-summary mb-3"><strong>${state.cart.items.reduce((sum, item) => sum + item.quantity, 0)} pieces</strong> · ${money(state.cart.total)} total</div>
      <form id="checkoutForm"><div class="row g-2">
        <div class="col-sm-6"><label class="form-label">Full name</label><input class="form-control" name="name" value="${escapeHtml(user.name || "")}" maxlength="80" required></div>
        <div class="col-sm-6"><label class="form-label">Email</label><input class="form-control" name="email" type="email" value="${escapeHtml(user.email || "")}" required></div>
        <div class="col-sm-6"><label class="form-label">Phone</label><input class="form-control" name="phone" type="tel" pattern="[0-9+()\\-\\s]{8,18}" required></div>
        <div class="col-sm-6"><label class="form-label">Postal code</label><input class="form-control" name="postalCode" pattern="[A-Za-z0-9 -]{4,10}" required></div>
        <div class="col-12"><label class="form-label">Street address</label><input class="form-control" name="address" maxlength="240" required></div>
        <div class="col-12"><label class="form-label">City</label><input class="form-control" name="city" maxlength="80" required></div>
        <div class="col-12"><label class="form-label">Payment</label><select class="form-select" name="paymentMethod"><option value="online_demo">Online payment · demo mode (no charge)</option><option value="cash_on_delivery">Cash on delivery</option></select></div>
      </div><p class="small text-muted mt-3">Demo online checkout creates a test order only; it does not collect card details or charge you. Connect a payment provider before accepting real payments.</p><button class="btn btn-maroon w-100 mt-2">Place your order · ${money(state.cart.total)}</button></form>`);
  }

  async function submitQuiz(form) {
    const answers = [0, 1, 2, 3, 4].map((index) => {
      const checked = $(`input[name="q${index}"]:checked`, form);
      return checked ? Number(checked.value) : -1;
    });
    const result = await api("/api/quiz/submit", { method: "POST", body: JSON.stringify({ answers }) });
    const message = result.couponCode
      ? `Lovely! You scored ${result.score}/${result.total} and earned ${result.percent}% off. Your personal code is <strong>${escapeHtml(result.couponCode)}</strong> — use it in your bag.`
      : `You scored ${result.score}/${result.total}. Take another look through our collection and come back for another round!`;
    const feedback = (result.feedback || []).map((item, index) => `<li>${item.correct ? "✓" : "×"} Question ${index + 1}: ${item.correct ? "Correct" : `Answer ${item.correctAnswer + 1} was correct`}</li>`).join("");
    $("#quizResult").innerHTML = `${message}<ul class="quiz-feedback">${feedback}</ul>`;
    modal.hide();
    document.querySelector("#quizResult").scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function startQuiz() {
    const questions = [
      ["Which goddess is often depicted on South Indian temple jewellery?", ["Saraswati", "Lakshmi", "Durga"]],
      ["What are traditional South Indian coin necklaces commonly called?", ["Kasu mala", "Mango mala", "Vanki"]],
      ["A vaddanam is traditionally worn around the…", ["Wrist", "Neck", "Waist"]],
      ["Which motif is especially beloved in temple jewellery?", ["Lotus", "Snowflake", "Maple leaf"]],
      ["Jhumkas are traditionally worn on the…", ["Ankles", "Ears", "Waist"]],
    ];
    showModal("A little heritage, a little fun", `<form id="quizForm">${questions.map(([question, options], index) => `<fieldset class="quiz-question"><strong>${index + 1}. ${question}</strong>${options.map((option, answer) => `<label><input type="radio" name="q${index}" value="${answer}" required> ${option}</label>`).join("")}</fieldset>`).join("")}<button class="btn btn-maroon">See my score & reward →</button></form>`);
  }

  async function wishlistAction(productId, remove = false) {
    const method = remove || state.wishlist.includes(productId) ? "DELETE" : "POST";
    const result = await api(`/api/wishlist/${encodeURIComponent(productId)}`, { method });
    state.wishlist = result.wishlist;
    $("#wishlistCount").textContent = state.wishlist.length;
    renderProducts();
    await loadRecommendations();
    toast(method === "POST" ? "Saved to the pieces you love." : "Removed from your wishlist.");
  }

  function fillTryOnProducts() {
    const select = $("#tryOnProduct");
    select.innerHTML = state.products.filter((product) => product.category.includes("Necklace") || product.category.includes("Haram")).map((product) => `<option value="${escapeHtml(product.id)}">${escapeHtml(product.name)}</option>`).join("");
  }

  function showAdmin(tab = "overview") {
    if (!state.adminData) return;
    const data = state.adminData;
    const nav = `<div class="admin-nav"><button data-action="admin-tab" data-tab="overview">Overview</button><button data-action="admin-tab" data-tab="orders">Orders</button><button data-action="admin-tab" data-tab="products">Products</button><button data-action="admin-tab" data-tab="customers">Customers</button><button data-action="admin-tab" data-tab="coupons">Coupons</button></div>`;
    let body = "";
    if (tab === "overview") {
      body = `<div class="admin-kpis"><div class="admin-kpi">Products<b>${data.productCount}</b></div><div class="admin-kpi">Orders<b>${data.orderCount}</b></div><div class="admin-kpi">Customers<b>${data.customerCount}</b></div><div class="admin-kpi">Sales<b>${money(data.revenue)}</b></div></div><p class="small text-muted mt-3">Sales totals reflect orders placed in this store; payment integration is currently in demo mode.</p>`;
    } else if (tab === "orders") {
      body = `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Order</th><th>Customer</th><th>Total</th><th>Status</th></tr></thead><tbody>${data.orders.map((order) => `<tr><td>${escapeHtml(order.orderId)}</td><td>${escapeHtml(order.shipping.name)}</td><td>${money(order.total)}</td><td><select data-action="order-status" data-id="${escapeHtml(order.orderId)}">${["Processing", "Confirmed", "Packed", "Shipped", "Delivered", "Cancelled"].map((status) => `<option ${order.status === status ? "selected" : ""}>${status}</option>`).join("")}</select></td></tr>`).join("")}</tbody></table></div>`;
    } else if (tab === "products") {
      body = `<button class="btn btn-maroon mb-3" data-action="product-new">Add a piece +</button><div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Product</th><th>Category</th><th>Price</th><th>Manage</th></tr></thead><tbody>${data.products.map((item) => `<tr><td>${escapeHtml(item.name)}</td><td>${escapeHtml(item.category)}</td><td>${money(item.price)}</td><td><button class="btn btn-sm btn-outline-maroon" data-action="product-edit" data-id="${escapeHtml(item.id)}">Edit</button> <button class="btn btn-sm" data-action="product-delete" data-id="${escapeHtml(item.id)}">Delete</button></td></tr>`).join("")}</tbody></table></div>`;
    } else if (tab === "customers") {
      body = `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Name</th><th>Email</th><th>Loyalty points</th><th>Joined</th></tr></thead><tbody>${data.customers.map((user) => `<tr><td>${escapeHtml(user.name)}</td><td>${escapeHtml(user.email)}</td><td>${user.points || 0}</td><td>${new Date(user.createdAt).toLocaleDateString()}</td></tr>`).join("") || '<tr><td colspan="4">No customer accounts yet.</td></tr>'}</tbody></table></div>`;
    } else {
      body = `<form id="couponCreate" class="row g-2 mb-3"><div class="col-4"><input class="form-control" name="code" placeholder="CODE" minlength="4" maxlength="20" required></div><div class="col-3"><input class="form-control" name="percent" type="number" placeholder="% off" min="1" max="50" required></div><div class="col-3"><input class="form-control" name="minOrder" type="number" placeholder="Min ₹" min="0" value="0" required></div><div class="col-2"><button class="btn btn-maroon w-100">Add</button></div></form><div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Code</th><th>Discount</th><th>Minimum</th><th>Redeemed</th><th></th></tr></thead><tbody>${data.coupons.map((coupon) => `<tr><td>${escapeHtml(coupon.code)}</td><td>${coupon.percent}%</td><td>${money(coupon.minOrder || 0)}</td><td>${coupon.usedBy ? "Yes" : "No"}</td><td><button class="btn btn-sm" data-action="coupon-delete" data-id="${escapeHtml(coupon.code)}" aria-label="Delete coupon ${escapeHtml(coupon.code)}">Delete</button></td></tr>`).join("") || '<tr><td colspan="5">No coupons yet.</td></tr>'}</tbody></table></div>`;
    }
    showModal("Sri Lakshmi · Shop dashboard", `${nav}<div id="adminPane">${body}</div>`);
  }

  async function refreshAdmin(tab = "overview") {
    state.adminData = await api("/api/admin/summary");
    showAdmin(tab);
  }

  function productEditForm(product = {}) {
    const categories = [...new Set([...state.categories, "Bridal Necklaces", "Temple Jewellery", "Gold Earrings", "Bangles", "Vaddanam (Waist Belts)", "Maang Tikka", "Traditional Haram Sets", "Bridal Jewellery Sets"])];
    showModal(product.id ? "Edit this piece" : "Add a new piece", `<form id="productForm" data-id="${escapeHtml(product.id || "")}"><label class="form-label">Name</label><input class="form-control mb-2" name="name" value="${escapeHtml(product.name || "")}" maxlength="100" required><label class="form-label">Category</label><input class="form-control mb-2" name="category" list="categoryOptions" value="${escapeHtml(product.category || "")}" required><datalist id="categoryOptions">${categories.map((category) => `<option value="${escapeHtml(category)}">`).join("")}</datalist><div class="row g-2"><div class="col-6"><label class="form-label">Price (₹)</label><input class="form-control mb-2" name="price" type="number" min="1" value="${product.price || ""}" required></div><div class="col-6"><label class="form-label">Stock</label><input class="form-control mb-2" name="stock" type="number" min="0" value="${product.stock ?? 1}" required></div></div><label class="form-label">Image URL or local path</label><input class="form-control mb-2" name="image" type="text" placeholder="https://… or /static/…" value="${escapeHtml(product.image || "")}"><label class="form-label">Or upload an image (JPEG, PNG or WebP; up to 5 MB)</label><input class="form-control mb-2" name="imageUpload" type="file" accept="image/jpeg,image/png,image/webp"><label class="form-label">Description</label><textarea class="form-control mb-2" name="description" maxlength="600" required>${escapeHtml(product.description || "")}</textarea><label class="form-check-label mb-3"><input class="form-check-input" type="checkbox" name="featured" ${product.featured ? "checked" : ""}> Feature this piece</label><button class="btn btn-maroon w-100">Save piece</button></form>`);
  }

  $("#productGrid").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const { action, id } = button.dataset;
    try {
      if (action === "add-cart") {
        await api(`/api/cart/${encodeURIComponent(id)}`, { method: "POST" });
        await refreshState(); await loadRecommendations();
        if (button.dataset.closeModal) modal.hide();
        toast("A lovely choice — added to your bag.");
      } else if (action === "wishlist") await wishlistAction(id);
      else if (action === "details") {
        event.preventDefault();
        window.location.assign(`/products/${encodeURIComponent(id)}`);
      }
    } catch (error) { toast(error.message); }
  });

  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (button && !$("#productGrid").contains(button)) {
      const { action, id } = button.dataset;
      try {
        if (action === "details") {
          event.preventDefault();
          window.location.assign(`/products/${encodeURIComponent(id)}`);
        }
        else if (action === "search-details" || action === "search-suggestion") {
          const product = state.searchResults.find((item) => item.id === id)
            || state.products.find((item) => item.id === id);
          if (product) window.location.assign(`/products/${encodeURIComponent(product.id)}`);
          $("#searchSuggestions").hidden = true;
        }
        else if (action === "clear-search") {
          resetSearchState(); state.category = "All"; renderCategories(); renderProducts();
        }
        else if (action === "add-cart") { await api(`/api/cart/${encodeURIComponent(id)}`, { method: "POST" }); await refreshState(); if (button.dataset.closeModal) modal.hide(); toast("A lovely choice — added to your bag."); }
        else if (action === "wishlist") await wishlistAction(id);
        else if (action === "wishlist-remove") { await wishlistAction(id, true); await openWishlist(); }
        else if (action === "wishlist-to-cart") { await api(`/api/cart/${encodeURIComponent(id)}`, { method: "POST" }); await wishlistAction(id, true); await openWishlist(); }
        else if (action === "auth-mode") authModal(button.dataset.mode);
        else if (action === "checkout") checkoutModal();
        else if (action === "logout") { await api("/api/auth/logout", { method: "POST" }); await refreshState(); modal.hide(); toast("You are signed out. See you soon!"); }
        else if (action === "profile-edit") {
          showModal("Edit profile", `<form id="profileForm"><label class="form-label" for="profileName">Name</label><input class="form-control" id="profileName" name="name" minlength="2" maxlength="80" value="${escapeHtml(state.user.name)}" required><button class="btn btn-maroon w-100 mt-3">Save profile</button></form>`);
        }
        else if (action === "orders") {
          const result = await api("/api/orders");
          showModal("Your order history", result.orders.length ? result.orders.map((order) => `<div class="cart-summary"><span><strong>${escapeHtml(order.orderId)}</strong><br><small>${new Date(order.createdAt).toLocaleDateString()} · ${escapeHtml(order.status)}</small></span><span><strong>${money(order.total)}</strong>${["Processing", "Confirmed"].includes(order.status) ? `<button class="btn btn-sm btn-outline-maroon ms-2" data-action="cancel-order" data-id="${escapeHtml(order.orderId)}">Cancel</button>` : ""}</span></div>`).join("") : "<p>Your first order is just waiting to happen.</p>");
        } else if (action === "cancel-order") {
          if (window.confirm("Cancel this order?")) {
            await api(`/api/orders/${encodeURIComponent(id)}/cancel`, { method: "PATCH" });
            const result = await api("/api/orders");
            showModal("Your order history", result.orders.map((order) => `<div class="cart-summary"><span><strong>${escapeHtml(order.orderId)}</strong><br><small>${new Date(order.createdAt).toLocaleDateString()} · ${escapeHtml(order.status)}</small></span><strong>${money(order.total)}</strong></div>`).join(""));
            toast("Order cancelled.");
          }
        } else if (action === "admin") await refreshAdmin();
        else if (action === "admin-tab") showAdmin(button.dataset.tab);
        else if (action === "product-new") productEditForm();
        else if (action === "product-edit") productEditForm(state.adminData.products.find((item) => item.id === id));
        else if (action === "product-delete") {
          if (window.confirm("Remove this product from the collection?")) {
            await api(`/api/admin/products/${encodeURIComponent(id)}`, { method: "DELETE" });
            await loadProducts(); await refreshAdmin("products"); toast("Piece removed from your collection.");
          }
        }
        else if (action === "coupon-delete") {
          if (window.confirm("Remove this coupon?")) {
            await api(`/api/admin/coupons/${encodeURIComponent(id)}`, { method: "DELETE" });
            await refreshAdmin("coupons"); toast("Coupon removed.");
          }
        }
      } catch (error) { toast(error.message); }
    }
    const category = event.target.closest("[data-category]");
    if (category) {
      resetSearchState(); state.category = category.dataset.category; state.pageSize = 8;
      renderCategories(); renderProducts();
    }
  });

  $("#appModal").addEventListener("submit", async (event) => {
    const form = event.target;
    event.preventDefault();
    try {
      if (form.id === "authForm") {
        const values = Object.fromEntries(new FormData(form));
        const registering = Boolean(values.name);
        const result = await api(registering ? "/api/auth/register" : "/api/auth/login", { method: "POST", body: JSON.stringify(values) });
        state.user = result.user; await refreshState(); modal.hide(); toast(`Welcome${registering ? "" : " back"}, ${result.user.name.split(" ")[0]}!`);
      } else if (form.id === "couponForm") {
        await api("/api/coupons/apply", { method: "POST", body: JSON.stringify({ code: new FormData(form).get("code") }) });
        await refreshState(); showModal("Your shopping bag", cartMarkup()); toast("Your coupon is tucked in.");
      } else if (form.id === "checkoutForm") {
        const order = await api("/api/checkout", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
        await refreshState(); await loadRecommendations();
        showModal("A beautiful choice. Thank you.", `<div class="text-center py-3"><span style="font-size:38px;color:#b48b48">✧</span><h3 class="mt-2" style="font:25px var(--serif);color:#682630">Your order is in good hands.</h3><p>Order <strong>${escapeHtml(order.order.orderId)}</strong> · ${money(order.order.total)}</p><p class="small text-muted">Status: ${escapeHtml(order.order.status)}${order.order.paymentMethod === "online_demo" ? " · Test payment only" : ""}</p><p class="small">Keep your phone number handy to track your order.</p><button class="btn btn-maroon" data-bs-dismiss="modal">Continue exploring</button></div>`);
      } else if (form.id === "quizForm") await submitQuiz(form);
      else if (form.id === "productForm") {
        const formData = new FormData(form);
        const uploadedFile = formData.get("imageUpload");
        const values = Object.fromEntries(formData);
        delete values.imageUpload;
        if (uploadedFile instanceof File && uploadedFile.size > 0) {
          const imageData = new FormData();
          imageData.append("image", uploadedFile);
          const uploaded = await api("/api/admin/product-images", {
            method: "POST",
            body: imageData,
          });
          values.image = uploaded.image;
          values.images = [uploaded.image];
        }
        values.featured = form.elements.featured.checked;
        const id = form.dataset.id;
        await api(id ? `/api/admin/products/${encodeURIComponent(id)}` : "/api/admin/products", { method: id ? "PUT" : "POST", body: JSON.stringify(values) });
        await loadProducts(); await refreshAdmin("products"); toast("Your product details are saved.");
      } else if (form.id === "couponCreate") {
        await api("/api/admin/coupons", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
        await refreshAdmin("coupons"); toast("Coupon is ready to use.");
      } else if (form.id === "profileForm") {
        const result = await api("/api/me", { method: "PATCH", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
        state.user = result.user;
        await refreshState();
        modal.hide();
        toast("Profile updated.");
      } else if (form.id === "reviewForm") {
        const values = Object.fromEntries(new FormData(form));
        await api(`/api/products/${encodeURIComponent(form.dataset.id)}/reviews`, {
          method: "POST",
          body: JSON.stringify({ rating: Number(values.rating), comment: values.comment }),
        });
        await loadProducts();
        modal.hide();
        toast("Thank you — your review has been published.");
      }
    } catch (error) { toast(error.message); }
  });

  $("#appModal").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (button?.dataset.action === "detail-quantity") {
      const quantity = $("#detailQuantity");
      const next = Math.max(1, Math.min(20, Number(quantity.textContent) + Number(button.dataset.change)));
      quantity.textContent = String(next);
    } else if (button?.dataset.action === "buy-now") {
      try {
        const quantity = Number($("#detailQuantity")?.textContent || 1);
        for (let index = 0; index < quantity; index++) {
          await api(`/api/cart/${encodeURIComponent(button.dataset.id)}`, { method: "POST" });
        }
        await refreshState();
        modal.hide();
        checkoutModal();
      } catch (error) { toast(error.message); }
    } else if (button?.dataset.action === "quantity") {
      try {
        await api(`/api/cart/${encodeURIComponent(button.dataset.id)}`, { method: "PATCH", body: JSON.stringify({ quantity: Number(button.dataset.quantity) }) });
        await refreshState(); showModal("Your shopping bag", cartMarkup());
      } catch (error) { toast(error.message); }
    } else if (button?.dataset.action === "remove-cart") {
      try {
        await api(`/api/cart/${encodeURIComponent(button.dataset.id)}`, { method: "DELETE" });
        await refreshState(); showModal("Your shopping bag", cartMarkup());
      } catch (error) { toast(error.message); }
    } else if (button?.dataset.action === "order-status") {
      try {
        const orderId = button.dataset.id;
        await api(`/api/admin/orders/${encodeURIComponent(orderId)}`, { method: "PATCH", body: JSON.stringify({ status: button.value }) });
        await refreshAdmin("orders"); toast("Order status updated.");
      } catch (error) { toast(error.message); }
    }
  });

  $("#categoryList").addEventListener("click", (event) => {
    const button = event.target.closest("[data-category]");
    if (button) {
      resetSearchState(); state.category = button.dataset.category; state.collection = ""; state.pageSize = 12;
      loadProducts().then(() => $("#collections").scrollIntoView({ behavior: "smooth" }));
    }
  });
  $("#sortSelect").addEventListener("change", () => {
    if (state.query) renderSearchResults();
    else loadProducts();
  });
  $("#showMore").addEventListener("click", () => {
    if (state.pagination && state.pagination.page < state.pagination.pages) {
      loadProducts(true);
    }
  });
  $("#cartOpen").addEventListener("click", openCart);
  $("#wishlistOpen").addEventListener("click", openWishlist);
  $("#accountOpen").addEventListener("click", openAccount);
  $("#footerAccount").addEventListener("click", openAccount);
  $("#searchToggle").addEventListener("click", () => {
    $("#searchInput").focus();
    $("#searchForm").scrollIntoView({ behavior: "smooth", block: "center" });
  });
  $("#searchForm").addEventListener("submit", (event) => {
    event.preventDefault();
    submitSearch();
  });
  $("#clearSearch").addEventListener("click", () => {
    resetSearchState(); state.category = "All"; state.collection = ""; state.filters = {}; loadProducts();
    $("#searchInput").focus();
  });
  $("#searchInput").addEventListener("input", () => {
    const query = $("#searchInput").value.trim();
    window.clearTimeout(suggestionTimer);
    const requestId = ++suggestionRequest;
    if (!query) {
      $("#searchSuggestions").hidden = true;
      $("#searchSuggestions").replaceChildren();
      return;
    }
    suggestionTimer = window.setTimeout(async () => {
      try {
        const result = await api(`/api/products?q=${encodeURIComponent(query)}`);
        if (requestId === suggestionRequest) renderSuggestions(result.products, query);
      } catch (error) {
        if (requestId === suggestionRequest) toast(error.message);
      }
    }, 180);
  });
  document.addEventListener("click", (event) => {
    if (!$("#searchForm").contains(event.target)) $("#searchSuggestions").hidden = true;
  });
  function closeSidebar() {
    $("#sideDrawer").classList.remove("open");
    $("#sideDrawer").setAttribute("aria-hidden", "true");
    $("#sidebarBackdrop").classList.remove("open");
    $("#openSidebar").setAttribute("aria-expanded", "false");
  }
  $("#openSidebar").addEventListener("click", () => {
    $("#sideDrawer").classList.add("open");
    $("#sideDrawer").setAttribute("aria-hidden", "false");
    $("#sidebarBackdrop").classList.add("open");
    $("#openSidebar").setAttribute("aria-expanded", "true");
  });
  $("#closeSidebar").addEventListener("click", closeSidebar);
  $("#sidebarBackdrop").addEventListener("click", closeSidebar);
  $("#categorySectionToggle").addEventListener("click", () => {
    const list = $("#drawerCategoryList");
    const expanded = $("#categorySectionToggle").getAttribute("aria-expanded") === "true";
    list.hidden = expanded;
    $("#categorySectionToggle").setAttribute("aria-expanded", String(!expanded));
    $("#categorySectionToggle span").textContent = expanded ? "＋" : "−";
  });
  document.querySelector(".side-drawer").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const action = button.dataset.action;
    closeSidebar();
    if (action === "drawer-category") {
      resetSearchState();
      state.category = button.dataset.category;
      state.collection = "";
      state.filters = {};
      await loadProducts();
      $("#collections").scrollIntoView({ behavior: "smooth" });
    } else if (action === "drawer-collection") {
      resetSearchState();
      state.category = "All";
      state.collection = button.dataset.collection;
      state.filters = {};
      await loadProducts();
      $("#collections").scrollIntoView({ behavior: "smooth" });
    } else if (action === "drawer-offers") {
      document.querySelector(".offer-banner").scrollIntoView({ behavior: "smooth" });
    } else if (action === "drawer-quiz") {
      $("#quiz").scrollIntoView({ behavior: "smooth" });
    } else if (action === "wishlist-open") {
      await openWishlist();
    } else if (action === "cart-open") {
      await openCart();
    } else if (action === "account-open") {
      await openAccount();
    } else if (action === "orders-open") {
      await openOrders();
    }
  });
  $("#filterToggle").addEventListener("click", () => {
    $("#filterPanel").hidden = !$("#filterPanel").hidden;
  });
  $("#applyFilters").addEventListener("click", async () => {
    resetSearchState();
    state.category = $("#filterCategory").value || "All";
    state.collection = "";
    state.filters = {
      category: state.category,
      material: $("#filterMaterial").value,
      jewelleryType: $("#filterType").value,
      minPrice: $("#filterMinPrice").value,
      maxPrice: $("#filterMaxPrice").value,
      discount: $("#filterDiscount").value,
      rating: $("#filterRating").value,
      availability: $("#filterAvailability").value,
    };
    await loadProducts();
    const count = Object.values(state.filters).filter(Boolean).length;
    $("#activeFilterCount").textContent = count ? `(${count})` : "";
  });
  $("#clearFilters").addEventListener("click", async () => {
    resetSearchState();
    state.category = "All";
    state.collection = "";
    state.filters = {};
    $("#filterCategory").value = "";
    $("#filterMaterial").value = "";
    $("#filterType").value = "";
    $("#filterMinPrice").value = "";
    $("#filterMaxPrice").value = "";
    $("#filterDiscount").value = "";
    $("#filterRating").value = "";
    $("#filterAvailability").value = "";
    $("#activeFilterCount").textContent = "";
    await loadProducts();
  });
  $("#startQuiz").addEventListener("click", startQuiz);

  $("#trackingForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await api("/api/orders/track", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(event.currentTarget))) });
      $("#trackingResult").innerHTML = `<strong>${escapeHtml(result.orderId)}</strong> · ${escapeHtml(result.status)} · ${result.items.map((item) => `${escapeHtml(item.name)} × ${item.quantity}`).join(", ")}`;
    } catch (error) { $("#trackingResult").textContent = error.message; }
  });

  $("#tryOnUpload").addEventListener("change", (event) => {
    const file = event.target.files[0];
    if (!file) return;
    if (!file.type.startsWith("image/") || file.size > 8 * 1024 * 1024) { toast("Choose an image smaller than 8 MB."); event.target.value = ""; return; }
    const reader = new FileReader();
    reader.onload = () => {
      $("#tryOnPerson").src = reader.result;
      $("#tryOnPerson").hidden = false;
      $(".tryon-placeholder").hidden = true;
      $("#necklaceOverlay").hidden = false;
    };
    reader.onerror = () => toast("We could not open that photo. Please choose another one.");
    reader.readAsDataURL(file);
  });
  $("#overlaySize").addEventListener("input", (event) => {
    $("#necklaceOverlay").style.width = `${event.target.value}px`;
  });
  $("#tryOnProduct").addEventListener("change", (event) => {
    const product = state.products.find((item) => item.id === event.target.value);
    if (product) $("#necklaceOverlay").setAttribute("aria-label", `Previewing ${product.name}`);
  });

  $("#chatLauncher").addEventListener("click", () => { $("#chatPanel").hidden = !$("#chatPanel").hidden; });
  $("#chatClose").addEventListener("click", () => { $("#chatPanel").hidden = true; });
  $("#chatForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#chatInput");
    const message = input.value.trim();
    if (!message) return;
    const messages = $("#chatMessages");
    messages.insertAdjacentHTML("beforeend", `<div class="chat-bubble user">${escapeHtml(message)}</div>`);
    input.value = "";
    try {
      const result = await api("/api/chat", { method: "POST", body: JSON.stringify({ message }) });
      messages.insertAdjacentHTML("beforeend", `<div class="chat-bubble assistant">${escapeHtml(result.reply)}</div>`);
    } catch (error) { messages.insertAdjacentHTML("beforeend", `<div class="chat-bubble assistant">${escapeHtml(error.message)}</div>`); }
    messages.scrollTop = messages.scrollHeight;
  });

  $("#newsletterForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const email = $("#newsletterEmail").value;
      const result = await api("/api/newsletter", { method: "POST", body: JSON.stringify({ email }) });
      $("#newsletterMessage").textContent = result.message;
      toast(result.message);
    } catch (error) {
      $("#newsletterMessage").textContent = error.message;
    }
  });
  $("#languageSelect").addEventListener("change", (event) => {
    document.documentElement.lang = event.target.value;
    $$("[data-i18n]").forEach((element) => {
      const key = element.dataset.i18n;
      element.textContent = translations[event.target.value][key] || translations.en[key] || element.textContent;
    });
  });

  (async () => {
    try {
      await refreshState();
      await loadProducts();
      if (new URLSearchParams(window.location.search).get("checkout") === "1") {
        window.history.replaceState(null, "", window.location.pathname);
        if (state.cart.items.length) checkoutModal();
      }
    }
    catch (error) { toast(error.message); }
  })();
})();
