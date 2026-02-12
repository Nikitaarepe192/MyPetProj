const menu = [
  { id: 1, name: "Филадельфия", desc: "Лосось, сливочный сыр, огурец", price: 490 },
  { id: 2, name: "Калифорния", desc: "Краб, авокадо, огурец, икра", price: 430 },
  { id: 3, name: "Сяке Маки", desc: "Лосось и рис", price: 290 },
  { id: 4, name: "Эби Маки", desc: "Креветка, соус, нори", price: 310 },
  { id: 5, name: "Темпура ролл", desc: "Хрустящий ролл с креветкой", price: 450 },
  { id: 6, name: "Сет Мини", desc: "16 кусочков ассорти", price: 790 }
];

const state = {
  items: new Map(),
  totalCount: 0,
  totalPrice: 0
};

const tg = window.Telegram?.WebApp;

const ui = {
  menuList: document.getElementById("menuList"),
  cartBtn: document.getElementById("cartBtn"),
  cartCount: document.getElementById("cartCount"),
  totalPrice: document.getElementById("totalPrice"),
  orderBtn: document.getElementById("orderBtn"),
  cartSheet: document.getElementById("cartSheet"),
  cartBackdrop: document.getElementById("cartBackdrop"),
  closeCartBtn: document.getElementById("closeCartBtn"),
  clearCartBtn: document.getElementById("clearCartBtn"),
  checkoutCartBtn: document.getElementById("checkoutCartBtn"),
  cartItems: document.getElementById("cartItems")
};

function initTelegram() {
  if (!tg) {
    return;
  }

  tg.ready();
  tg.expand();

  if (tg.themeParams?.bg_color) {
    document.documentElement.style.setProperty("--bg", tg.themeParams.bg_color);
  }
}

function formatCurrency(value) {
  return `${value} ₽`;
}

function openCart() {
  ui.cartSheet.classList.add("open");
  ui.cartSheet.setAttribute("aria-hidden", "false");
}

function closeCart() {
  ui.cartSheet.classList.remove("open");
  ui.cartSheet.setAttribute("aria-hidden", "true");
}

function renderMenu() {
  ui.menuList.innerHTML = menu
    .map(
      (item) => `
      <article class="menu-item glass">
        <div>
          <h2 class="menu-title">${item.name}</h2>
          <p class="menu-desc">${item.desc}</p>
          <p class="menu-price">${formatCurrency(item.price)}</p>
        </div>
        <button class="add-btn" data-id="${item.id}">+ Добавить</button>
      </article>
    `
    )
    .join("");
}

function renderCart() {
  const rows = Array.from(state.items.entries()).map(([itemId, qty]) => {
    const item = menu.find((m) => m.id === itemId);
    if (!item) {
      return "";
    }

    return `
      <article class="cart-row">
        <div>
          <p class="cart-row-title">${item.name}</p>
          <p class="cart-row-price">${qty} x ${item.price} ₽ = ${qty * item.price} ₽</p>
        </div>
        <div class="qty">
          <button class="qty-btn" data-action="decrease" data-id="${item.id}">-</button>
          <strong>${qty}</strong>
          <button class="qty-btn" data-action="increase" data-id="${item.id}">+</button>
        </div>
      </article>
    `;
  });

  ui.cartItems.innerHTML = rows.length
    ? rows.join("")
    : '<p class="empty-cart">Корзина пока пустая</p>';
}

function updateTotals() {
  ui.cartCount.textContent = String(state.totalCount);
  ui.totalPrice.textContent = formatCurrency(state.totalPrice);
  ui.orderBtn.disabled = state.totalCount === 0;
  ui.checkoutCartBtn.disabled = state.totalCount === 0;
  renderCart();

  if (!tg) {
    return;
  }

  if (state.totalCount > 0) {
    tg.MainButton.setText(`Оплатить · ${state.totalPrice} ₽`);
    tg.MainButton.show();
  } else {
    tg.MainButton.hide();
  }
}

function recalcTotals() {
  let count = 0;
  let total = 0;

  for (const [itemId, qty] of state.items.entries()) {
    const item = menu.find((m) => m.id === itemId);
    if (!item) {
      continue;
    }

    count += qty;
    total += qty * item.price;
  }

  state.totalCount = count;
  state.totalPrice = total;
  updateTotals();
}

function changeItemQty(itemId, delta) {
  const item = menu.find((m) => m.id === itemId);
  if (!item) {
    return;
  }

  const currentQty = state.items.get(itemId) || 0;
  const nextQty = currentQty + delta;

  if (nextQty <= 0) {
    state.items.delete(itemId);
  } else {
    state.items.set(itemId, nextQty);
  }

  recalcTotals();
}

function clearCart() {
  state.items.clear();
  recalcTotals();
}

function buildPayload() {
  const positions = Array.from(state.items.entries()).map(([id, qty]) => {
    const item = menu.find((m) => m.id === id);

    return {
      id,
      name: item?.name,
      qty,
      price: item?.price,
      amount: qty * (item?.price || 0)
    };
  });

  return {
    type: "checkout",
    currency: "KZT",
    items: positions,
    totalCount: state.totalCount,
    totalPrice: state.totalPrice,
    createdAt: new Date().toISOString()
  };
}

function submitOrder() {
  if (state.totalCount === 0) {
    return;
  }

  const payload = buildPayload();

  if (tg) {
    tg.sendData(JSON.stringify(payload));
    tg.HapticFeedback?.notificationOccurred("success");
    tg.showPopup({
      title: "Переходим в чат",
      message: "Выберите способ оплаты в боте: карта или Kaspi.",
      buttons: [{ type: "ok", text: "Понятно" }]
    });
    tg.close();
    return;
  }

  alert("Заказ отправлен в бот: " + JSON.stringify(payload, null, 2));
}

ui.menuList.addEventListener("click", (event) => {
  const button = event.target.closest("button.add-btn");
  if (!button) {
    return;
  }

  changeItemQty(Number(button.dataset.id), 1);
});

ui.cartItems.addEventListener("click", (event) => {
  const button = event.target.closest("button.qty-btn");
  if (!button) {
    return;
  }

  const itemId = Number(button.dataset.id);
  const action = button.dataset.action;
  changeItemQty(itemId, action === "increase" ? 1 : -1);
});

ui.cartBtn.addEventListener("click", openCart);
ui.cartBackdrop.addEventListener("click", closeCart);
ui.closeCartBtn.addEventListener("click", closeCart);
ui.clearCartBtn.addEventListener("click", clearCart);
ui.checkoutCartBtn.addEventListener("click", submitOrder);
ui.orderBtn.addEventListener("click", submitOrder);

if (tg) {
  tg.MainButton.onClick(submitOrder);
}

initTelegram();
renderMenu();
updateTotals();
