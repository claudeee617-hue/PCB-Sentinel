# Showcase site

Static page published from the `gh-pages` branch. It replays one recorded run of `samples/DemoBoard`.

- `data.js`: `python scripts/build_showcase_data.py <report.json> <DemoBoard.kicad_pcb>`
- `scene.js`: bundled from `src/scene.js` with `npm i three@0.180.0 esbuild` then
  `npx esbuild site/src/scene.js --bundle --minify --format=iife --outfile=site/scene.js`

Fonts: Archivo and Inter (SIL Open Font License). three.js: MIT License.
