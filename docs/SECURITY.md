# SECURITY

Image3D Studio is a local app for one user. The server listens on `127.0.0.1` by default. **Do not
expose it to a network or the internet**: it has no login.

## Passwords, sessions and cookies

None. The app has no accounts and sets no cookies.

## CSRF and other sites

- CORS allows `http://127.0.0.1:8000` and `http://localhost:8000` by default
  (`IMAGE3D_ALLOWED_ORIGINS`). Credentials are off.
- There is no CSRF token and no check of the `Host` header. CORS stops another site from reading
  answers, but it does not stop every request. This is accepted for local use only.

## Permissions model

| Role | Module | Action |
|------|--------|--------|
| Anyone who can reach the port | all | all |

If the app is ever hosted or shared, it first needs login, permissions, CSRF protection, a `Host`
check, rate limits and HTTPS.

## Input checks

- **Uploads:** the extension must be PNG, JPG, JPEG or WEBP, and Pillow must read the content as one of
  those formats. Limits: 25 MB (`IMAGE3D_MAX_UPLOAD_MB`), 20,000 pixels on a side, 60 megapixels.
- **Paths:** ids and file names must match strict patterns or fixed lists before they are used in a
  path. Uploads are stored under fixed names, not under the user's file name.
- **Mesh files:** NPZ files are read with `allow_pickle=False`.
- **Bodies:** Pydantic checks colours, numbers, sizes, settings and names.
- **Project files:** a damaged `project.json` gives an error message or is left out of the list.

## Secrets

- The app uses no secrets now. `.env.example` has empty names for an AI provider
  (`IMAGE3D_AI_PROVIDER`, `IMAGE3D_AI_API_KEY`), and no code reads them.
- `run.py` loads `.env`. The file is in `.gitignore`. AI agents never open it.

## Personal data

- The original image keeps its full EXIF block, which can hold a GPS position. `metadata.json` keeps
  camera, software and date, and only a yes/no flag for GPS.
- Projects contain a copy of the image, so share project folders with care.
- The app sends nothing to another computer. FastAPI's own page at `/docs` loads its script from a CDN.

## Logging

| Logged (console only) | Never log |
|-----------------------|-----------|
| ids, original file name, image size, project name, counts, timing, error traces | keys, `.env` values, image content |

An unexpected error returns 500 with the error text. That can show a local path, which is acceptable
for local use only.

## Code check of 2026-12-23

An AI assistant read the code and searched it for risky calls. It found no malicious code, no hidden
network calls and no scrambled code. The vendored Three.js files are identical to the official r160
release. The OSV database listed one issue for the installed app packages: Pillow 13.0.0,
GHSA-rr9w-vmjp-9cg9, a crash in `ImageMath`, which this app does not use. This was not a professional
security audit.
