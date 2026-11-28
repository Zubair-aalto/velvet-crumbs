# Hosting Velvet Crumbs on Cloudflare (Workers)

One Cloudflare Worker serves both the website and the owner page (pause orders, delivery and coupons). Owner data is stored in Cloudflare KV. The configuration is in `wrangler.jsonc`, and everything here works on the free plan.

## 1. Create the project
1. Sign up at https://dash.cloudflare.com/sign-up.
2. Go to **Workers & Pages** → **Create** → **Import a repository**.
3. Connect GitHub and choose **Zubair-aalto/velvet-crumbs**.
4. Settings:
   - **Project name:** `velvet-crumbs`
   - **Build command:** leave empty
   - **Deploy command:** `npx wrangler deploy` (the default)
5. Click **Deploy**.

On the first deploy, Wrangler creates the KV storage automatically.

## 2. Set the owner password
In the project, go to **Settings** → **Variables and Secrets** → **Add**:
- Type: **Secret**
- Name: `OWNER_PASSWORD`
- Value: your first owner password (at least 8 characters)

Click **Deploy** to save it. Secrets are kept across all future deploys.

## 3. Your links
- Website: `https://velvet-crumbs.<your-subdomain>.workers.dev/`
- Owner page: `https://velvet-crumbs.<your-subdomain>.workers.dev/owner`

The exact address is shown at the top of the project page under **Domains & Routes**. Sign in with `OWNER_PASSWORD`, then change the password under **Password**. After that, only the new password works.

## Optional: your own domain
Go to **Settings** → **Domains & Routes** → **Add** → **Custom domain**. The domain's DNS must be on Cloudflare.

## Updating
Every push to `main` on GitHub redeploys automatically. Settings, coupons and the password stay saved in KV.

## Troubleshooting
- **Build fails with a KV namespace error:** create the namespace yourself under **Storage & databases → Workers KV → Create** and name it `velvet-crumbs-data`. Copy its **ID**, add `"id": "<that ID>"` to the `VC` entry in `wrangler.jsonc`, push the change, and redeploy.
- **Owner page says "Wrong password":** `OWNER_PASSWORD` isn't set, or it was added without deploying. Add it and click **Deploy**.
- **Owner page says "Storage is not set up":** the `VC` KV binding is missing. Check `wrangler.jsonc`.
