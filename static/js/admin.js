(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const form = $("#adminProductForm");
  const staffForm = $("#adminStaffForm");
  const list = $("#adminProductList");
  const staffList = $("#adminStaffList");
  const imageInput = $("#productImage");
  const preview = $("#imagePreview");
  const money = (amount) => new Intl.NumberFormat("en-IN", {
    style: "currency", currency: "INR", maximumFractionDigits: 0,
  }).format(Number(amount) || 0);
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const csrf = () => $('meta[name="csrf-token"]').content;
  let products = [];
  let adminUsers = [];
  let currentImage = "";
  let selectedPreviewUrl = "";

  async function api(url, options = {}) {
    const isFormData = options.body instanceof FormData;
    const headers = { ...(options.headers || {}) };
    if (options.body && !isFormData) headers["Content-Type"] = "application/json";
    if (["POST", "PUT", "PATCH", "DELETE"].includes((options.method || "GET").toUpperCase())) {
      headers["X-CSRF-Token"] = csrf();
    }
    let response;
    try {
      response = await fetch(url, { ...options, headers, credentials: "same-origin" });
    } catch {
      throw new Error("Could not reach the shop. Check your connection and try again.");
    }
    let result;
    try { result = await response.json(); } catch { result = {}; }
    if (!response.ok) throw new Error(result.error || "The request could not be completed.");
    if (result.csrfToken) $('meta[name="csrf-token"]').content = result.csrfToken;
    return result;
  }

  function showMessage(message, isError = false) {
    const target = $("#formMessage");
    target.textContent = message;
    target.classList.toggle("is-error", isError);
  }

  function renderProducts() {
    const query = $("#productFilter").value.trim().toLocaleLowerCase();
    const visible = products.filter((product) =>
      `${product.name} ${product.category}`.toLocaleLowerCase().includes(query));
    if (!visible.length) {
      list.innerHTML = `<div class="admin-empty">${products.length ? "No pieces match that search." : "Your catalogue is empty. Add your first jewellery piece using the form."}</div>`;
      return;
    }
    list.innerHTML = visible.map((product) => `<article class="admin-product-row">
      <img src="${escapeHtml(product.image)}" alt="${escapeHtml(product.name)}" loading="lazy">
      <div class="admin-product-info"><strong>${escapeHtml(product.name)}</strong><span>${escapeHtml(product.category)} · ${Number(product.stock) || 0} in stock</span></div>
      <strong class="admin-product-price">${money(product.price)}</strong>
      <div class="admin-product-actions">
        <button type="button" class="btn btn-sm btn-outline-maroon" data-edit-product="${escapeHtml(product.id)}">Edit</button>
        <button type="button" class="btn btn-sm btn-outline-danger" data-delete-product="${escapeHtml(product.id)}">Remove</button>
      </div>
    </article>`).join("");
  }

  function renderAdminUsers() {
    if (!adminUsers.length) {
      staffList.innerHTML = '<p class="admin-empty">No additional admin accounts yet.</p>';
      return;
    }
    staffList.innerHTML = adminUsers.map((user) => `<article class="admin-staff-row">
      <span class="admin-staff-avatar" aria-hidden="true">${escapeHtml((user.name || "?").slice(0, 1).toUpperCase())}</span>
      <span><strong>${escapeHtml(user.name)}</strong><small>${escapeHtml(user.email)}</small></span>
      <span class="admin-staff-date">${user.createdAt ? new Date(user.createdAt).toLocaleDateString() : ""}</span>
    </article>`).join("");
  }

  async function refresh() {
    list.innerHTML = '<p class="admin-loading">Loading your jewellery catalogue…</p>';
    const [data, staffData] = await Promise.all([
      api("/api/admin/summary"),
      api("/api/admin/users"),
    ]);
    products = data.products || [];
    adminUsers = staffData.users || [];
    $("#adminProductCount").textContent = String(data.productCount ?? products.length);
    $("#adminOrderCount").textContent = String(data.orderCount ?? 0);
    $("#adminCustomerCount").textContent = String(data.customerCount ?? 0);
    renderProducts();
    renderAdminUsers();
  }

  function showImage(url, label) {
    $("#imagePreviewPhoto").src = url || "";
    $("#imagePreviewLabel").textContent = label;
    preview.hidden = !url;
  }

  function resetForm() {
    if (selectedPreviewUrl) URL.revokeObjectURL(selectedPreviewUrl);
    selectedPreviewUrl = "";
    currentImage = "";
    form.reset();
    form.elements.productId.value = "";
    form.elements.stock.value = "1";
    form.elements.material.value = "22K Gold";
    form.elements.sampleInventory.checked = true;
    $("#productFormHeading").textContent = "Add a jewellery piece";
    $("#photoRequirement").textContent = "(required · JPEG, PNG or WebP, up to 5 MB)";
    imageInput.required = true;
    $("#saveProductButton").textContent = "Add product to storefront";
    $("#resetProductForm").hidden = true;
    showImage("", "");
    showMessage("");
  }

  function editProduct(product) {
    if (!product) return;
    if (selectedPreviewUrl) URL.revokeObjectURL(selectedPreviewUrl);
    selectedPreviewUrl = "";
    currentImage = product.image || "";
    form.elements.productId.value = product.id;
    form.elements.name.value = product.name || "";
    form.elements.category.value = product.category || "";
    form.elements.price.value = product.price || "";
    form.elements.originalPrice.value = product.originalPrice || "";
    form.elements.stock.value = product.stock ?? 0;
    form.elements.weight.value = product.weight || "";
    form.elements.material.value = product.material || "";
    form.elements.description.value = product.description || "";
    form.elements.featured.checked = Boolean(product.featured);
    form.elements.sampleInventory.checked = Boolean(product.sampleInventory);
    imageInput.value = "";
    imageInput.required = false;
    $("#productFormHeading").textContent = "Edit jewellery piece";
    $("#photoRequirement").textContent = "(optional · choose a new photo to replace the current one)";
    $("#saveProductButton").textContent = "Save product changes";
    $("#resetProductForm").hidden = false;
    showImage(product.image, "Current product photo — select another to replace it");
    showMessage("");
    $("#productName").focus();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  imageInput.addEventListener("change", () => {
    if (selectedPreviewUrl) URL.revokeObjectURL(selectedPreviewUrl);
    selectedPreviewUrl = "";
    const file = imageInput.files[0];
    if (file) {
      selectedPreviewUrl = URL.createObjectURL(file);
      showImage(selectedPreviewUrl, "Selected product photo preview");
    }
    else if (currentImage) showImage(currentImage, "Current product photo");
    else showImage("", "");
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = $("#saveProductButton");
    button.disabled = true;
    showMessage("Saving your product…");
    try {
      const values = Object.fromEntries(new FormData(form));
      const productId = values.productId;
      const uploadedFile = imageInput.files[0];
      delete values.productId;
      delete values.imageUpload;
      values.featured = form.elements.featured.checked;
      values.sampleInventory = form.elements.sampleInventory.checked;
      values.originalPrice = values.originalPrice || values.price;
      values.images = currentImage ? [currentImage] : [];

      if (uploadedFile) {
        const imageData = new FormData();
        imageData.append("image", uploadedFile);
        const uploaded = await api("/api/admin/product-images", {
          method: "POST",
          body: imageData,
        });
        values.image = uploaded.image;
        values.images = [uploaded.image];
      } else if (productId) {
        values.image = currentImage;
      } else {
        throw new Error("Choose a product photo before adding this piece.");
      }

      await api(
        productId ? `/api/admin/products/${encodeURIComponent(productId)}` : "/api/admin/products",
        { method: productId ? "PUT" : "POST", body: JSON.stringify(values) },
      );
      resetForm();
      await refresh();
      showMessage("Product saved and added to the storefront.");
    } catch (error) {
      showMessage(error.message, true);
    } finally {
      button.disabled = false;
    }
  });

  staffForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = $('button[type="submit"]', staffForm);
    button.disabled = true;
    $("#staffMessage").textContent = "Creating admin login…";
    $("#staffMessage").classList.remove("is-error");
    try {
      const values = Object.fromEntries(new FormData(staffForm));
      await api("/api/admin/users", {
        method: "POST",
        body: JSON.stringify(values),
      });
      staffForm.reset();
      $("#staffMessage").textContent = "Admin login created. Share the username and password securely with this person.";
      await refresh();
    } catch (error) {
      $("#staffMessage").textContent = error.message;
      $("#staffMessage").classList.add("is-error");
    } finally {
      button.disabled = false;
    }
  });

  list.addEventListener("click", async (event) => {
    const editButton = event.target.closest("[data-edit-product]");
    if (editButton) {
      editProduct(products.find((product) => product.id === editButton.dataset.editProduct));
      return;
    }
    const deleteButton = event.target.closest("[data-delete-product]");
    if (!deleteButton || !window.confirm("Remove this product from the storefront?")) return;
    deleteButton.disabled = true;
    try {
      await api(`/api/admin/products/${encodeURIComponent(deleteButton.dataset.deleteProduct)}`, {
        method: "DELETE",
      });
      await refresh();
    } catch (error) {
      window.alert(error.message);
      deleteButton.disabled = false;
    }
  });

  $("#productFilter").addEventListener("input", renderProducts);
  $("#resetProductForm").addEventListener("click", resetForm);
  $("#adminLogout").addEventListener("click", async () => {
    try {
      await api("/api/auth/logout", { method: "POST", body: "{}" });
      window.location.assign("/");
    } catch (error) {
      window.alert(error.message);
    }
  });

  refresh().catch((error) => {
    list.innerHTML = `<div class="admin-empty admin-error">${escapeHtml(error.message)} <a href="/">Return to the shop</a></div>`;
  });
})();
