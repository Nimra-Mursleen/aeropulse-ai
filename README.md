# AeroPulse AI — Standalone Desktop & Installable Mobile/Web App

Built from the original `FlightDelayPredictor` project — now available as **both**:

1. **A real standalone Windows desktop app (`AeroPulseAI.exe`)** — opens in its own native window with the AeroPulse AI icon, **no browser tabs and no `localhost` address bar**.
2. **A cloud-deployable PWA (`Dockerfile` + `render.yaml`)** — push to GitHub and deploy to get a public **`https://`** link that **anyone on Android, iPhone, Windows, or Mac** can install straight onto their phone or PC.

---

## 1. Windows Desktop App (Ready to Use)

Double-click **`AeroPulse AI`** on your Desktop (or run directly):

```
dist\AeroPulseAI\AeroPulseAI.exe
```

To rebuild the `.exe` after code changes:

```powershell
.venv\Scripts\python.exe scripts\build_exe.py
```

*(Optional Groq AI key: place a `.env` file with `GROQ_API_KEY=...` next to `AeroPulseAI.exe`, or enter it inside the app's **Settings** modal. Without a key, AeroPulse runs 100% locally using the ML model + Local RAG Engine.)*

---

## 2. Mobile Phones & Sharing With Other People (`https://`)

Mobile phones can only install web apps from a real **`https://`** link (not `localhost`). This folder is ready to deploy in minutes:

### Option A: Render (Free tier, easiest)
1. Push this folder to a GitHub repository.
2. Go to [render.com](https://render.com) → **New → Blueprint** → select the repo.
3. Render automatically reads **`render.yaml`** and **`Dockerfile`**, builds the app, and gives you a public URL like `https://aeropulse-ai.onrender.com`.
4. *(Optional)* Add `GROQ_API_KEY` in Render's Environment Variables tab.

### Option B: Any Docker Host (Railway, Fly.io, Hugging Face Spaces)
```bash
docker build -t aeropulse-ai .
docker run -p 8000:8000 -e GROQ_API_KEY=your_key aeropulse-ai
```

### How Others Install It on Their Phone
- **Android (Chrome):** Open your `https://` link → tap **"Install app"** banner (or menu `⋮` → **Add to Home screen**).
- **iPhone (Safari):** Open your `https://` link → tap **Share** → **Add to Home Screen**.

It installs with the AeroPulse AI icon and opens full-screen like a native app!

---

## 3. Developer Mode (Run From Source)

- Native desktop window: `.venv\Scripts\python.exe desktop_app.py`
- Local browser / API dev server: double-click `start.bat` (API docs at `/docs`)
- Refresh dataset stats from CSV: `.venv\Scripts\python.exe scripts\precompute_stats.py "path\to\flights_dataset.csv"`
