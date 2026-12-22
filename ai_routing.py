"""AI-based dispatch: scores ambulances and hospitals using distance, time-of-day
traffic, emergency severity, specialty match and bed/ICU availability."""
import math
from datetime import datetime

SPEC = {"Cardiac": "Cardiology", "Accident": "Trauma", "Stroke": "Neurology",
        "Pregnancy": "Maternity", "Breathing": "Pulmonology", "Burns": "Burns", "Other": "General"}
BASE_SEV = {"Cardiac": 4, "Accident": 4, "Stroke": 5, "Pregnancy": 3, "Breathing": 4, "Burns": 4, "Other": 2}

def haversine(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))

def traffic_factor(hour=None):
    h = datetime.now().hour if hour is None else hour
    if 8 <= h <= 10 or 17 <= h <= 20: return 0.55, "peak-hour traffic"
    if h >= 23 or h <= 5: return 0.9, "light night traffic"
    return 0.75, "moderate traffic"

def recommend(lat, lng, etype, severity, ambulances, hospitals, hour=None):
    sev = max(int(severity), BASE_SEV.get(etype, 2))
    f, tlabel = traffic_factor(hour)
    speed = 50 * f  # average km/h
    cands = []
    for a in ambulances:
        if a["status"] != "Available": continue
        km = haversine(lat, lng, a["lat"], a["lng"]) * 1.3  # road-distance factor
        eta = km / speed * 60 + (4 if sev >= 4 and a["type"] != "ALS" else 0)  # critical cases prefer ALS
        cands.append((eta, km, a))
    if not cands: return None
    eta, km, amb = min(cands, key=lambda t: (t[1], t[0]))
    spec = SPEC.get(etype, "General")
    best = None
    for h in hospitals:
        k = haversine(lat, lng, h["lat"], h["lng"]) * 1.3
        score = k / speed * 60
        match = spec in h["specialties"].split(",")
        score += 0 if match else 12
        if h["beds"] <= 0: score += 30
        elif h["beds"] < 5: score += 4
        if sev >= 4 and h["icu"] <= 0: score += 10
        if best is None or score < best[0]: best = (score, k, h, match)
    _, hk, hosp, match = best
    reason = (f"Chose {amb['plate']} ({amb['type']}) as the nearest available unit, {km:.1f} km away, "
              f"with {tlabel}. Severity {sev}/5. {hosp['name']} selected: "
              f"{'has ' + spec + ' care' if match else 'nearest general ER'}, {hosp['beds']} beds and {hosp['icu']} ICU free.")
    return dict(amb_id=amb["id"], hosp_id=hosp["id"], eta=round(eta, 1), km=round(km, 1),
                severity=sev, reason=reason)
