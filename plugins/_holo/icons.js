const paths = {
  Intervalli: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6m-3 0v3M19 5l1.5 1.5"/>',
  Allenamento: '<path d="M6.5 6.5v11m11-11v11M3 9v6m18-6v6M6.5 12h11"/>',
  'Sistema Solare': '<circle cx="12" cy="12" r="2"/><ellipse cx="12" cy="12" rx="10" ry="5" transform="rotate(-30 12 12)"/><circle cx="20" cy="7" r="1"/>',
  Sistema: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/>',
  Timer: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6m-3 0v3"/>',
  Orologio: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  Note: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8m-8 4h8"/>',
  Disegno: '<path d="m15 5 4 4M4 20l4-.8L19 8a2.8 2.8 0 0 0-4-4L4 15z"/>',
  Media: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  Meteo: '<path d="M20 15.5A4.5 4.5 0 0 0 18 7h-1.2A7 7 0 1 0 4 16h13a4.5 4.5 0 0 0 3-0.5Z"/><path d="M12 2v2m8 2-1.4 1.4M4 6 5.4 7.4"/>',
  Calcolatrice: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M8 6h8v4H8zm0 8h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01M16 18h.01"/>',
  'God Eye': '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
  Corpo: '<circle cx="12" cy="7" r="4"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>',
  Foto: '<path d="M4 7h3l2-3h6l2 3h3a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z"/><circle cx="12" cy="13" r="4"/>',
  Tema: '<path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z"/>',
  Ordina: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  Chiudi: '<path d="m18 6-12 12M6 6l12 12"/>',
  Play: '<path d="m8 5 12 7-12 7z"/>',
  Pause: '<path d="M8 5h3v14H8zm5 0h3v14h-3z"/>',
  Previous: '<path d="M6 5v14m13-14L8 12l11 7z"/>',
  Next: '<path d="M18 5v14M5 5l11 7-11 7z"/>',
  Default: '<circle cx="12" cy="12" r="9"/>',
};

export function holoIcon(name) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><g fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${paths[name] || paths.Default}</g></svg>`;
}
