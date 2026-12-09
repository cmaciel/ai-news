// Pure helpers for the reader; no DOM access so they can be unit-tested with `node --test`.
export const CATEGORIES = ["model_release", "architecture", "optimization", "deployment", "robotics", "research_trend", "industry", "policy"];

const LABELS = {
  model_release: "Models",
  architecture: "Architecture",
  optimization: "Optimization",
  deployment: "Deployment",
  robotics: "Robotics",
  research_trend: "Research",
  industry: "Industry",
  policy: "Policy",
  other: "Other",
};

export function categoryLabel(category) {
  return LABELS[category] ?? "Other";
}

export function filterItems(items, category) {
  return category === "all" ? items : items.filter((i) => i.category === category);
}

export function timeAgo(iso, now = new Date()) {
  const seconds = Math.floor((now - new Date(iso)) / 1000);
  if (!(seconds >= 60)) return "just now"; // also covers future timestamps and NaN
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

// Only http(s) links are ever rendered as links; anything else (javascript:, data:, garbage) is dropped.
export function safeUrl(value) {
  try {
    const u = new URL(value);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

export function sourceLine(sources) {
  const shown = sources.slice(0, 2).map((s) => (s.signal ? `${s.name} ${s.signal}` : s.name));
  if (sources.length > 2) shown.push(`+${sources.length - 2} more`);
  return shown.join(" · ");
}

// Thumbnails are same-origin files the collector writes as img/<12 hex>.jpg; nothing else is ever used as an image.
export function safeImage(value) {
  return typeof value === "string" && /^img\/[0-9a-f]{12}\.jpg$/.test(value) ? value : null;
}
