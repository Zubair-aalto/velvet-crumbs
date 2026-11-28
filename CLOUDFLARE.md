# Hosting Velvet Crumbs on Cloudflare Pages

Cloudflare Pages hosts the website. The owner page (pause orders, delivery and coupons) runs as Cloudflare Pages Functions, from the `functions/` folder, and stores its data in Cloudflare KV. Everything here works on Cloudflare's free plan.

## 1. Create a Cloudflare account
Sign up at https://dash.cloudflare.com/sign-up and confirm your email.

## 2. Create the storage (KV)
1. In the left menu, open **Storage & databases → Workers KV** (on some accounts it's under **Workers & Pages → KV**).
2. Click **Create instance** (or **Create a namespace**).
3. Name it `velvet-crumbs-data` and click **Create**.

## 3. Connect the GitHub repository
1. In the left menu, open **Workers & Pages** and click **Create**.
2. Choose the **Pages** tab, then **Import an existing Git repository** (or **Connect to Git**).
3. Click **Connect GitHub**, sign in to GitHub, and give Cloudflare access to the repository **Zubair-aalto/velvet-crumbs**.
4. Select the repository and click **Begin setup**.
5. Fill in the build settings:
   - **Project name:** `velvet-crumbs` (this becomes `velvet-crumbs.pages.dev`; pick another name if it's taken)
   - **Production branch:** `main`
   - **Framework preset:** `None`
   - **Build command:** leave empty
   - **Build output directory:** `/` (or leave empty)
6. Click **Save and Deploy** and wait about a minute.

## 4. Connect the storage and set the owner password
Open your new project, then go to **Settings**.

1. **Bindings** → **Add** → **KV namespace**
   - Variable name: `VC` (capital letters, exactly this)
   - KV namespace: `velvet-crumbs-data`
   - Save
2. **Variables and Secrets** → **Add**
   - Type: **Secret**
   - Variable name: `OWNER_PASSWORD`
   - Value: the first owner password you want to use (at least 8 characters)
   - Save
3. Go to **Deployments**. On the latest deployment, open the **⋯** menu and choose **Retry deployment**, so the new settings take effect.

## 5. Check it
- Website: `https://velvet-crumbs.pages.dev/`
- Owner page: `https://velvet-crumbs.pages.dev/owner`

Sign in on the owner page with `OWNER_PASSWORD`, then set a new password under **Password**. After that, only the new password works.

## 6. Optional: use your own domain
Under **Custom domains**, click **Set up a custom domain** and enter the domain, for example `velvetcrumbs.eu`. If the domain's DNS is already on Cloudflare, it connects automatically. If not, Cloudflare shows the DNS record to add at your domain registrar.

## Updating the site
Every push to the `main` branch on GitHub deploys automatically within about a minute. Saved settings, coupons and the owner password are kept in KV, so they survive every update.

## If something doesn't work
- **Owner page says "Storage is not set up"**: the KV binding is missing or isn't named `VC`. Fix it, then retry the deployment.
- **"Wrong password" with the right password**: `OWNER_PASSWORD` was added after the last deployment. Retry the deployment.
- **Owner page says "offline"**: the `functions` folder wasn't deployed. Check that the build output directory is `/`.
