# Hosting on Cloudflare

One Worker (`sa-tracker`) serves the static Next.js build from `frontend/out` and forwards
`/api/*` to the FastAPI backend (`backend/Dockerfile`), which runs in a Cloudflare Container.

Live at: https://sa-tracker.chandimasamarakoon-samankumari.workers.dev

## Deploy

Needs Docker Desktop running and the Workers Paid plan (for Containers).

```powershell
cd cloudflare
npm install
npx wrangler login        # first time only
npm run deploy            # builds the frontend, builds and pushes the backend image, deploys
```

## Secrets

Set once; they are stored encrypted by Cloudflare and never committed.

```powershell
npx wrangler secret put ANTHROPIC_API_KEY
npx wrangler secret put DATABASE_URL      # Postgres connection string, e.g. from neon.tech
```

Without `DATABASE_URL` the backend uses SQLite inside the container, which is erased when the
container sleeps (after 30 idle minutes) or is redeployed.

## Access

The app has no login of its own. Protect it with Cloudflare Access: dashboard → `sa-tracker` →
Settings → Domains & Routes → `workers.dev` → enable Cloudflare Access, and allow only your email.

## Known warning

`wrangler deploy` warns about "legacy container scheduling". It does not block deploys. Moving to
the `durable_object` policy needs a replacement container application and a rewrite of the
`Backend` class (see Cloudflare's migration guide), so it is left for later.
