# Swappy — Manual Setup Checklist

Things **you** need to do (console accounts, secrets, browser OAuth consent) that cannot be finished by the local agent alone. The API + web app are already runnable with MongoDB Atlas and mock file uploads.

Use this after `npm run start` from the repo root (frontend `http://localhost:3000`, API `http://127.0.0.1:8000`).

---

## 1. MongoDB Atlas

Already used via `DATABASE_URL` in `.env`.

- [ ] Confirm the cluster is running and your IP is allowed under **Network Access** (or `0.0.0.0/0` for local-only testing)
- [ ] Confirm the DB user password in `.env` is current (special characters must be URL-encoded)
- [ ] Optional: open Atlas → Browse Collections → verify `users`, `projects`, `content_scores`, etc. appear after you sign up

---

## 2. Google OAuth (Continue with Google)

Google is the only social provider currently configured with real credentials in `.env`.

Redirect URIs are **environment-specific**. The API builds them as:

`{BACKEND_URL}/api/v1/auth/social/google/callback`

Confirm the live value with:

```bash
curl http://127.0.0.1:8000/api/v1/auth/social/providers
```

Look at `providers.google.redirect_uri`, `frontend_url`, and `backend_url`.

### Google Cloud Console

1. Open [Google Cloud Console](https://console.cloud.google.com/) → APIs & Services → **Credentials**
2. Open (or create) an **OAuth 2.0 Client ID** of type **Web application**
3. Under **Authorized JavaScript origins**, add every frontend origin you use:

| Environment | Origin examples |
|-------------|-----------------|
| Local | `http://localhost:3000`, `http://127.0.0.1:3000` |
| Staging | `https://swappy-staging.vercel.app` (your Vercel URL) |
| Production | `https://app.yourdomain.com` |

4. Under **Authorized redirect URIs**, add **exactly** one callback per API host:

| Environment | Redirect URI |
|-------------|--------------|
| Local | `http://127.0.0.1:8000/api/v1/auth/social/google/callback` |
| Staging | `https://<railway-staging-host>/api/v1/auth/social/google/callback` |
| Production | `https://<railway-or-api-host>/api/v1/auth/social/google/callback` |

5. Copy Client ID + Client Secret into the matching env store (local `.env`, Railway staging, Railway production). Prefer separate OAuth clients per environment when possible.
6. Restart / redeploy the API after changing credentials or `BACKEND_URL` / `FRONTEND_URL`
7. Configure the **OAuth consent screen** (External/Testing):
   - Add yourself as a **Test user** while the app is in Testing mode
   - Publishing to Production is required before arbitrary Google accounts can sign in

Also set matching URLs on the API:

```env
FRONTEND_URL=https://your-frontend-host
BACKEND_URL=https://your-api-host
```

And on Vercel (web):

```env
NEXT_PUBLIC_API_URL=https://your-api-host
```

### Manual browser test

1. Open `http://localhost:3000/auth/register` → **Social / Phone** → **Continue with Google**
2. Allow popups for `localhost`
3. Complete Google consent → you should land on Dashboard
4. Logout → Login → Social → Google again (same account should reunite)

If redirect fails with `redirect_uri_mismatch`, the URI in Google Console does not match `BACKEND_URL` (local must be `http://127.0.0.1:8000/...`, not `localhost`, matching current `.env`).

---

## 3. TikTok Login Kit

Buttons show **SETUP NEEDED** until real credentials are set. TikTok web login only accepts an HTTPS redirect URI, so `http://127.0.0.1:8000` cannot be registered.

1. Open [TikTok for Developers](https://developers.tiktok.com/) and open the app
2. Add the **Login Kit** product
3. Turn on the **user.info.basic** scope
4. Register this redirect URI, using the public HTTPS API address:
   - `https://<your-api-host>/api/v1/auth/social/tiktok/callback`
5. While the app is in sandbox, add the TikTok account you will sign in with as a test user
6. Copy the client key and client secret into the API environment. Do not put them in the web app or in git:
   ```env
   TIKTOK_CLIENT_KEY=...
   TIKTOK_CLIENT_SECRET=...
   ```
7. Set `BACKEND_URL` to that same HTTPS API address, restart the API, and confirm `/api/v1/auth/social/providers` shows `"tiktok": { "configured": true }`

---

## 4. Phone OTP (production SMS)

Phone sign-in creates a 6-digit one-time code, stores a hash in MongoDB, and shows the code on screen because SMS is not connected yet. The code expires after 5 minutes.

To send real SMS later you must:

- [ ] Choose a provider (Twilio, MSG91, SNS, etc.)
- [ ] Add provider credentials to `.env`
- [ ] Wire that provider into `apps/api/routers/auth.py` (`phone_send_otp`) and stop returning the code in the API response

---

## 5. Docker / MinIO / Redis (optional)

Local app works without Docker (Atlas + mock uploads). For real local object storage / Redis:

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/)
2. From repo root: `docker compose up -d` (Redis + MinIO + bucket bootstrap)
3. Keep `S3_*` in `.env` pointing at `http://localhost:9000` / `swappy-uploads`
4. Optionally run: `celery -A apps.worker.tasks worker --loglevel=info`

Staging/production must use R2 or S3 — mock uploads are development-only. Full cloud steps: [DEPLOYMENT.md](DEPLOYMENT.md).

---

## 6. Secrets & production hygiene

- [ ] Rotate `JWT_SECRET` before any public deploy
- [ ] Do not commit `.env` (keep using `.env.example` as the template)
- [ ] Restrict MongoDB Network Access to your IPs
- [ ] Rotate Google and TikTok secrets if they were ever shared
- [ ] Set `FRONTEND_URL` / `BACKEND_URL` to your real HTTPS domains and update OAuth redirect URIs to match

---

## 7. Recommended new-user walkthrough (you in the browser)

Do this once Google redirect URI is correct:

1. **Landing** → Get Started  
2. **Register with email** → Dashboard  
3. Create a project → Upload a small image/video/audio → Metadata → Analyze  
4. Open **Trends**, **Settings** (save profile), **Logout**  
5. **Login with email** again  
6. Logout → **Social / Phone** → Phone OTP (use shown Dev OTP) → Logout → Phone again  
7. **Continue with Google** (after console setup) → Logout → Google again  
8. Optional: after Google, add an email + password via Settings / `POST /api/v1/auth/set-password` so email login also works  

---

## Quick verification commands

```bash
# Health
curl http://127.0.0.1:8000/health

# Which social providers are ready
curl http://127.0.0.1:8000/api/v1/auth/social/providers
```

Expected when only Google is set up:

```json
{
  "env": "development",
  "frontend_url": "http://localhost:3000",
  "backend_url": "http://127.0.0.1:8000",
  "providers": {
    "google": {
      "configured": true,
      "authorize_url": "/api/v1/auth/social/google/authorize",
      "redirect_uri": "http://127.0.0.1:8000/api/v1/auth/social/google/callback"
    },
    "tiktok": { "configured": false }
  }
}
```
