const paths = {
  grid: "M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z",
  ask: "M21 11a9 9 0 0 1-13 8l-5 2 1-6a9 9 0 1 1 17-4M8 11h.1m3.9 0h.1m3.9 0h.1",
  compare: "M3 7h17l-4-4m5 14H4l4 4M5 7v5m14 0v5",
  file: "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4",
  layers: "m2 7 10-5 10 5-10 5zm0 5 10 5 10-5M2 17l10 5 10-5",
  plus: "M5 12h14M12 5v14",
  close: "M5 5l14 14M5 19 19 5",
  menu: "M3 5h18M3 12h18M3 19h18",
  search: "M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0",
  right: "M9 5l7 7-7 7",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
  lock: "M5 10h14v11H5zm3 0V7a4 4 0 0 1 8 0v3m-4 4v3",
  moon: "M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3l-1 1v1m0 3h.1",
  settings:
    "M4 6h6m4 0h6M4 18h10m4 0h2M4 12h1m4 0h11M10 4h4v4h-4zM5 10h4v4H5zm9 6h4v4h-4z",
  trash: "M4 6h16M6 6l1 15h10l1-15m-9 0V3h6v3m-5 4v7m4-7v7",
  link: "M14 4h6v6M20 4 9 15m1-10H4v15h15v-6",
  star: "m10 3 2 7 7 2-7 2-2 7-2-7-7-2 7-2zm9-1v6m-3-3h6",
  flag: "M5 21V4q3-2 7 0t7 0v10q-4 2-7 0t-7 0",
  check: "M4 12l5 5 11-11",
  chart: "M4 19V9m7 10V4m7 15v-7",
  book: "M12 6q-5-3-10-1v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
};
export const icon = (key) =>
  '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="' +
  paths[key] +
  '"/></svg>';
export const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
export const $ = (selector) => document.querySelector(selector);
export const views = {
  overview: ["grid", "Overview"],
  ask: ["ask", "Ask reports"],
  compare: ["compare", "Compare"],
  insights: ["chart", "Insights"],
  sources: ["layers", "Sources"],
};
export const nav = Object.entries(views)
  .map(
    ([key, [i, label]]) =>
      '<button data-page="' + key + '">' + icon(i) + label + "</button>",
  )
  .join("");
export const num = (value) =>
  Number(value).toLocaleString("en-US", { maximumSignificantDigits: 8 });
export const figure = (value, unit) => {
  const amount = num(value);
  if (unit === "%") return amount + "%";
  const match = /^(?:(thousand|million|billion) )?(USD|EUR|GBP|INR)$/i.exec(
    unit,
  );
  if (!match) return amount + " " + esc(unit);
  return (
    { USD: "$", EUR: "€", GBP: "£", INR: "₹" }[match[2].toUpperCase()] +
    amount +
    ({ thousand: "K", million: "M", billion: "B" }[match[1]?.toLowerCase()] ||
      "")
  );
};
export const fmtName = (d) =>
  d.kind === "sample"
    ? "Northstar Retail · " + (d.file_name.includes("q2") ? "Q2" : "Q1")
    : d.file_name;
export const options = (items, value) =>
  items
    .map(
      ([k, v]) =>
        '<option value="' +
        esc(k) +
        '" ' +
        (k === value ? "selected" : "") +
        ">" +
        esc(v) +
        "</option>",
    )
    .join("");
export function pageRef(s) {
  return (
    (s.page_start ? "p. " + s.page_start + " · " : "") +
    s.id.split(":").pop() +
    (s.extraction === "ocr" ? " · OCR" : "")
  );
}

// A stack of document pages moves with the reader's pointer. The traces are decorative.
export function art() {
  const mesh = Array.from(
    { length: 22 },
    (_, i) =>
      '<path d="M0 ' +
      (180 + i * 4) +
      " Q120 " +
      (80 + i * 7) +
      " 255 " +
      (165 + i * 2) +
      " T520 " +
      (30 + i * 5) +
      '" />',
  ).join("");
  return (
    '<svg id="art" aria-hidden="true" viewBox="0 0 510 260" fill="none">' +
    '<defs><linearGradient id="fade"><stop stop-color="#71edda" stop-opacity="0"/><stop offset=".55" stop-color="#71edda"/></linearGradient><linearGradient id="paper" x2=".7" y2="1"><stop stop-color="#f5fffd"/><stop offset="1" stop-color="#bfe8f5"/></linearGradient><linearGradient id="lower" x2="1" y2="1"><stop stop-color="#71f7d5"/><stop offset="1" stop-color="#2271c1"/></linearGradient><pattern id="dots" width="18" height="18" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="#7cfbda" opacity=".35"/></pattern></defs>' +
    '<path fill="url(#dots)" d="M120 0H510V260H120z"/><g stroke="url(#fade)" opacity=".24" stroke-width=".65">' +
    mesh +
    "</g>" +
    '<g id="paperstack"><g transform="translate(164 96) skewY(-15) skewX(30) scale(1 .74)">' +
    '<rect y="55" width="185" height="188" rx="13" stroke="#8ce2ff" fill="#149dba" fill-opacity=".42"/>' +
    '<rect y="29" width="185" height="188" rx="13" fill="url(#lower)" stroke="#b9fff7"/>' +
    '<rect width="185" height="188" rx="13" fill="url(#paper)" stroke="white"/>' +
    '<path d="M23 29h68M23 42h43" stroke="#376796" stroke-width="6" stroke-linecap="round"/>' +
    '<circle cx="146" cy="37" r="16" stroke="#9cbedc" stroke-width="9"/><path d="M146 21a16 16 0 0 1 13 25" stroke="#12baa2" stroke-width="9"/>' +
    '<path d="M26 126V99m25 27V86m25 40V96m25 30V78m25 48V91m25 35V75" stroke="#90c5e2" stroke-width="13"/>' +
    '<path class="trace" d="M18 105l34-30 28 9 23-24 22 10 43-32" stroke="#068c83" stroke-width="4" stroke-linejoin="round"/>' +
    '<circle cx="168" cy="38" r="6" fill="#0a857e" stroke="white" stroke-width="2"/>' +
    '<path d="M23 148h139M23 161h87" stroke="#87accc" stroke-width="5" stroke-linecap="round"/></g>' +
    '<g fill="#87f6e0"><path d="M155 34l3 10 10 3-10 3-3 10-3-10-10-3 10-3zM435 115l3 11 11 3-11 3-3 11-3-11-11-3 11-3z"/><circle cx="196" cy="210" r="4"/><circle cx="398" cy="35" r="3"/></g></g></svg>'
  );
}
