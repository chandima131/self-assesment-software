import { Container, getContainer } from "@cloudflare/containers";

interface Env {
  ASSETS: Fetcher;
  BACKEND: DurableObjectNamespace<Backend>;
  // Secrets, set with `npx wrangler secret put <NAME>`
  ANTHROPIC_API_KEY?: string;
  DATABASE_URL?: string;
  // Plain variables from wrangler.jsonc
  SA_AI_MODEL?: string;
}

/** The FastAPI backend (../backend/Dockerfile), running in a Cloudflare Container. */
export class Backend extends Container<Env> {
  defaultPort = 8000;
  sleepAfter = "30m";

  constructor(ctx: DurableObjectState<{}>, env: Env) {
    super(ctx, env);
    // Pass only the settings that are set, so the backend's own defaults apply otherwise
    const vars: Record<string, string> = {};
    for (const name of ["ANTHROPIC_API_KEY", "DATABASE_URL", "SA_AI_MODEL"] as const) {
      const value = env[name];
      if (value) vars[name] = value;
    }
    this.envVars = vars;
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    // /api/accounts -> /accounts on the backend; everything else is the static frontend
    if (url.pathname === "/api" || url.pathname.startsWith("/api/")) {
      url.pathname = url.pathname.slice("/api".length) || "/";
      return getContainer(env.BACKEND).fetch(new Request(url, request));
    }
    return env.ASSETS.fetch(request);
  },
} satisfies ExportedHandler<Env>;
