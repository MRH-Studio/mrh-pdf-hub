const lines = {
  home: "m3 10 9-7 9 7 M5 9v11h5v-6h4v6h5V9",
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  convert: "M3 7h17m-4-4 4 4-4 4 M21 17H4m4-4-4 4 4 4",
  layers: "m2 7 10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5",
  split:
    "M4 6h3c6 0 4 12 10 12h3m-3-3 3 3-3 3 M4 18h3c6 0 4-12 10-12h3m-3-3 3 3-3 3",
  compress:
    "M3 3l6 6m0-5v5H4 M21 3l-6 6m5 0h-5V4 M3 21l6-6m-5 0h5v5 M21 21l-6-6m0 5v-5h5",
  pencil: "m4 16-1 5 5-1L21 7l-4-4z M14 6l4 4",
  rotate: "M20 4v6h-6 M20 10a8 8 0 1 0-1 8",
  drop: "M12 2C9 7 4 12 4 16a8 8 0 0 0 16 0c0-4-5-9-8-14z",
  image: "M3 4h18v16H3z m0 13 6-6 4 4 3-3 5 5 M16 8h.1",
  lock: "M4 10h16v11H4z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
  unlock: "M4 10h16v11H4z M8 10V7a4 4 0 0 1 8-1 M12 14v3",
  shield: "m12 2 9 4v6c0 5-4 8-9 11-5-3-9-6-9-11V6z m-4 10 3 3 5-6",
  spark:
    "m12 2 2.4 6.6L21 11l-6.6 2.3L12 20l-2.4-6.7L3 11l6.6-2.4z M20 2v4m-2-2h4",
  search: "M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0z",
  sun: "M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2 M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0z",
  moon: "M20 16a9 9 0 0 1-12-12A9 9 0 1 0 20 16z",
  down: "m6 9 6 6 6-6",
  next: "m9 5 7 7-7 7",
  arrow: "M3 12h17m-6-6 6 6-6 6",
  upload: "M12 16V3m-5 5 5-5 5 5 M3 15v5h18v-5",
  cloud:
    "M7 17H6a5 5 0 0 1-1-10 7 7 0 0 1 13-1 5.5 5.5 0 0 1 0 11h-1 M12 21V11m-4 4 4-4 4 4",
  rocket:
    "M9 15c-1-4 3-10 12-12 0 8-5 13-10 13z M8 9 4 9 2 14l6-1 M15 16v4l-5 2 1-6 M6 17l-3 4 4-2 M16 8h.01",
  crown: "m2 6 5 5 5-8 5 8 5-5-3 12H5z M6 21h12",
  check: "m4 12 5 5L20 6",
  bolt: "m14 2-9 12h6l-1 8 9-13h-6z",
  devices: "M2 4h17v10 M2 4v13h11 M8 18v2m-4 0h9 M16 10h6v11h-6z",
  infinity: "M12 12c-4-8-11-7-11 0s7 8 11 0 11-7 11 0-7 8-11 0z",
  list: "M7 5h14M7 12h14M7 19h14M3 5h.1M3 12h.1M3 19h.1",
  chat: "M21 14a4 4 0 0 1-4 4H9l-6 4V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z M7 10h.1m4 0h.1m4 0h.1",
  number:
    "M3 3h18v18H3z M7 8v8 M10 9c3-3 5 1 2 3l-2 3h4 M16 9c4-2 4 3 1 3 4 0 4 4-1 3",
  crop: "M6 2v16h16 M2 6h16v16",
  scan: "M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5 M5 12h14",
  form: "M4 2h12l4 4v16H4z M8 10h8m-8 4h8m-8 4h5",
  code: "m7 7-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16",
  sign: "M2 18c5-3 9-7 10-12s-7-4-6 9c1 8 6-8 8-3s3 4 7 0",
  erase: "m3 14 11-11 8 8-11 11H9z M6 11l8 8",
  database:
    "M3 6c0-5 18-5 18 0s-18 5-18 0z M3 6v12c0 5 18 5 18 0V6 M3 12c0 5 18 5 18 0",
  lines: "M3 5h18 M3 10h13 M3 15h17 M3 20h9",
  translate:
    "M2 6h12M8 3v3m4 0c-1 6-5 9-10 11m2-9c2 4 5 7 8 8m3 4 4-11 4 11m-7-3h6",
  workflow: "M2 8h6v7H2z M16 3h6v6h-6z M16 16h6v6h-6z M8 11h4V6h4m-4 5v8h4",
  repair: "m3 21 10-10a6 6 0 0 1 7-8l-4 4 2 2 4-4a6 6 0 0 1-8 8L5 22z",
  copy: "M8 7h13v15H8z M4 17H2V2h13v2",
  minus: "M3 12h18",
  archive: "M2 3h20v5H2z M4 8v13h16V8 M9 12h6",
  file: "M5 2h9l5 5v15H5z M14 2v6h5",
  menu: "M3 5h18M3 12h18M3 19h18",
  user: "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0z M3 21c0-9 18-9 18 0",
};
export function icon(key, size = 20) {
  if (["W", "X", "P"].includes(key))
    return (
      '<span class="office office-' +
      key +
      '" aria-hidden="true">' +
      key +
      "</span>"
    );
  return (
    '<svg class="icon" aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.05" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    (lines[key] || lines.file) +
    '"/></svg>'
  );
}
