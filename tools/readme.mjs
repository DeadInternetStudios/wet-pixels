// Optional studio tooling. The checked-in README and plates work without Node.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { makeCover } from './readme-cover.mjs';

const root = path.resolve(fileURLToPath(new URL('../', import.meta.url)));
const system = path.resolve(process.env.GITHUB_READMES || path.join(root, '../github-readmes-system'));
const load = file => import(pathToFileURL(path.join(system, file)));
const { buildReadme, checkBuild, safePath, writeBuild, WEIGHT_BUDGET } = await load('src/api.mjs');
const { claimsReport, claimsSummary } = await load('src/keep-true.mjs');
const { checkStudioContrast, studioPlate } = await load('src/studio/palette.mjs');
const { esc } = await load('src/engine/scene.mjs');
const { studioDefaults } = await load('scripts/studio-build.mjs');
const read = file => fs.readFileSync(safePath(root, file), 'utf8');
const flags = new Set(process.argv.slice(2));
if ([...flags].some(a => !['--check', '--social'].includes(a))) {
  throw Error('Usage: node tools/readme.mjs [--check] [--social]');
}

const specFile = safePath(root, 'readme.spec.json');
const spec = studioDefaults(JSON.parse(read('readme.spec.json')));
spec.blocks = spec.blocks.map(b => b.file ? { name: b.name, markdown: read(b.file).trim() } : b);
// Keep the full sentences for our artwork. The standard component accepts
// a label without the final stop and adds that stop to its generated alt text.
const cover = spec.blocks.find(b => b.component === 'skyline');
const drawCover = await makeCover(load, root, cover.props);
cover.props.tagline = cover.props.tagline.replace(/\.$/, '');

const claims = claimsReport(spec, { root, specFile, confine: absolute => {
  if (absolute === root) return;
  const resolved = safePath(root, path.relative(root, absolute));
  if (resolved === path.join(root, 'README.md')) throw Error('Keep the generated README out of its corpus');
} });
console.log(claimsSummary(claims, { ms: false }));
if (!claims.ok) {
  for (const c of claims.claims.filter(c => c.status === 'unexplained')) console.error(c.kind, c.key);
  throw Error('Check these claims against the source before building');
}
checkStudioContrast();
const result = await buildReadme(spec, { root });
// Both sizes and their reduced-motion variants share the same fallback img.
const coverTag = `<img src="${spec.dir}/${cover.name}.sm.svg"`;
const alt = `alt="${esc(cover.props.name)}.`;
if (!result.markdown.includes(`${coverTag} ${alt}`)) throw Error('Expected the responsive README cover');
result.markdown = result.markdown.replace(`${coverTag} ${alt}`,
  `${coverTag} width="100%" alt="${esc(cover.props.name)} by Dead Internet Studios.`);
for (const file of result.files) {
  if (!file.path.endsWith('.svg')) continue;
  if (file.path.startsWith(`${spec.dir}/${cover.name}.`)) {
    const wide = file.path.includes('.lg.');
    const motion = file.path.endsWith('.still.svg') ? 'still' : cover.look.motion;
    file.content = await drawCover(wide ? 840 : 400, motion);
  } else {
    file.content = studioPlate(file.content);
  }
}
const notice = path.posix.join(spec.dir, 'OFL.txt');
const license = fs.readFileSync(path.join(system, 'fonts/OFL.txt'), 'utf8');
if (!fs.existsSync(safePath(root, notice)) || read(notice) !== license) {
  result.files.push({ path: notice, content: license });
}

// Film frames and the full-resolution breakdown are larger than the studio's SVG plates.
// Report their actual weight separately from the page and its interface artwork.
const bytes = Buffer.byteLength(result.markdown) + result.files
  .filter(f => f.path.endsWith('.svg')).reduce((n, f) => n + Buffer.byteLength(f.content), 0);
if (bytes > WEIGHT_BUDGET) throw Error('README text and plates exceed the studio budget');
// Pages serves the same launch files with a playable video MIME type.
const filmBase = 'https://deadinternetstudios.github.io/wet-pixels/';
const media = new Set([...result.markdown.matchAll(/(?:src|srcset|href)="([^"]+)"/g)]
  .map(([, url]) => url.startsWith(filmBase) ? url.slice(filmBase.length) : url)
  .filter(file => file.startsWith('launch/')));
let inline = 0, movies = 0;
for (const file of media) {
  const size = fs.statSync(safePath(root, file)).size;
  if (file.endsWith('.mp4')) movies += size;
  else inline += size;
}
console.log({ pageAndPlates: bytes, stillsAndLoops: inline, fullVideos: movies });
for (const warning of result.warnings ?? []) console.warn(warning);
// The upload is separate from the gallery. Only this optional step needs Chromium.
if (flags.has('--social')) {
  const { renderPngs } = await load('studio/social-export.mjs');
  const [png] = await renderPngs([await drawCover(1280)]);
  const target = safePath(root, 'docs/img/brand/social-preview.png');
  if (!fs.existsSync(target) || !fs.readFileSync(target).equals(png)) {
    if (flags.has('--check')) throw Error('Rebuild with node tools/readme.mjs --social');
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, png);
  }
  console.log('GitHub social preview', png.length, 'bytes');
}
if (flags.has('--check')) {
  const stale = checkBuild(result, { root }).filter(f => f.state !== 'same');
  if (stale.length) throw Error('Rebuild ' + stale.map(f => f.path).join(', '));
} else {
  writeBuild(result, { root });
}
