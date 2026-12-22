const $ = s => document.querySelector(s);
const TILE = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', HYD = [17.4065, 78.4772];
async function api(u, m = 'GET', b) {
  const r = await fetch(u, {method: m, headers: {'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.error || 'Something went wrong'), {status: r.status});
  return j;
}
let ME = null;
async function loadMe() {
  try { ME = await api('/api/me'); } catch { ME = null; }
  $('#authlinks').innerHTML = ME
    ? `<a href="${ME.role === 'patient' ? '/dashboard' : '/admin'}">${ME.name.split(' ')[0]}</a><a href="/logout">Logout</a>`
    : '<a class="btn-sm" href="/auth">Login</a>';
  return ME;
}
function getLoc() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error('Location is not supported by this browser. Select your pickup point on the map.'));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      p => resolve([p.coords.latitude, p.coords.longitude]),
      e => reject(new Error(e.code === 1
        ? 'Location permission was denied. Allow location access or select your pickup point on the map.'
        : 'Could not get your location. Allow location access or select your pickup point on the map.')),
      {enableHighAccuracy: true, timeout: 10000, maximumAge: 0}
    );
  });
}
function modal(html) { $('#mbox').innerHTML = html + '<button class="btn navy" onclick="closeModal()">Close</button>'; $('#modal').classList.add('show'); }
function closeModal() { $('#modal').classList.remove('show'); }
const resHTML = r => `<h3>Ambulance dispatched</h3><p><b>${r.amb.plate}</b> (${r.amb.type}) &middot; Driver ${r.amb.driver} &middot; Call ${r.amb.phone}</p>
<p>Arrives in <b>${r.eta} min</b> (${r.km} km). Destination: <b>${r.hosp.name}</b></p><p class="ai">${r.reason}</p>
<a class="btn" href="/track?id=${r.id}">Track live</a>`;
$('#burger').onclick = () => $('#menu').classList.toggle('open');
 
/* SOS: the ambulance is dispatched immediately. The "Emergency Confirmation" panel, emergency-contact status and
   optional photos come AFTER dispatch (sosFollowup in sos_followup.js) and never delay or cancel the ambulance. */
$('#sos').onclick = async () => {
  modal('<p>Finding your location and the best ambulance...</p>');
  try {
    const [lat, lng] = await getLoc();
    const r = await api('/api/sos', 'POST', {lat, lng});
    localStorage.lastReq = r.id; modal(resHTML(r));
    if (typeof sosFollowup === 'function') sosFollowup(r);
  } catch (e) { modal(`<h3>Could not dispatch</h3><p>${e.message}</p><p>If this is an emergency, call 108.</p>`); }
};
loadMe();
 
