// The studio waterfront uses a 640 × 320 artboard. Keep the name, byline and
// headline inside its central band so they survive a shallow link preview.
const studio = 'DEAD INTERNET STUDIOS';
const tile = 96, columns = 15, rows = 14, fps = 30;
const seconds = columns * rows / fps;

function image(src, width, height) {
  return `<image href="${src}" width="${width}" height="${height}" style="image-rendering:pixelated"/>`;
}

function lips(sc, assets) {
  if (!sc.mo.ambient) return image(assets.image, tile, tile);
  // Update both coordinates in one step. Separate clocks can briefly show
  // a cel from the preceding row when they round a half-second differently.
  const length = columns * rows;
  const keys = Array.from({ length }, (_, i) => {
    const x = (i % columns) * tile;
    const y = Math.floor(i / columns) * tile;
    return `${(100 * i / length).toFixed(6)}%{transform:translate(${-x}px,${-y}px)}`;
  });
  sc.defs.push(`<clipPath id="cel"><rect width="${tile}" height="${tile}"/></clipPath>`);
  sc.ambient(`@keyframes bite{${keys.join('')}}.sheet{animation:bite ${seconds}s step-end infinite}`);
  const sheet = image(assets.sheetImage, columns * tile, rows * tile);
  return `<g clip-path="url(#cel)"><g class="sheet">${sheet}</g></g>`;
}

function reflection(sc, x) {
  const glow = sc.rg(x, 297, 85, 19, [[0, '#d71766', .34], [1, '#cd143c', 0]]);
  // The two catches of light follow the gloss during the hold and release.
  sc.ambient(`@keyframes glint{0%,29%,52%,73%,100%{opacity:.54}40%{opacity:.82}61%{opacity:.68}}` +
    `.glint{animation:glint ${seconds}s ease-in-out infinite}`);
  return `<rect y="296" width="640" height="24" fill="${glow}"/>` +
    `<g transform="translate(${x} 296)" shape-rendering="crispEdges" opacity=".54" class="glint">` +
    '<path fill="#8f1b58" d="M-39 1h57v1h-57zM21 2h13v1h-13zM-28 4h16v2h-16zM12 5h37v1H12zM-24 9h52v2h-52zM-3 13h8v2h-8zM-51 8h7v1h-7zM4 19h19v1H4z"/>' +
    '<path fill="#fd305a" d="M-9 2h25v1H-9zM3 5h19v1H3zM-24 6h19v1h-19zM-37 12h16v1h-16zM8 11h18v1H8zM-1 16h10v1H-1z"/>' +
    '<path fill="#ffa1c5" d="M-8 2h9v1h-9zM-16 6h5v1h-5zM10 11h8v1h-8z"/></g>';
}

export async function makeCover(load, root, { image: mark, name, tagline }) {
  const { resolveAssets } = await load('src/assets.mjs');
  const { Fonts } = await load('src/engine/fonts.mjs');
  const { Scene, esc } = await load('src/engine/scene.mjs');
  const { resolveLook } = await load('src/tokens/index.mjs');
  const { studioMark } = await load('src/studio/marks.mjs');
  const { waterfront, lines } = await load('src/studio/waterfront.mjs');
  const { props: assets } = resolveAssets({
    image: mark, sheetImage: 'readme/mark-sheet.png', wordmarkImage: 'readme/wordmark.png',
  }, { root });
  const symbol = studioMark('studio');
  const fonts = new Fonts();

  return async function cover(width, motion = 'still') {
    const phone = width === 400;
    const look = resolveLook({ motion });
    // Match the streaks and twinkles to the same loop as the hand-drawn frames.
    look.motion = { ...look.motion, hold: 0, loop: seconds };
    const sc = await Scene.create({ fonts, look, text: studio + tagline });
    const [x, y, scale] = phone ? [119, 120, 2.1] : [133, 144, 2];
    const [left, top, typeScale] = phone ? [215, 92, 1.74] : [224, 117, 1.625];
    // Leave room under the S for the lower of the two shooting stars.
    let art = waterfront(sc, 320, phone).replace('translate(571 165)', 'translate(568 193)');
    sc.ambient(`.spark0,.spark1{animation-duration:${seconds / 2}s}.spark2,.spark3{animation-duration:${seconds}s}`);
    // On phones, clear the left corner of the mouth at the deepest point of the bite.
    if (phone) sc.defs.push('<style>.spark2{transform:translate(9px,-26px)}</style>');
    const shade = sc.rg(320, y, 353, 92, [[0, '#000528', .43], [.69, '#080430', .28], [1, '#0c1244', 0]]);
    const halo = sc.rg(x, y, 122, 84, [[0, '#aa074b', .3], [.65, '#960562', .16], [1, '#91046b', 0]]);
    art += `<rect width="640" height="269" fill="${shade}"/><rect width="640" height="269" fill="${halo}"/>`;
    art += reflection(sc, x);

    const [size, spacing, gap, baseline] = phone ? [21, 1, 32, 56] : [15, 1.55, 24, 72];
    const bx = (640 - sc.role('codeLg').stack.measure(studio, size, spacing) - gap) / 2;
    art += `<g transform="translate(${bx} ${baseline - (phone ? 18 : 13)}) scale(${phone ? 2.75 : 2})">${symbol.svg}</g>`;
    art += lines(sc, studio, bx + gap, baseline, 450, size, { mono: true, spacing, color: '#b6d7ff' });
    art += `<g transform="translate(${x} ${y}) scale(${scale}) translate(-48 -48)">${lips(sc, assets)}</g>`;
    art += `<g transform="translate(${left} ${top}) scale(${typeScale})">${image(assets.wordmarkImage, 223, 35)}</g>`;

    const copy = phone ? tagline.split(/(?<=\.)\s+/) : [tagline];
    if (phone && copy.length !== 2) throw Error('The phone cover needs two short sentences');
    for (const [i, line] of copy.entries()) {
      art += lines(sc, line, 320, phone ? 190 + 32 * i : 228, 530, phone ? 29 : 24,
        { centered: true, spacing: -.4 });
    }
    if (sc.warnings.length) throw Error(sc.warnings.map(w => w.message).join(' '));
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${width / 2}" viewBox="0 0 640 320" role="img" aria-labelledby="t d">` +
      `<!--github-readmes--><title id="t">${esc(name)} by Dead Internet Studios</title>` +
      `<desc id="d">Red pixel lips beside the name over a blue waterfront at night. ${esc(tagline)}</desc>` +
      `<defs>${sc.defs.join('')}<style>text{text-rendering:geometricPrecision}${await sc.styleText()}</style></defs>${art}</svg>`;
  };
}
