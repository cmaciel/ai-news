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

function el(tag, props = {}) {
  return Object.assign(document.createElement(tag), props);
}

// Collapsed: tag, title, source line and a small picture. Expanded: full picture, summary, link to the article.
function card(item) {
  const li = el("li", { className: "card" });
  const details = el("details");
  const head = el("summary", { className: "head" });
  const text = el("div", { className: "headtext" });
  text.append(
    el("span", { className: "tag", textContent: categoryLabel(item.category) }),
    el("h2", { textContent: item.title }),
    el("span", { className: "src", textContent: sourceLine(item.sources ?? []) }),
  );
  head.append(text);
  const src = safeImage(item.image);
  const onError = (img) => img.addEventListener("error", () => img.remove()); // a missing file must not leave a gap
  if (src) {
    const small = el("img", { className: "thumb-sm", src, alt: "", loading: "lazy", decoding: "async" });
    onError(small);
    head.append(small);
  }
  const body = el("div", { className: "body" });
  if (src) {
    const big = el("img", { className: "thumb", src, alt: "", loading: "lazy", decoding: "async" });
    onError(big);
    body.append(big);
  }
  body.append(el("p", { textContent: item.summary }));
  const href = safeUrl(item.url);
  if (href) {
    const a = el("a", { className: "read", href, textContent: "Read article ↗" });
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    body.append(a);
  }
  details.append(head, body);
  li.append(details);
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
