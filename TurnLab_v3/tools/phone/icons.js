const glyph={
 home:'M3 10 12 3l9 7v9q0 2-2 2h-4v-7H9v7H5q-2 0-2-2Z',
 book:'M12 6C9 3 5 3 2 4v15c3-1 7-1 10 2 3-3 7-3 10-2V4c-3-1-7-1-10 2v15',
 labs:'M9 3h6m-5 0v7l-6 9q-1 2 1 2h14q2 0 1-2l-6-9V3M8 14h8M10 17h.1',
 play:'M7 3.5h10q4 0 4 4v9q0 4-4 4H7q-4 0-4-4v-9q0-4 4-4ZM10 8l6 4-6 4Z',
 mic:'M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 1 0 14 0v-1m-7 8v4m-4 0h8',
 pencil:'M15 5l4 4M4 16 17 3a2.8 2.8 0 1 1 4 4L8 20l-5 1ZM14 21h7',
 grid:'M3 4h7v7H3ZM14 4h7v7h-7ZM3 15h7v6H3ZM14 15h7v6h-7Z',
 user:'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21a8 7 0 0 1 16 0Z',
 search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
 back:'M15 5 8 12l7 7',next:'M9 5l7 7-7 7',arrow:'M4 12h16m-6-6 6 6-6 6',
 refresh:'M21 10a9 9 0 0 0-16-4L3 9m0-5v5h5M3 14a9 9 0 0 0 16 4l2-3m0 5v-5h-5',
 tick:'M4 12l5 5L20 6',cross:'M5 5l14 14M19 5 5 19',
 save:'M5 5q0-2 2-2h10q2 0 2 2v16l-7-4-7 4Z',
 list:'M4 5h1m4 0h11M4 12h1m4 0h11M4 19h1m4 0h11',
 link:'M14 5l1-1a4 4 0 1 1 6 6l-5 5a4 4 0 0 1-6-1M10 19l-1 1a4 4 0 1 1-6-6l5-5a4 4 0 0 1 6 1',
 more:'M5 9l7 7 7-7',bolt:'M14 2 4 14h7l-1 8 10-12h-7Z',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 6v6l4 2',
 card:'M2 12h20v8H2ZM4 8h16M6 4h12',code:'M7 6l-5 6 5 6m10-12 5 6-5 6M14 3l-4 18',
 sliders:'M3 7h9m6 0h3M3 17h3m6 0h9M18 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM12 17a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
 undo:'M3 10a9 9 0 1 1 1 7M3 4v6h6M12 7v5l3 2'
}
const icon=k=>'<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+glyph[k]+'"/></svg>'
const brand='<a class="brand" href="#home"><svg class="logo" width="30" height="30" viewBox="0 0 34 34" aria-hidden="true"><path fill="#154cc6" d="m2 21 15 8 15-8v4l-15 8-15-8z"/><path fill="#3987fa" d="m2 14 15 8 15-8v4l-15 8-15-8z"/><path fill="currentColor" d="M2 10 17 2l15 8-15 8Z"/><path stroke="#fff" d="m10 8 7-3 7 3m-7-3v8" fill="none" stroke-width="2.1"/></svg>TurnLab<span>自学教材</span></a>'
