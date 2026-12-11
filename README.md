# Production Agentic AI Architecture — English Blog (GitHub Pages + Dev.to)

A 27-part English engineering series published simultaneously to:
1. **GitHub Pages (Canonical Hub + Diagram CDN)**: `https://snafkin547.github.io/agentic-architecture-blog/`
2. **Dev.to (Global Distribution + Series Linking)**: Automatically cross-posted with `canonical_url` pointing back to GitHub Pages and `series: "Production Agentic AI Architecture"`.

## Publishing Cadence
- **Parts 1–3**: Published immediately (`2026-12-11`).
- **Parts 4–27**: Auto-published every **Monday & Friday at 08:00 UTC** (17:00 JST) via `.github/workflows/deploy-and-publish.yml` (`2026-12-14` → `2027-03-05`).

## One-Time Dev.to Setup (Takes 30 Seconds)
1. Go to [Dev.to Settings → Extensions → DEV Community API Keys](https://dev.to/settings/extensions) and generate an API key.
2. Add it as a GitHub Actions secret named `DEVTO_API_KEY`:
   ```bash
   gh secret set DEVTO_API_KEY --repo Snafkin547/agentic-architecture-blog
   ```
3. Trigger the workflow once (or wait for the next push/cron) to immediately cross-post Parts 1–3 to Dev.to:
   ```bash
   gh workflow run deploy-and-publish.yml --repo Snafkin547/agentic-architecture-blog
   ```

## Local Commands
```bash
# Check schedule and status
python3 scripts/publish_schedule.py status

# Validate frontmatter, Dev.to 4-tag rules, images, and safety scrub
python3 scripts/validate_blog.py

# Build static site locally into _site/
python3 scripts/build_site.py --base-url "http://localhost:8000"
python3 -m http.server 8000 --directory _site
```
