# AmbuAI: AI-Based Emergency Ambulance Routing and Hospital Coordination System
Flask + MySQL (SQLite fallback) + Leaflet/OpenStreetMap + Python AI routing (`ai_routing.py`).

## Run locally
1. `pip install -r requirements.txt`
2. MySQL (optional): `mysql -u root -p < schema.sql`, then `set DATABASE_URL=mysql+pymysql://USER:PASS@localhost/ambulance_db` (Linux/Mac: `export`).
   If MySQL is unreachable the app uses SQLite automatically, so the demo still works.
3. `python app.py` and open http://127.0.0.1:5000. Tables, new columns and sample data are created or updated on start.

Demo logins: patient@demo.com / demo123, hospital@demo.com / hosp123, admin@demo.com / admin123.
**These are for local demos only. Change or remove them before a public deployment.**
Internet is needed for map tiles, OSRM road routes, Chart.js and hospital search.

## Project structure
```
app.py              Flask app: models, API routes, SOS checks, hospital search, photo check
ai_routing.py       AI ambulance + hospital recommendation
requirements.txt    Python packages
schema.sql          MySQL schema (optional)
templates/          base, index, about, services, request, track, hospitals, auth, dashboard, admin, reports
static/             style.css, app.js, sos_followup.js, hospital_search.js (uploads/ is created at runtime)
tests/              test_ai_routing.py
```

## Features
- **Request Ambulance / SOS**: SOS dispatches at once. Normal requests wait for staff verification on the admin page.
  After SOS the patient can confirm the emergency, add photos or video, and the saved emergency contact is notified
  (demo mode unless Twilio is configured).
- **Admin dashboard**: live alerts (sound, banner, notification), patient details and photos, call-the-patient log,
  verification status (Pending Verification / Genuine / Suspicious), repeated-SOS warning and GPS consistency check.
  These checks are advisory only and never delay or reject an ambulance.
- **Hospital search** (`/hospitals`): search by location (city, town, district, state, PIN code), by hospital name, or both.
  GPS is optional and "Search Across India" is available. Results come from AmbuAI-registered hospitals and OpenStreetMap
  with no fixed distance limit. Bed numbers are shown only for registered hospitals; sample hospitals are labelled "Demo data".
- **Photo authenticity check**: uploaded accident photos get an AI estimate (Likely Genuine / Possibly AI-Generated /
  Uncertain - Manual Verification Required) that only hospital staff see. It is an estimate, not proof.
- **Track, Reports, Ayushman check** (format-only demo), patient dashboard with medical profile.

## Main API routes
| Area | Routes |
|---|---|
| Account | `POST /api/register`, `POST /api/login`, `GET/POST /api/me` |
| Requests | `POST /api/request`, `POST /api/sos`, `GET /api/request/<id>`, `GET /api/requests`, `POST /api/request/<id>/status` |
| SOS follow-up | `POST /api/request/<id>/media`, `.../confirm`, `.../call`, `.../verify` |
| Photo check | `POST /api/media/<id>/review`, `POST /api/media/<id>/analyse` |
| Hospital search | `GET /api/hospitals/search`, `GET /api/geo/search`, `GET /api/geo/reverse`, `GET /api/hospitals`, `GET /api/ambulances` |
| Admin / reports | `POST /api/admin/<kind>`, `PATCH|DELETE /api/admin/<kind>/<id>`, `GET /api/stats` |

## Optional environment variables
| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Flask session key. **Set a long random value in production.** |
| `DATABASE_URL` | MySQL/other database URL (SQLite is used if unreachable) |
| `NOMINATIM_EMAIL` | Your email, sent to OpenStreetMap as its usage policy requires |
| `GEOCODE_COUNTRIES` | e.g. `in` to restrict place search to India |
| `OVERPASS_URL`, `NOMINATIM_URL`, `INDIA_AREA_ID` | Use your own OpenStreetMap servers or area id |
| `SIGHTENGINE_USER`, `SIGHTENGINE_SECRET`, `AI_DETECT_PROVIDER` | Enable the photo authenticity check |
| `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM` | Send real SMS to emergency contacts |

## Deploy (for example on Render)
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app --workers 1 --threads 8 --timeout 180`
- Add `SECRET_KEY` (and any optional variables above) as environment variables.
- On free hosting, the SQLite database and uploaded photos are reset on every restart or redeploy.

## Limits
- AI and detection results are estimates and are never used to delay or reject emergency help.
- OpenStreetMap may not list every hospital, and free public OpenStreetMap servers can be slow or busy.
- Bed availability is shown only for hospitals registered with AmbuAI.