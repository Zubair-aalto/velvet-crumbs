// Cloudflare Workers entry point: /api/* goes to the owner API, everything else to the static site.
import { onRequest } from './functions/api/[[path]].js';

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith('/api/')) return onRequest({ request, env });
    return env.ASSETS.fetch(request);
  },
};
