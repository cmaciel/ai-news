import { CATEGORIES, categoryLabel, filterItems, safeImage, safeUrl, sourceLine, timeAgo } from "./lib.js";

const $ = (id) => document.getElementById(id);
const state = { items: [], category: "all" };

function setStatus(message) {
  $("status").hidden = !message;
  $("status").textContent = message ?? "";
}

function renderChips() {
  const nav = $("chips");
  nav.replaceChildren();
  for (const value of ["all", ...CATEGORIES]) {
    const b = document.createElement("button");
    b.className = "chip";
    b.type = "button";
    b.textContent = value === "all" ? "All" : categoryLabel(value);
    b.setAttribute("aria-pressed", String(value === state.category));
    b.addEventListener("click", () => {
      state.category = value;
      renderChips();
      renderList();
    });
    nav.append(b);
  }
}

function card(item) {
  const li = document.createElement("li");
  li.className = "card";
  const tag = Object.assign(document.createElement("span"), { className: "tag", textContent: categoryLabel(item.category) });
  const h2 = Object.assign(document.createElement("h2"), { textContent: item.title });
  const p = Object.assign(document.createElement("p"), { textContent: item.summary });
  const meta = document.createElement("div");
  meta.className = "meta";
  meta.append(Object.assign(document.createElement("span"), { textContent: sourceLine(item.sources ?? []) }));
  const href = safeUrl(item.url);
  if (href) {
    const a = Object.assign(document.createElement("a"), { className: "read", href, textContent: "Read article ↗" });
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    meta.append(a);
  }
  const src = safeImage(item.image);
  if (src) {
    const img = document.createElement("img");
    img.className = "thumb";
    img.src = src;
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.addEventListener("error", () => img.remove()); // a missing file must not leave a gap
    li.append(img);
  }
  li.append(tag, h2, p, meta);
  return li;
}

function renderList() {
  const shown = filterItems(state.items, state.category);
  $("list").replaceChildren(...shown.map(card));
  if (state.items.length === 0) setStatus("No items yet. Check back after the next update.");
  else if (shown.length === 0) setStatus("Nothing in this category right now.");
  else setStatus(null);
}

async function load() {
  try {
    const res = await fetch("feed.json", { cache: "no-cache" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const feed = await res.json();
    state.items = Array.isArray(feed.items) ? feed.items : [];
    $("updated").textContent = feed.generated_at ? `Updated ${timeAgo(feed.generated_at)}` : "";
    renderList();
  } catch {
    $("updated").textContent = "";
    $("list").replaceChildren();
    setStatus("Couldn't load the digest. Check your connection.");
  }
}

renderChips();
load();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
