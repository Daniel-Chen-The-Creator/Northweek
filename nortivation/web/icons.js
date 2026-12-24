const paths = {
  search: "M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0M15.2 15.2 21 21",
  calendar:
    "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M7 3v4m10-4v4M3 10h18M8 14h1m5 0h1m-7 3h1",
  tasks: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2M7 12l3 3 7-7",
  plan: "M10 3q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9m9-1v6m-3-3h6m-3 12v4m-2-2h4",
  sync: "M4 10a8 8 0 0 1 14-3l2 2m0-5v5h-5m5 5A8 8 0 0 1 6 17l-2-2m0 5v-5h5",
  bell: "M18 9a6 6 0 0 0-12 0c0 5-3 6-3 8h18c0-2-3-3-3-8m-8 11q2 3 4 0",
  settings:
    "M10 2h4l.6 2.6 2 .9 2.3-1.1 2 3.4-1.9 2 .2 2.3 2.5 1.4-1.3 3.8-2.8-.2-1.7 1.5-.1 2.6H8.4l-.2-2.6-1.8-1.5-2.8.2-1.3-3.8 2.5-1.4L5 9.8l-1.9-2 2-3.4 2.3 1.1 2-.9zM15.5 12a3.5 3.5 0 1 0-7 0 3.5 3.5 0 1 0 7 0",
  left: "M14.5 6l-6 6 6 6",
  right: "M9.5 6l6 6-6 6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  external: "M14 4h6v6m0-6L10 14m0-9H5q-1 0-1 1v13q0 1 1 1h13q1 0 1-1v-5",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M6 18 18 6",
  check: "M4 12l5 5L20 6",
  grid: "M3 4h18v16H3zM9 4v16M15 4v16",
  list: "M8 5h13M8 12h13M8 19h13M3 5h.6M3 12h.6M3 19h.6",
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
  download: "M12 3v13m-5-5 5 5 5-5M4 16v4h16v-4",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  edit: "M4 20l4-1L20 7l-3-3L5 16zM14 7l3 3",
  play: "M7 4v16l13-8z",
  pause: "M8 5v14M16 5v14",
  reset: "M4 10a8 8 0 1 1 1 7M4 4v6h6",
  timer: "M20 14a8 8 0 1 1-16 0 8 8 0 1 1 16 0M10 2h4m-2 4V2m6 6 2-2m-8 8 3-4",
  trash: "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
};
export function icon(name) {
  return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
}
