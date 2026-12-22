import os, re, json, random, uuid, threading, time, mimetypes
import urllib.request, urllib.parse
from math import radians, sin, cos, asin, sqrt
from collections import Counter
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, session, redirect
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import create_engine, inspect, text, or_
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from ai_routing import recommend

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")

# ---------- upload settings ----------
app.config["MAX_CONTENT_LENGTH"] = 150 * 1024 * 1024          # cap for one whole upload request
UPLOAD_DIR = os.path.join(app.static_folder, "uploads")
IMG = {"jpg", "jpeg", "png", "webp", "gif"}
VID = {"mp4", "webm", "mov"}
MAX_MEDIA = 5

def pick_db():
    url = os.getenv("DATABASE_URL", "mysql+pymysql://root:password@localhost/ambulance_db")
    try:
        create_engine(url).connect().close(); print("Using MySQL"); return url
    except Exception as e:
        print("MySQL unavailable -> SQLite fallback for demo:", str(e)[:80]); return "sqlite:///ambulance.db"

app.config["SQLALCHEMY_DATABASE_URI"] = pick_db()
db = SQLAlchemy(app)
S = db.String

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(S(80)); email = db.Column(S(120), unique=True); pw = db.Column(S(255))
    role = db.Column(S(20), default="patient"); phone = db.Column(S(20)); blood = db.Column(S(5))
    allergies = db.Column(S(200)); conditions = db.Column(S(200)); contact = db.Column(S(80))
    abha = db.Column(S(20)); insurance = db.Column(S(80))

class Hospital(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(S(120)); address = db.Column(S(200)); lat = db.Column(db.Float); lng = db.Column(db.Float)
    beds = db.Column(db.Integer); icu = db.Column(db.Integer); specialties = db.Column(S(200))
    facilities = db.Column(S(200)); phone = db.Column(S(20)); blood = db.Column(db.Text)
    ayushman = db.Column(db.Boolean, default=False)
    is_demo = db.Column(db.Boolean)        # True = sample/demo hospital (its bed numbers are NOT real)

class Ambulance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    plate = db.Column(S(20)); driver = db.Column(S(60)); phone = db.Column(S(20)); type = db.Column(S(5), default="BLS")
    lat = db.Column(db.Float); lng = db.Column(db.Float); status = db.Column(S(20), default="Available")

class Req(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer); patient = db.Column(S(80)); age = db.Column(db.Integer); phone = db.Column(S(20))
    etype = db.Column(S(30)); sev = db.Column(db.Integer); lat = db.Column(db.Float); lng = db.Column(db.Float)
    amb_id = db.Column(db.Integer); hosp_id = db.Column(db.Integer); eta = db.Column(db.Float); km = db.Column(db.Float)
    status = db.Column(S(20), default="Dispatched"); created = db.Column(S(30)); insurance = db.Column(S(120))
    note = db.Column(S(300)); sos = db.Column(db.Boolean, default=False); reason = db.Column(db.Text)
    confirm = db.Column(S(12)); confirm_at = db.Column(S(30))   # "Confirmed" / "Cancelled" (patient's answer)
    sid = db.Column(S(40)); dup_count = db.Column(db.Integer)   # browser id; earlier SOS from the same person in DUP_WINDOW_MIN
    gps_ok = db.Column(db.Boolean); gps_note = db.Column(S(200))   # GPS availability / consistency check (advisory)
    verify = db.Column(S(20)); verify_by = db.Column(S(80)); verify_at = db.Column(S(30)); verify_note = db.Column(S(200))  # staff verification
    contact_note = db.Column(S(160))                     # result of notifying the patient's emergency contact
    call_result = db.Column(S(40)); call_by = db.Column(S(80)); call_at = db.Column(S(30)); call_note = db.Column(S(200))  # staff call log

class Media(db.Model):
    """Photos / videos attached to an ambulance request."""
    id = db.Column(db.Integer, primary_key=True)
    req_id = db.Column(db.Integer, index=True, nullable=False)
    url = db.Column(S(300), nullable=False)
    kind = db.Column(S(10))   # "image" or "video"
    # image authenticity check (AI estimate, advisory only) and the staff member's own review of it
    ai_label = db.Column(S(60)); ai_score = db.Column(db.Float); ai_note = db.Column(S(400)); ai_provider = db.Column(S(30)); ai_at = db.Column(S(30))
    rev_result = db.Column(S(30)); rev_by = db.Column(S(80)); rev_at = db.Column(S(30)); rev_note = db.Column(S(200))

def d(o): return {c.name: getattr(o, c.name) for c in o.__table__.columns}
def hd(h):
    o = d(h)
    try: o["blood"] = json.loads(h.blood or "{}")
    except ValueError: o["blood"] = {}
    return o
def full(r):
    a = db.session.get(Ambulance, r.amb_id); h = db.session.get(Hospital, r.hosp_id)
    o = d(r); o["amb"] = d(a) if a else {"plate": "(removed)", "type": "-", "driver": "-", "phone": "-", "lat": r.lat, "lng": r.lng}
    o["hosp"] = hd(h) if h else {"name": "(removed)", "lat": r.lat, "lng": r.lng, "beds": 0, "icu": 0, "blood": {}}
    o["media"] = media_list(r.id)
    public(o)
    if not can_touch(r): o.pop("contact_note", None)
    return o
def me():
    return db.session.get(User, session["uid"]) if "uid" in session else None
def err(m, c=400): return jsonify(error=m), c

def public(o):
    """Remove internal fields before a request is sent to a browser (staff-only fields only go to staff)."""
    o.pop("sid", None)
    if not staff():
        for k in ("call_result", "call_by", "call_at", "call_note", "dup_count", "gps_ok", "gps_note",
                  "verify", "verify_by", "verify_at", "verify_note"): o.pop(k, None)
    return o

def sid():
    if "sid" not in session: session["sid"] = uuid.uuid4().hex
    return session["sid"]

def media_list(rid):
    """Attached files. Only hospital staff see the authenticity result and review (patients are not shown it)."""
    out = []
    for m in Media.query.filter_by(req_id=rid).order_by(Media.id):
        o = {"url": m.url, "kind": m.kind}
        if staff():
            o["id"] = m.id
            if m.kind == "image":
                o["ai"] = {"label": m.ai_label or IMG_ANALYSING, "score": m.ai_score, "note": m.ai_note, "provider": m.ai_provider, "at": m.ai_at}
            o["review"] = {"result": m.rev_result, "by": m.rev_by, "at": m.rev_at, "note": m.rev_note} if m.rev_result else None
        out.append(o)
    return out

def can_touch(r):
    """Owner, the browser session that created the request, or staff."""
    u = me()
    return bool((u and r.user_id == u.id) or r.id in session.get("my_reqs", []) or staff())

# ---------- SOS checks: duplicate requests + GPS verification ----------
# Advisory only: results are shown to hospital staff. Nothing here delays, holds or rejects an ambulance.
DUP_WINDOW_MIN = 30                          # "short period" for repeated SOS from the same person
SERVICE_BOX = (16.8, 18.0, 77.8, 79.2)       # lat_min, lat_max, lng_min, lng_max (Hyderabad region)
DEFAULT_LOC = (17.4065, 78.4772)             # location the app falls back to when the phone's GPS fails
VERIFY_STATES = ("Pending Verification", "Genuine", "Suspicious")

def km_between(a, b, c, e):
    p = radians(c - a); q = radians(e - b)
    h = sin(p / 2) ** 2 + cos(radians(a)) * cos(radians(c)) * sin(q / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))

def parse_t(x):
    try: return datetime.strptime(x.created, "%Y-%m-%d %H:%M")
    except Exception: return None

def check_sos(rid):
    """Runs in a background thread AFTER dispatch."""
    with app.app_context():
        try:
            r = db.session.get(Req, rid)
            conds = []
            if r.sid: conds.append(Req.sid == r.sid)
            if r.user_id: conds.append(Req.user_id == r.user_id)
            if r.phone: conds.append(Req.phone == r.phone)
            prior = Req.query.filter(Req.sos == True, Req.id < rid, or_(*conds)).order_by(Req.id.desc()).limit(20).all() if conds else []
            t0 = parse_t(r) or datetime.now()
            # 1. duplicate SOS from the same person
            cutoff = t0 - timedelta(minutes=DUP_WINDOW_MIN)
            r.dup_count = sum(1 for p in prior if (parse_t(p) or datetime.min) >= cutoff)
            # 2. GPS: available? sensible? consistent with the previous SOS?
            issues = []
            if r.lat is None or r.lng is None or (r.lat == 0 and r.lng == 0) or not (-90 <= r.lat <= 90 and -180 <= r.lng <= 180):
                issues.append("location missing or invalid")
            else:
                if abs(r.lat - DEFAULT_LOC[0]) < 1e-6 and abs(r.lng - DEFAULT_LOC[1]) < 1e-6:
                    issues.append("phone GPS unavailable, default city location used")
                la0, la1, ln0, ln1 = SERVICE_BOX
                if not (la0 <= r.lat <= la1 and ln0 <= r.lng <= ln1): issues.append("outside the service area")
                for p in prior:
                    tp = parse_t(p)
                    if tp and 0 <= (t0 - tp).total_seconds() <= 7200 and p.lat is not None and p.lng is not None:
                        km = km_between(p.lat, p.lng, r.lat, r.lng); mins = max((t0 - tp).total_seconds() / 60, 1)
                        if km > 5 and km / (mins / 60) > 150:
                            issues.append(f"location jumped {km:.0f} km in {mins:.0f} min since the previous SOS")
                        break
            r.gps_ok = not issues
            r.gps_note = "Available and consistent" if not issues else "; ".join(issues)[:200]
            db.session.commit()
        except Exception:
            db.session.rollback()

# ---------- accident image authenticity check ----------
# An AI-image-detection API gives an ESTIMATE of whether a photo is AI-generated. It is never 100% accurate, so the
# result is only a hint for hospital staff: it never delays the request, hides a photo or changes the ambulance.
# Configure with: SIGHTENGINE_USER and SIGHTENGINE_SECRET (https://sightengine.com, "AI-generated image detection").
GENUINE, POSS_AI, UNCERTAIN = "Likely Genuine", "Possibly AI-Generated", "Uncertain \u2013 Manual Verification Required"
IMG_ANALYSING = "Analysing"
AI_HIGH, AI_LOW = 0.80, 0.20     # score >= AI_HIGH -> Possibly AI-Generated; score <= AI_LOW -> Likely Genuine; otherwise Uncertain

class DetectUnavailable(Exception): pass

def post_multipart(url, fields, file_field, filename, content, mimetype, timeout=25):
    b = uuid.uuid4().hex; parts = []
    for k, v in fields.items(): parts += [f"--{b}".encode(), f'Content-Disposition: form-data; name="{k}"'.encode(), b"", str(v).encode()]
    parts += [f"--{b}".encode(), f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"'.encode(),
              f"Content-Type: {mimetype}".encode(), b"", content, f"--{b}--".encode(), b""]
    rq = urllib.request.Request(url, data=b"\r\n".join(parts), headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(rq, timeout=timeout) as f: return json.loads(f.read().decode())

def detect_sightengine(data, filename, mimetype):
    user, secret = os.getenv("SIGHTENGINE_USER"), os.getenv("SIGHTENGINE_SECRET")
    if not (user and secret): raise DetectUnavailable("The AI detection service is not configured yet")
    j = post_multipart("https://api.sightengine.com/1.0/check.json", {"models": "genai", "api_user": user, "api_secret": secret},
                       "media", filename, data, mimetype)
    if j.get("status") != "success": raise RuntimeError("detector returned an error")
    return float(j["type"]["ai_generated"]), "sightengine"      # probability (0-1) that the image is AI-generated

DETECTORS = {"sightengine": detect_sightengine}                  # add another provider here and select it with AI_DETECT_PROVIDER

AI_MARKS = {b"trainedalgorithmicmedia": "AI-generation tag in the file metadata", b"stable diffusion": "Stable Diffusion text in the metadata",
            b"midjourney": "Midjourney text in the metadata", b"dall-e": "DALL-E text in the metadata", b"adobe firefly": "Adobe Firefly text in the metadata",
            b"comfyui": "ComfyUI text in the metadata", b"automatic1111": "AUTOMATIC1111 text in the metadata", b"parameters\x00": "image-generator settings stored in the file",
            b"cfg scale": "image-generator settings stored in the file"}
EDIT_MARKS = {b"photoshop": "Photoshop", b"gimp": "GIMP", b"snapseed": "Snapseed", b"lightroom": "Lightroom", b"pixelmator": "Pixelmator",
              b"picsart": "PicsArt", b"canva": "Canva", b"facetune": "Facetune"}

def metadata_hints(data):
    head = data[:1_000_000].lower()
    ai = sorted({v for k, v in AI_MARKS.items() if k in head})
    edited = sorted({v for k, v in EDIT_MARKS.items() if k in head})
    return {"ai": ai, "edited": edited, "exif": b"exif\x00\x00" in head}

def classify(score, hints, error=None):
    """Turn the detector score + metadata hints into one of the three labels, plus a short note for staff."""
    notes = []
    if score is not None: notes.append(f"Detector estimates a {round(score * 100)}% chance that the image is AI-generated.")
    if error: notes.append(error + ".")
    if hints["ai"]: notes.append("Metadata hints: " + "; ".join(hints["ai"]) + ".")
    if hints["edited"]: notes.append("The file shows signs of editing software (" + ", ".join(hints["edited"]) + ").")
    notes.append("The file contains camera (EXIF) metadata." if hints["exif"] else
                 "No camera (EXIF) metadata. Messaging apps often remove it, so this alone proves nothing.")
    if hints["ai"] or (score is not None and score >= AI_HIGH): label = POSS_AI
    elif score is not None and score <= AI_LOW and not hints["edited"]: label = GENUINE
    else: label = UNCERTAIN
    if score is None and not hints["ai"] and not error: notes.insert(0, "No detector result.")
    return label, " ".join(notes)[:400]

def analyse_image(mid):
    """Runs in a background thread after the upload has been saved. Failures end as 'Uncertain - Manual Verification Required'."""
    with app.app_context():
        try:
            m = db.session.get(Media, mid)
            path = os.path.join(UPLOAD_DIR, str(m.req_id), os.path.basename(m.url))
            with open(path, "rb") as f: data = f.read()
            hints = metadata_hints(data); score = provider = error = None
            try:
                provider_name = os.getenv("AI_DETECT_PROVIDER", "sightengine")
                score, provider = DETECTORS[provider_name](data, os.path.basename(path), mimetypes.guess_type(path)[0] or "image/jpeg")
            except DetectUnavailable as e: error = str(e)
            except Exception: error = "The AI detection service could not be reached or gave no answer"
            m.ai_label, m.ai_note = classify(score, hints, error)
            m.ai_score, m.ai_provider = score, provider
            m.ai_at = datetime.now().strftime("%Y-%m-%d %H:%M"); db.session.commit()
        except Exception:
            db.session.rollback()
            try:
                m = db.session.get(Media, mid); m.ai_label = UNCERTAIN; m.ai_note = "The automatic check failed. Please review this photo manually."
                m.ai_at = datetime.now().strftime("%Y-%m-%d %H:%M"); db.session.commit()
            except Exception: db.session.rollback()

@app.post("/api/media/<int:mid>/review")
def review_media(mid):
    """Hospital staff record their own judgement of a photo (the AI result is only a hint)."""
    u = me()
    if not staff(): return err("Staff login required", 403)
    m = db.session.get(Media, mid)
    if not m: return err("File not found", 404)
    j = request.json or {}
    if j.get("result") not in ("Confirmed genuine", "Suspected fake"): return err("Invalid review result")
    m.rev_result = j["result"]; m.rev_by = u.name; m.rev_note = (j.get("note") or "")[:200]
    m.rev_at = datetime.now().strftime("%Y-%m-%d %H:%M"); db.session.commit(); return jsonify(ok=True)

@app.post("/api/media/<int:mid>/analyse")
def reanalyse_media(mid):
    if not staff(): return err("Staff login required", 403)
    m = db.session.get(Media, mid)
    if not m or m.kind != "image": return err("Image not found", 404)
    m.ai_label = None; db.session.commit()
    threading.Thread(target=analyse_image, args=(mid,), daemon=True).start()
    return jsonify(ok=True)

# ---------- emergency contact notification ----------
def send_sms(to, body):
    """Sends through Twilio when TWILIO_SID / TWILIO_TOKEN / TWILIO_FROM are set; otherwise demo mode (nothing is sent)."""
    acct, tok, frm = os.getenv("TWILIO_SID"), os.getenv("TWILIO_TOKEN"), os.getenv("TWILIO_FROM")
    if not (acct and tok and frm): return "demo mode - SMS provider not configured, message not actually sent"
    import urllib.request, urllib.parse, base64
    rq = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{acct}/Messages.json",
                                data=urllib.parse.urlencode({"To": to, "From": frm, "Body": body}).encode())
    rq.add_header("Authorization", "Basic " + base64.b64encode(f"{acct}:{tok}".encode()).decode())
    urllib.request.urlopen(rq, timeout=10).read()
    return "SMS sent"

def notify_contact(rid):
    """Runs in a background thread AFTER dispatch. Failure never affects the ambulance."""
    with app.app_context():
        note = "Could not notify emergency contact"
        try:
            r = db.session.get(Req, rid); u = db.session.get(User, r.user_id) if r and r.user_id else None
            if not u or not (u.contact or "").strip(): note = "No emergency contact on file"
            else:
                digits = re.sub(r"\D", "", u.contact)
                if len(digits) < 10: note = "Emergency contact has no valid phone number"
                else:
                    to = "+91" + digits if len(digits) == 10 else "+" + digits
                    amb = db.session.get(Ambulance, r.amb_id)
                    body = (f"AmbuAI SOS: {u.name} pressed SOS at {r.created}. Ambulance {amb.plate if amb else ''} is on the way "
                            f"(ETA {r.eta} min). Location: https://www.google.com/maps?q={r.lat},{r.lng}")
                    try: note = f"****{digits[-4:]}: " + send_sms(to, body)
                    except Exception as e: note = f"****{digits[-4:]}: failed ({str(e)[:60]})"
            r = db.session.get(Req, rid); r.contact_note = note; db.session.commit()
        except Exception:
            db.session.rollback()

def ensure_columns():
    """Add new columns to existing tables (create_all only creates missing tables)."""
    insp = inspect(db.engine)
    for M in (Req, Hospital, Media):
        have = {c["name"] for c in insp.get_columns(M.__tablename__)}
        for c in M.__table__.columns:
            if c.name not in have:
                db.session.execute(text(f"ALTER TABLE {M.__tablename__} ADD COLUMN {c.name} {c.type.compile(dialect=db.engine.dialect)}"))
    db.session.commit()

# ---------- pages ----------
for path, t in {"/": "index", "/about": "about", "/services": "services", "/request": "request_page", "/track": "track",
                "/hospitals": "hospitals", "/auth": "auth", "/dashboard": "dashboard", "/admin": "admin",
                "/reports": "reports"}.items():
    app.add_url_rule(path, t, lambda t=t: render_template(t.replace("request_page", "request") + ".html"))

@app.route("/logout")
def logout(): session.clear(); return redirect("/")

# ---------- auth / profile ----------
@app.post("/api/register")
def register():
    j = request.json
    if not j.get("email") or not j.get("password") or not j.get("name"): return err("Name, email and password are required")
    if User.query.filter_by(email=j["email"]).first(): return err("Email already registered")
    u = User(name=j["name"], email=j["email"], pw=generate_password_hash(j["password"]),
             role=j.get("role") if j.get("role") in ("patient", "hospital") else "patient", phone=j.get("phone"))
    db.session.add(u); db.session.commit(); session["uid"] = u.id
    return jsonify(role=u.role)

@app.post("/api/login")
def login():
    j = request.json; u = User.query.filter_by(email=j.get("email")).first()
    if not u or not check_password_hash(u.pw, j.get("password", "")): return err("Invalid email or password", 401)
    if j.get("role") and j["role"] != u.role: return err(f"This account is a {u.role} account, not {j['role']}", 403)
    session["uid"] = u.id; return jsonify(role=u.role)

@app.route("/api/me", methods=["GET", "POST"])
def profile():
    u = me()
    if not u: return err("Login required", 401)
    if request.method == "POST":
        for k in ("name", "phone", "blood", "allergies", "conditions", "contact", "abha", "insurance"):
            if k in request.json: setattr(u, k, request.json[k])
        db.session.commit()
    o = d(u); o.pop("pw"); return jsonify(o)

# ---------- dispatch ----------
def dispatch(j, sos=False):
    ambs = [d(a) for a in Ambulance.query.all()]; hosps = [d(h) for h in Hospital.query.all()]
    rec = recommend(float(j["lat"]), float(j["lng"]), j.get("etype", "Other"), j.get("severity", 3), ambs, hosps)
    if not rec: return None
    u = me()
    r = Req(user_id=u.id if u else None, patient=j.get("patient") or (u.name if u else "Unknown"), age=int(j.get("age") or 0),
            phone=j.get("phone") or (u.phone if u else ""), etype=j.get("etype", "Other"), sev=rec["severity"],
            lat=float(j["lat"]), lng=float(j["lng"]), amb_id=rec["amb_id"], hosp_id=rec["hosp_id"], eta=rec["eta"],
            km=rec["km"], created=datetime.now().strftime("%Y-%m-%d %H:%M"), insurance=j.get("insurance", ""),
            note=j.get("note", ""), sos=sos, reason=rec["reason"],
            status="Dispatched" if sos else "Pending", sid=sid())   # normal requests wait for staff verification
    db.session.get(Ambulance, rec["amb_id"]).status = "Dispatched"
    h = db.session.get(Hospital, rec["hosp_id"]); h.beds = max(0, h.beds - 1)
    db.session.add(r); db.session.commit()
    # remember which requests this browser session created (lets guests attach media to their own request)
    session["my_reqs"] = (session.get("my_reqs", []) + [r.id])[-20:]
    return full(r)

@app.post("/api/request")
def new_request():
    j = request.json
    if not j.get("patient") or not j.get("lat") or not j.get("lng"): return err("Patient name and location are required")
    r = dispatch(j); return jsonify(r) if r else err("No ambulance available right now. Call 108.", 503)

@app.post("/api/sos")
def sos():
    u = me(); j = request.json
    j.update(etype="Other", severity=5, patient=u.name if u else "SOS caller",
             note=f"SOS. Blood {u.blood}; allergies {u.allergies}; conditions {u.conditions}; contact {u.contact}" if u else "SOS")
    if u: j["insurance"] = f"{u.insurance or ''} {u.abha or ''}".strip()
    r = dispatch(j, True)                       # 1. ambulance is dispatched and staff alerted immediately
    if not r: return err("No ambulance available. Call 108.", 503)
    threading.Thread(target=check_sos, args=(r["id"],), daemon=True).start()  # 2. duplicate + GPS checks run in parallel
    threading.Thread(target=notify_contact, args=(r["id"],), daemon=True).start()   # 3. emergency contact is notified
    return jsonify(r)

@app.get("/api/request/<int:i>")
def get_request(i):
    r = db.session.get(Req, i); return jsonify(full(r)) if r else err("Request not found", 404)

@app.post("/api/request/<int:i>/media")
def upload_media(i):
    r = db.session.get(Req, i)
    if not r: return err("Request not found", 404)

    if not can_touch(r): return err("Not allowed", 403)

    files = [f for f in request.files.getlist("media") if f and f.filename]
    if not files: return err("No files received")
    if Media.query.filter_by(req_id=i).count() + len(files) > MAX_MEDIA:
        return err(f"Maximum {MAX_MEDIA} files per request")

    # validate everything first so a bad file does not leave a half-saved upload
    checked = []
    for f in files:
        ext = secure_filename(f.filename).rsplit(".", 1)[-1].lower()
        if ext in IMG and f.mimetype.startswith("image/"): kind = "image"
        elif ext in VID and f.mimetype.startswith("video/"): kind = "video"
        else: return err(f"{f.filename}: file type not allowed")
        checked.append((f, ext, kind))

    folder = os.path.join(UPLOAD_DIR, str(i))
    os.makedirs(folder, exist_ok=True)
    saved, new = [], []
    for f, ext, kind in checked:
        name = f"{uuid.uuid4().hex}.{ext}"
        f.save(os.path.join(folder, name))
        url = f"/static/uploads/{i}/{name}"
        mo = Media(req_id=i, url=url, kind=kind); db.session.add(mo); new.append(mo)
        saved.append({"url": url, "kind": kind})
    db.session.commit()
    for mo in new:                                   # authenticity check runs in parallel; the upload is already done
        if mo.kind == "image": threading.Thread(target=analyse_image, args=(mo.id,), daemon=True).start()
    return jsonify(ok=True, files=saved)

@app.post("/api/request/<int:i>/confirm")
def confirm_sos(i):
    """Patient answers 'is this a real emergency?'. Never changes dispatch - it only informs staff."""
    r = db.session.get(Req, i)
    if not r or not r.sos: return err("Request not found", 404)
    if not can_touch(r): return err("Not allowed", 403)
    ans = (request.json or {}).get("confirmed")
    if not isinstance(ans, bool): return err("confirmed must be true or false")
    r.confirm = "Confirmed" if ans else "Cancelled"; r.confirm_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.session.commit(); return jsonify(ok=True, confirm=r.confirm)

CALL_RESULTS = ("Answered - real emergency", "Answered - safe, pressed by mistake", "No answer", "Wrong number / unreachable")

@app.post("/api/request/<int:i>/call")
def log_call(i):
    """Hospital staff record the outcome of calling the patient."""
    u = me()
    if not staff(): return err("Staff login required", 403)
    r = db.session.get(Req, i)
    if not r: return err("Request not found", 404)
    j = request.json or {}
    if j.get("result") not in CALL_RESULTS: return err("Invalid call result")
    r.call_result = j["result"]; r.call_by = u.name; r.call_note = (j.get("note") or "")[:200]
    r.call_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    outcome = {"Answered - real emergency": "Genuine", "Answered - safe, pressed by mistake": "Suspicious"}.get(j["result"])
    if outcome:                                   # "No answer" / "Wrong number" prove nothing, so status stays as it is
        r.verify = outcome; r.verify_by = u.name; r.verify_at = r.call_at; r.verify_note = "Set from call result: " + j["result"]
    db.session.commit(); return jsonify(ok=True, verify=r.verify or "Pending Verification")

@app.post("/api/request/<int:i>/verify")
def set_verify(i):
    """Hospital staff record whether the emergency is genuine (admin verification)."""
    u = me()
    if not staff(): return err("Staff login required", 403)
    r = db.session.get(Req, i)
    if not r: return err("Request not found", 404)
    j = request.json or {}
    if j.get("status") not in VERIFY_STATES: return err("Invalid verification status")
    r.verify = j["status"]; r.verify_by = u.name; r.verify_note = (j.get("note") or "")[:200]
    r.verify_at = datetime.now().strftime("%Y-%m-%d %H:%M"); db.session.commit(); return jsonify(ok=True)

STATUSES = ("Pending", "Dispatched", "Picked up", "Completed", "Cancelled", "Rejected")
RELEASED = ("Completed", "Cancelled", "Rejected")

def apply_status(r, new):
    """Change a request's status and keep the ambulance / hospital bed in sync."""
    if new not in STATUSES: raise ValueError("Invalid status")
    old = r.status
    if old == new: return
    a = db.session.get(Ambulance, r.amb_id); h = db.session.get(Hospital, r.hosp_id)
    if new in RELEASED and old not in RELEASED:
        if a: a.status = "Available"
        if new in ("Cancelled", "Rejected") and h: h.beds += 1
    elif old in RELEASED and new not in RELEASED:          # request re-opened
        if a: a.status = "Dispatched"
        if old in ("Cancelled", "Rejected") and h: h.beds = max(0, h.beds - 1)
    r.status = new

@app.post("/api/request/<int:i>/status")
def set_status(i):
    if not staff(): return err("Staff login required", 403)
    r = db.session.get(Req, i)
    if not r: return err("Not found", 404)
    try: apply_status(r, (request.json or {}).get("status"))
    except ValueError as e: return err(str(e))
    db.session.commit(); return jsonify(ok=True)

@app.get("/api/requests")
def list_requests():
    u = me()
    if not u: return err("Login required", 401)
    q = Req.query.order_by(Req.id.desc())
    if u.role == "patient": q = q.filter_by(user_id=u.id)
    out = []
    for r in q.limit(100):
        a = db.session.get(Ambulance, r.amb_id); h = db.session.get(Hospital, r.hosp_id)
        o = d(r); o["amb"] = a.plate if a else "(removed)"; o["hosp"] = h.name if h else "(removed)"
        o["media"] = media_list(r.id)
        public(o)
        out.append(o)
    return jsonify(out)

# ---------- data ----------
@app.get("/api/hospitals")
def api_hospitals(): return jsonify([hd(h) for h in Hospital.query.all()])

@app.get("/api/ambulances")
def api_ambulances(): return jsonify([d(a) for a in Ambulance.query.all()])

# ---------- location search + hospital search (OpenStreetMap) ----------
# Geocoding uses Nominatim, hospital data uses Overpass (both OpenStreetMap services, no API key needed).
# There is NO fixed distance limit:
#   * a place (city / town / district / state) is searched by its boundary: every mapped hospital inside it
#   * "nearest" lists keep widening internally (RINGS_KM, never shown to users) until the whole country is covered
#   * "Search Across India" also finds hospitals by name anywhere in India
# Please set NOMINATIM_EMAIL to a contact address: the OSM usage policy requires an identifying User-Agent.
GEO_UA = "AmbuAI/1.0 (%s)" % os.getenv("NOMINATIM_EMAIL", "contact not set")
NOMINATIM = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org")
OVERPASS_URLS = [u.strip() for u in os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter,https://overpass.kumi.systems/api/interpreter,https://overpass.private.coffee/api/interpreter").split(",") if u.strip()]
INDIA_AREA = int(os.getenv("INDIA_AREA_ID", "3600304716"))     # Overpass area id of India (relation 304716)
RINGS_KM = (10, 30, 100, 300, 1000, 3500)                      # internal widening steps for "nearest first" lists
_cache, _geo_lock, _geo_last = {}, threading.Lock(), [0.0]

def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl: return hit[1]
    val = fn()
    if len(_cache) > 300: _cache.clear()
    _cache[key] = (time.time(), val); return val

def nominatim(path, params):
    with _geo_lock:                                   # public Nominatim allows at most 1 request per second
        wait = 1.1 - (time.time() - _geo_last[0])
        if wait > 0: time.sleep(wait)
        _geo_last[0] = time.time()
    rq = urllib.request.Request(f"{NOMINATIM}/{path}?" + urllib.parse.urlencode(params),
                                headers={"User-Agent": GEO_UA, "Accept-Language": "en"})
    with urllib.request.urlopen(rq, timeout=10) as f: return json.loads(f.read().decode())

def overpass(query, timeout=50):
    """Tries each Overpass server in turn, so one busy or slow server does not make a hospital 'disappear'."""
    last = None
    for url in OVERPASS_URLS:
        try:
            rq = urllib.request.Request(url, data=urllib.parse.urlencode({"data": query}).encode(), headers={"User-Agent": GEO_UA})
            with urllib.request.urlopen(rq, timeout=timeout) as f: return json.loads(f.read().decode()).get("elements", [])
        except Exception as e: last = e
    raise last or RuntimeError("no Overpass server configured")

def hospital_query(scope, name_re=None):
    """scope: int = Overpass area id, str = a ready-made filter such as '(around:1000,17.4,78.4)', None = whole planet."""
    nfs = [f'["{k}"~"{name_re}",i]' for k in ("name", "name:en", "alt_name")] if name_re else [""]
    flt = "" if scope is None else "(area.a)" if isinstance(scope, int) else scope
    pre = f"area({scope})->.a;" if isinstance(scope, int) else ""
    body = "".join(f'nwr["{k}"="hospital"]{nf}{flt};' for k in ("amenity", "healthcare") for nf in nfs)
    return f"[out:json][timeout:120][maxsize:536870912];{pre}({body});out center tags;"

def osm_area(area_id, rx=None): return cached(("a", area_id, rx), 86400 if not rx else 3600, lambda: overpass(hospital_query(area_id, rx), 120 if not rx else 50))
def osm_name(rx, scope):        return cached(("n", rx.lower(), scope), 3600, lambda: overpass(hospital_query(scope, rx), 90))
def osm_ring(lat, lng, km, rx=None):
    la, ln = round(lat, 2), round(lng, 2)
    return cached(("o", la, ln, km, rx), 3600, lambda: overpass(hospital_query(f"(around:{int((km + 2) * 1000)},{la},{ln})", rx), 50))

GENERIC_WORDS = {"hospital", "hospitals", "the", "and", "of", "hosp"}
def name_tokens(q):
    """Words to look for in a hospital name. Generic words such as 'Hospital' are dropped when other words remain,
    so 'KGN Hospital' also finds 'KGN Nursing Home' and 'Sri KGN Multispeciality Hospital'."""
    toks = [t[:40] for t in re.findall(r"\w+", q or "", re.U)]
    return ([t for t in toks if t.lower() not in GENERIC_WORDS] or toks)[:5]

def probe_regex(toks):
    """Regex sent to OpenStreetMap: only the longest word (the rarest), so word order and extra words do not matter.
    Short acronyms tolerate one separator between letters, so 'KGN' also finds 'K.G.N' and 'K G N'."""
    t = max(toks, key=len)
    return ".?".join(t) if len(t) <= 6 else t

def name_filter(els, toks):
    """Exact check in Python: every typed word must appear in the hospital's name (any spelling of the name tag)."""
    want = [norm_name(t) for t in toks]; out = []
    for e in els:
        tg = e.get("tags", {})
        blob = norm_name(" ".join(tg.get(k, "") for k in ("name", "name:en", "alt_name", "short_name", "official_name", "operator")))
        if all(w in blob for w in want): out.append(e)
    return out

NAME_RINGS_KM = (15, 50, 150, 500, 1500, 3500)       # internal widening steps for "a place + a hospital name" (never shown)
def named_near(anchor, toks, rx):
    """Hospitals with this name, nearest to the point first. Searches close to the place first (cheap and fast),
    and only widens when nothing is found, so a distant server-side scan is never needed for 'town + name'."""
    reg = registered_items(anchor, toks)
    for km in NAME_RINGS_KM:
        try: els = osm_ring(anchor[0], anchor[1], km, rx)
        except Exception: return merge(reg, [], anchor), "unavailable"
        items = merge([x for x in reg if x["distance_km"] <= km + 2], name_filter(els, toks), anchor)
        if items: return items, "ok"
    return merge(reg, [], anchor), "ok"

def geo_lookup(q, country=None, featuretype=None):
    base = {"format": "jsonv2", "limit": "6"}
    cc = country or os.getenv("GEOCODE_COUNTRIES")      # e.g. "in" = India only
    if featuretype: base["featuretype"] = featuretype
    tries = []
    if re.fullmatch(r"\d{6}", q): tries.append({**base, "postalcode": q, "countrycodes": cc or "in"})   # Indian PIN code
    tries.append({**base, "q": q, **({"countrycodes": cc} if cc else {})})
    for p in tries:
        data = cached(("s", tuple(sorted(p.items()))), 3600, lambda p=p: nominatim("search", p))
        if data: return data
    return []

@app.get("/api/geo/search")
def geo_search():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2 or len(q) > 120: return err("Enter a city, town, district, state or PIN code")
    country = request.args.get("country", "").lower()
    country = country if re.fullmatch(r"[a-z]{2}", country) else None
    ft = request.args.get("featuretype"); ft = ft if ft in ("state", "city", "settlement", "country") else None
    try: data = geo_lookup(q, country, ft)
    except Exception: return err("Location search is unavailable right now. Please try again in a moment.", 503)
    out = []
    for d in data:
        bb = [float(x) for x in d.get("boundingbox", [])] if d.get("boundingbox") else None   # south, north, west, east
        out.append({"name": d["display_name"], "lat": float(d["lat"]), "lng": float(d["lon"]), "osm_type": d.get("osm_type"),
                    "osm_id": d.get("osm_id"), "bbox": bb, "area": d.get("osm_type") == "relation"})
    return jsonify(out)

@app.get("/api/geo/reverse")
def geo_reverse():
    la, ln = num_arg("lat"), num_arg("lng")
    if la is None or ln is None: return err("lat and lng are required")
    try: d = cached(("r", round(la, 3), round(ln, 3)), 3600, lambda: nominatim("reverse", {"format": "jsonv2", "lat": la, "lon": ln, "zoom": 14}))
    except Exception: return jsonify(label=None)
    a = d.get("address", {}); parts = []
    for k in ("neighbourhood", "suburb", "city_district", "city", "town", "village", "county", "state"):
        if a.get(k) and a[k] not in parts: parts.append(a[k])
    return jsonify(label=", ".join(parts[:3]) or None)

def num_arg(name):
    try:
        v = float(request.args.get(name))
        return v if -180 <= v <= 180 else None
    except (TypeError, ValueError): return None

def norm_name(n): return re.sub(r"[\W_]+", "", (n or "").lower(), flags=re.U)   # letters/digits of any script

def osm_item(e, anchor):
    t = e.get("tags", {}); c = e.get("center") or e
    la, ln = c.get("lat"), c.get("lon")
    if la is None or ln is None: return None
    addr = t.get("addr:full") or ", ".join(x for x in (
        " ".join(y for y in (t.get("addr:housenumber"), t.get("addr:street")) if y),
        t.get("addr:suburb") or t.get("addr:neighbourhood"), t.get("addr:city") or t.get("addr:town") or t.get("addr:village"),
        t.get("addr:state"), t.get("addr:postcode")) if x)
    fac = []
    if t.get("emergency") == "yes": fac.append("Emergency department")
    if t.get("opening_hours") == "24/7": fac.append("Open 24/7")
    fac += [x.strip().replace("_", " ").capitalize() for x in (t.get("healthcare:speciality") or "").split(";") if x.strip()]
    beds = int(t["beds"]) if (t.get("beds") or "").isdigit() else None
    return {"id": f"osm-{e.get('type')}-{e.get('id')}", "name": t.get("name") or t.get("name:en") or t.get("operator") or "Hospital (name not listed)",
            "address": addr or None, "lat": la, "lng": ln,
            "distance_km": round(km_between(anchor[0], anchor[1], la, ln), 1) if anchor else None,
            "source": "osm", "demo": False, "beds_available": None, "icu_available": None, "beds_capacity": beds,
            "facilities": fac, "specialties": [], "phone": t.get("phone") or t.get("contact:phone"),
            "emergency": True if t.get("emergency") == "yes" else None, "hours": t.get("opening_hours"),
            "website": t.get("website") or t.get("contact:website")}

def registered_items(anchor, toks=None):
    """Hospitals registered with AmbuAI (staff-managed, or sample/demo data); optionally filtered by name words."""
    split = lambda x: [i.strip() for i in (x or "").split(",") if i.strip()]
    out = []
    for h in Hospital.query.all():
        if h.lat is None or h.lng is None: continue
        if toks and not all(t.lower() in (h.name or "").lower() for t in toks): continue
        out.append({"id": f"reg-{h.id}", "name": h.name, "address": h.address or None, "lat": h.lat, "lng": h.lng,
                    "distance_km": round(km_between(anchor[0], anchor[1], h.lat, h.lng), 1) if anchor else None,
                    "source": "registered", "demo": bool(h.is_demo), "beds_available": h.beds, "icu_available": h.icu,
                    "beds_capacity": None, "facilities": split(h.facilities), "specialties": split(h.specialties),
                    "phone": h.phone or None, "emergency": None, "hours": None, "website": None})
    return out

def merge(reg, els, anchor):
    """Registered hospitals + OpenStreetMap hospitals (duplicates dropped), nearest first (or A-Z without a reference point)."""
    out = list(reg); known = [(norm_name(x["name"]), x["lat"], x["lng"]) for x in reg]; seen = set()
    for e in els:
        it = osm_item(e, anchor)
        if not it or it["id"] in seen: continue
        seen.add(it["id"])
        if any(n == norm_name(it["name"]) or km_between(la, ln, it["lat"], it["lng"]) < 0.15 for n, la, ln in known): continue
        out.append(it)
    out.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] or 0, x["name"].lower()))
    return out

def nearest_items(anchor, need):
    """Nearest-first hospitals around a point. The search widens by itself until `need` hospitals are found or the
    whole country is covered, so there is no user-visible distance limit. Returns (items, osm_status)."""
    reg = registered_items(anchor)
    for i, km in enumerate(RINGS_KM):
        try: els = osm_ring(anchor[0], anchor[1], km)
        except Exception: return merge(reg, [], anchor), "unavailable"
        items = merge([x for x in reg if x["distance_km"] <= km + 2], els, anchor)
        if len(items) > need or i == len(RINGS_KM) - 1: return merge(reg, els, anchor) if i == len(RINGS_KM) - 1 else items, "ok"

@app.get("/api/hospitals/search")
def hospitals_search():
    """mode=near  : nearest hospitals to a point (no distance limit)
       mode=area  : every hospital inside an OSM area (city / district / state boundary)
       mode=name  : hospitals by name across India (scope=india) or everywhere (scope=world)
       q=<name>   : optional on near/area - searches location AND hospital name together"""
    a = request.args; mode = a.get("mode"); q = (a.get("q") or "").strip()
    lat, lng = num_arg("lat"), num_arg("lng")
    anchor = (lat, lng) if lat is not None and lng is not None and -90 <= lat <= 90 else None
    try: offset = max(int(a.get("offset", 0)), 0); limit = min(max(int(a.get("limit", 30)), 1), 100)
    except ValueError: return err("offset and limit must be numbers")
    toks = name_tokens(q) if q else []
    if q and not toks: return err("Enter at least part of a hospital name")
    rx = probe_regex(toks) if toks else None
    scope = None if a.get("scope") == "world" else INDIA_AREA          # where a name is looked up when no place is chosen
    status, note, total = "ok", None, None
    if mode == "near" and not rx:
        if not anchor: return err("lat and lng are required")
        items, status = nearest_items(anchor, offset + limit)
    elif mode == "area":
        ot, oid = a.get("osm_type"), a.get("osm_id", "")
        if ot not in ("relation", "way") or not oid.isdigit(): return err("A valid area is required")
        area_id = (3600000000 if ot == "relation" else 2400000000) + int(oid)
        try: box = [float(x) for x in (a.get("bbox") or "").split(",")]
        except ValueError: box = []
        reg = [x for x in registered_items(anchor, toks) if len(box) == 4 and box[0] <= x["lat"] <= box[1] and box[2] <= x["lng"] <= box[3]]
        try: els = osm_area(area_id, rx)
        except Exception: els, status = None, "unavailable"
        if els is not None and rx: els = name_filter(els, toks)
        items = merge(reg, els or [], anchor)
        if els is not None and not items and anchor:
            # the place has no usable map boundary, or nothing inside it matched: fall back to the closest matches
            if rx:
                items, status = named_near(anchor, toks, rx)
                note = "No match was found inside the mapped boundary of this place, so the closest matches are shown instead."
            else:
                items, status = nearest_items(anchor, offset + limit)
                note = "No hospitals are mapped inside this area's boundary, so the nearest hospitals are shown instead."
        total = len(items) if (rx or note is None) else None      # nearest-first fallback lists have no fixed total
    elif mode == "near":                                  # a point + a hospital name: closest matches first
        if not anchor: return err("lat and lng are required")
        items, status = named_near(anchor, toks, rx); total = len(items)
        if items and (items[0]["distance_km"] or 0) >= 30:
            note = "No hospital with this name was found in or close to the selected place. Showing the closest matches elsewhere."
    elif mode == "name":                                  # hospital name only
        if not rx: return err("Enter at least part of a hospital name")
        try: els = name_filter(osm_name(rx, scope), toks)
        except Exception: els, status = [], "unavailable"
        items = merge(registered_items(anchor, toks), els, anchor); total = len(items)
    else: return err("Unknown search mode")
    page = items[offset:offset + limit]
    return jsonify(results=page, total=total, offset=offset, has_more=len(items) > offset + limit, osm=status, note=note,
                   demo_count=sum(1 for x in page if x["demo"]))

@app.post("/api/ayushman/verify")
def ayushman():
    n = "".join(c for c in request.json.get("abha", "") if c.isdigit())
    ok = len(n) in (12, 14)
    return jsonify(eligible=ok, scheme="PM-JAY (Ayushman Bharat)", cover="Rs 5,00,000 per family per year" if ok else None,
                   hospitals=[h.name for h in Hospital.query.filter_by(ayushman=True)] if ok else [],
                   note="Demo verification (format check only). Real integration uses the NHA / ABDM APIs.")

@app.get("/api/stats")
def stats():
    rs = Req.query.all(); days = Counter(r.created[:10] for r in rs)
    return jsonify(total=len(rs), avg_eta=round(sum(r.eta for r in rs) / max(len(rs), 1), 1), types=Counter(r.etype for r in rs),
                   status=Counter(r.status for r in rs), days={k: days[k] for k in sorted(days)[-7:]},
                   hospitals=[{"name": h.name.split(" ")[0], "beds": h.beds, "icu": h.icu} for h in Hospital.query.all()],
                   ambulances=Counter(a.status for a in Ambulance.query.all()), sos=sum(1 for r in rs if r.sos))

# ---------- admin ----------
MODELS = {"ambulances": (Ambulance, ("status", "lat", "lng", "plate", "driver", "phone", "type")),
          "hospitals": (Hospital, ("beds", "icu", "name", "address", "lat", "lng", "phone", "specialties", "facilities")),
          "requests": (Req, ("status",))}

def staff():
    u = me(); return u and u.role in ("admin", "hospital")

INT_F, FLOAT_F = ("beds", "icu"), ("lat", "lng")

def clean(data):
    """Convert form strings to numbers; blank numeric fields are dropped (-> model default)."""
    out = {}
    for k, v in data.items():
        if k in INT_F + FLOAT_F:
            if v in ("", None): continue
            try: out[k] = int(float(v)) if k in INT_F else float(v)
            except (TypeError, ValueError): raise ValueError(f"{k} must be a number")
        else: out[k] = v.strip() if isinstance(v, str) else v
    return out

@app.route("/api/admin/<kind>", methods=["POST"])
def admin_add(kind):
    if not staff() or kind not in ("ambulances", "hospitals"): return err("Not allowed", 403)
    M, allowed = MODELS[kind]
    try: data = clean({k: v for k, v in (request.json or {}).items() if k in allowed})
    except ValueError as e: return err(str(e))
    if kind == "hospitals":
        if not data.get("name"): return err("Hospital name is required")
        data.setdefault("address", ""); data.setdefault("beds", 0); data.setdefault("icu", 0)
        data.setdefault("lat", 17.4065); data.setdefault("lng", 78.4772)
        data.setdefault("specialties", "General"); data.setdefault("facilities", "24x7 ER"); data["is_demo"] = False
        data["blood"] = json.dumps({g: random.randint(2, 20) for g in ["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]})
    else:
        if not data.get("plate"): return err("Plate number is required")
        data.setdefault("lat", 17.4065); data.setdefault("lng", 78.4772); data.setdefault("status", "Available")
    db.session.add(M(**data)); db.session.commit(); return jsonify(ok=True)

@app.route("/api/admin/<kind>/<int:i>", methods=["PATCH", "DELETE"])
def admin_edit(kind, i):
    if not staff() or kind not in MODELS: return err("Not allowed", 403)
    M, allowed = MODELS[kind]; o = db.session.get(M, i)
    if not o: return err("Record not found", 404)
    if request.method == "DELETE":
        if kind == "requests": return err("Requests cannot be deleted", 403)
        db.session.delete(o)
    else:
        try: data = clean({k: v for k, v in (request.json or {}).items() if k in allowed})
        except ValueError as e: return err(str(e))
        if kind == "requests":
            try: apply_status(o, data.get("status", o.status))
            except ValueError as e: return err(str(e))
        else:
            for k, v in data.items(): setattr(o, k, v)
    db.session.commit(); return jsonify(ok=True)

@app.errorhandler(Exception)
def api_error(e):
    from werkzeug.exceptions import HTTPException
    if request.path.startswith("/api/"):
        db.session.rollback()
        code = e.code if isinstance(e, HTTPException) else 500
        return err(e.description if isinstance(e, HTTPException) else "Server error: " + str(e)[:120], code)
    if isinstance(e, HTTPException): return e
    raise e

# ---------- seed ----------
DEMO_HOSPITALS = ("Osmania General Hospital", "Yashoda Hospital", "Apollo Hospital", "NIMS", "Gandhi Hospital", "KIMS Hospital")
def seed():
    db.create_all()          # also creates the new Media table on existing databases
    ensure_columns()         # adds the SOS-analysis columns to an existing req table
    for h in Hospital.query.filter(Hospital.is_demo.is_(None)).all():      # older databases: flag the sample hospitals
        h.is_demo = h.name in DEMO_HOSPITALS
    db.session.commit()
    if User.query.count(): return
    random.seed(7)
    for n, e, p, r in [("Admin", "admin@demo.com", "admin123", "admin"), ("City Hospital Staff", "hospital@demo.com", "hosp123", "hospital"),
                       ("Demo Patient", "patient@demo.com", "demo123", "patient")]:
        db.session.add(User(name=n, email=e, pw=generate_password_hash(p), role=r, phone="9876500000"))
    H = [("Osmania General Hospital", "Afzalgunj", 17.3707, 78.4735, 42, 8, "General,Trauma,Burns,Maternity", "24x7 ER,Trauma Centre,Burns Unit,Blood Bank", 1),
         ("Yashoda Hospital", "Somajiguda", 17.4239, 78.4580, 25, 10, "Cardiology,Neurology,Trauma,General", "24x7 ER,Cath Lab,Stroke Unit,CT/MRI", 1),
         ("Apollo Hospital", "Jubilee Hills", 17.4156, 78.4116, 18, 12, "Cardiology,Pulmonology,Neurology,General", "24x7 ER,ICU,Ventilators,Heart Centre", 0),
         ("NIMS", "Punjagutta", 17.4260, 78.4510, 30, 6, "Neurology,Cardiology,Trauma,General", "24x7 ER,Neuro ICU,Dialysis,Blood Bank", 1),
         ("Gandhi Hospital", "Musheerabad", 17.4340, 78.4990, 55, 9, "General,Pulmonology,Maternity,Trauma", "24x7 ER,Isolation Ward,NICU,Blood Bank", 1),
         ("KIMS Hospital", "Secunderabad", 17.4430, 78.4990, 3, 2, "Cardiology,Trauma,Maternity,General", "24x7 ER,ICU,Cath Lab,Maternity Wing", 0)]
    for i, (n, a, la, ln, b, ic, sp, fa, ay) in enumerate(H):
        db.session.add(Hospital(name=n, address=a + ", Hyderabad", lat=la, lng=ln, beds=b, icu=ic, specialties=sp, facilities=fa,
                                phone=f"040-2300{i}00{i}", ayushman=bool(ay), is_demo=True,
                                blood=json.dumps({g: random.randint(0, 24) for g in ["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]})))
    A = [("TS09 AM 1021", "Ravi Kumar", "ALS", 17.395, 78.480), ("TS09 AM 2214", "Suresh Reddy", "BLS", 17.430, 78.440),
         ("TS10 AM 3345", "Imran Khan", "ALS", 17.410, 78.420), ("TS08 AM 4410", "Lakshmi Devi", "BLS", 17.450, 78.500),
         ("TS09 AM 5521", "Prasad Rao", "BLS", 17.380, 78.450), ("TS11 AM 6602", "Anil Varma", "ALS", 17.420, 78.470)]
    for p, dr, t, la, ln in A:
        db.session.add(Ambulance(plate=p, driver=dr, phone="98480" + str(random.randint(10000, 99999)), type=t, lat=la, lng=ln))
    for _ in range(40):
        t = random.choice(["Cardiac", "Accident", "Accident", "Stroke", "Pregnancy", "Breathing", "Burns", "Other"])
        db.session.add(Req(patient="Sample", age=random.randint(5, 80), phone="9000000000", etype=t, sev=random.randint(2, 5),
                           lat=17.4, lng=78.47, amb_id=random.randint(1, 6), hosp_id=random.randint(1, 6), eta=round(random.uniform(5, 19), 1),
                           km=round(random.uniform(2, 11), 1), status=random.choice(["Completed"] * 6 + ["Cancelled"]),
                           created=(datetime.now() - timedelta(days=random.randint(0, 6), hours=random.randint(0, 20))).strftime("%Y-%m-%d %H:%M"),
                           sos=random.random() < .15, reason="Seed data"))
    db.session.commit()

with app.app_context(): seed()

if __name__ == "__main__": app.run(debug=True)