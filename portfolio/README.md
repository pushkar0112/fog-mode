# Pushkar Bhuyar — Portfolio

A single-page static portfolio site built from Pushkar's resumes and GitHub projects.

**Live site:** <https://pushkar-bhuyar-portfolio-16n40c.freebuff.site>

## Files

- `public/index.html` — the complete site (HTML, CSS and JavaScript in one file, no build step).
- `site/worker.js` — small Worker that serves the static files through `env.ASSETS`.
- `site/wrangler.jsonc` — local Wrangler config for testing the Worker.
- `manifest.json` — deploy manifest for the Site.
- `.site-id` — Freebuff site ID.

## Preview locally

Open `public/index.html` in a browser, or run:

```bash
cd portfolio
python3 -m http.server 8080
```

Then open <http://localhost:8080>.

## Publish with GitHub Pages (optional)

1. Create a new repository named `pushkar0112.github.io`.
2. Copy `public/index.html` into that repository.
3. Commit and push to the `main` branch.
4. The site will be live at <https://pushkar0112.github.io>.
