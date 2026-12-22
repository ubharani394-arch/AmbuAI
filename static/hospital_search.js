/* Hospital search by location (put in static/hospital_search.js).
   Mounts itself on the /hospitals page, under the page heading (or into <div id="loc-search"> if the page has one).
   - Two search boxes that work alone or together: Location (city, town, district, state, PIN code) and Hospital name
       location only  -> every hospital in that place (no distance limit)
       name only      -> that hospital across India (or all available locations when "Search Across India" is off)
       both           -> that hospital in that place, e.g. "Rayachoty" + "KGN Hospital"
   - "Search Across India": restricts place search to India, adds a state browser, and limits name-only search to India
   - GPS is optional: "Use my GPS location" lists the hospitals nearest to you, nearest first
   - Data: AmbuAI-registered hospitals + OpenStreetMap. Nothing is invented: beds only for registered hospitals,
     sample data is labelled "Demo data". */
(function () {
  if (location.pathname !== '/hospitals') return;

  function esc(t) { return String(t == null ? '' : t).replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); }
  function $(s) { return host.querySelector(s); }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } }
  var STATES = ['Andhra Pradesh', 'Arunachal Pradesh', 'Assam', 'Bihar', 'Chhattisgarh', 'Goa', 'Gujarat', 'Haryana', 'Himachal Pradesh', 'Jharkhand', 'Karnataka', 'Kerala', 'Madhya Pradesh', 'Maharashtra', 'Manipur', 'Meghalaya', 'Mizoram', 'Nagaland', 'Odisha', 'Punjab', 'Rajasthan', 'Sikkim', 'Tamil Nadu', 'Telangana', 'Tripura', 'Uttar Pradesh', 'Uttarakhand', 'West Bengal',
    'Andaman and Nicobar Islands', 'Chandigarh', 'Dadra and Nagar Haveli and Daman and Diu', 'Delhi', 'Jammu and Kashmir', 'Ladakh', 'Lakshadweep', 'Puducherry'];

  var host = document.getElementById('loc-search');
  if (!host) {
    host = document.createElement('div'); host.id = 'loc-search';
    var h1 = document.querySelector('main h1'), main = document.querySelector('main') || document.body;
    if (h1 && h1.parentNode) h1.parentNode.insertBefore(host, h1.nextSibling); else main.insertBefore(host, main.firstChild);
  }

  host.innerHTML =
    '<style>' +
    '#loc-search{margin:1rem 0 1.5rem}' +
    '#loc-search .ls-row{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.5rem 0}' +
    '#loc-search input[type=search]{flex:1 1 220px;min-width:0;padding:.6rem .7rem;font:inherit;border:1px solid rgba(128,128,128,.5);border-radius:8px;background:transparent;color:inherit}' +
    '#loc-search select{font:inherit;padding:.35rem .5rem;max-width:100%}' +
    '#loc-search #ls-map{height:340px;margin:.75rem 0;border-radius:10px}' +
    '#loc-search .ls-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:1rem;margin-top:.75rem}' +
    '#loc-search .ls-item h4{margin:0;font-size:1.05rem;overflow-wrap:anywhere}' +
    '#loc-search .ls-top{display:flex;justify-content:space-between;gap:.5rem;align-items:flex-start}' +
    '#loc-search .ls-dist{white-space:nowrap;font-weight:700}' +
    '#loc-search .ls-item p{margin:.35rem 0;overflow-wrap:anywhere}' +
    '#loc-search .ls-act{display:flex;flex-wrap:wrap;gap:.5rem;margin-top:.6rem}' +
    '#loc-search .ls-pick button{display:block;width:100%;text-align:left;margin:.3rem 0;padding:.55rem .7rem;font:inherit;border:1px solid rgba(128,128,128,.4);border-radius:8px;background:transparent;color:inherit;cursor:pointer}' +
    '#loc-search .ls-india{display:inline-flex;align-items:center;gap:.4rem;font-weight:600}' +
    '@media (max-width:600px){#loc-search #ls-map{height:260px}#loc-search .ls-row .btn{flex:1 1 auto}}' +
    '</style>' +
    '<section class="card" aria-label="Find hospitals by location">' +
    '<h3 style="margin-top:0">Find hospitals</h3>' +
    '<p id="ls-cur" aria-live="polite" style="margin:.25rem 0">Search by location, by hospital name, or both. You can also use your GPS location.</p>' +
    '<div class="ls-row"><button type="button" class="btn navy" id="ls-change">Change location</button>' +
    '<button type="button" class="btn navy" id="ls-gps">Use my GPS location</button>' +
    '<label class="ls-india"><input type="checkbox" id="ls-india"> Search Across India</label></div>' +
    '<div id="ls-statewrap" class="ls-row hide"><label>Browse by state <select id="ls-state"><option value="">Select a state or union territory</option>' +
    STATES.map(function (s) { return '<option>' + esc(s) + '</option>'; }).join('') + '</select></label></div>' +
    '<div id="ls-formwrap">' +
    '<form id="ls-form" class="ls-row" role="search"><input id="ls-q" type="search" placeholder="Location: city, town, district, state or PIN code" autocomplete="off" aria-label="Location: city, town, district, state or PIN code">' +
    '<input id="ls-name" type="search" placeholder="Hospital name, e.g. KGN Hospital" autocomplete="off" aria-label="Hospital name">' +
    '<button class="btn">Search</button></form>' +
    '<p id="ls-hint" class="mute" style="font-size:.85rem;margin:.2rem 0"></p>' +
    '<div id="ls-pick" class="ls-pick" aria-live="polite"></div></div>' +
    '<p id="ls-msg" class="mute" aria-live="polite" style="margin:.4rem 0"></p>' +
    '<div id="ls-map" class="map" role="region" aria-label="Map of hospitals"></div>' +
    '<div id="ls-sum" aria-live="polite"></div>' +
    '<div id="ls-list" class="ls-grid"></div>' +
    '<div style="text-align:center;margin-top:1rem"><button type="button" class="btn navy hide" id="ls-more">Show more hospitals</button></div>' +
    '<p class="mute" style="font-size:.8rem;margin:.75rem 0 0">Locations and hospital listings: &copy; OpenStreetMap contributors. Bed numbers are shown only for hospitals registered with AmbuAI. OpenStreetMap may not list every hospital. In an emergency call 108.</p>' +
    '</section>';

  var sel = null, ref = null, items = [], offset = 0, hasMore = false, total = null, note = '', osm = 'ok', seq = 0, map = null, layer = null;

  /* ---------- map ---------- */
  if (typeof L !== 'undefined') {
    map = L.map('ls-map').setView([22.5, 79], 4);
    L.tileLayer(typeof TILE !== 'undefined' ? TILE : 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {attribution: '&copy; OpenStreetMap'}).addTo(map);
    layer = L.layerGroup().addTo(map);
  } else { $('#ls-map').classList.add('hide'); }

  /* ---------- helpers ---------- */
  function msg(t) { $('#ls-msg').textContent = t || ''; }
  function api(url) {
    return fetch(url, {credentials: 'same-origin'}).then(async function (r) {
      var data = await r.json().catch(function () { return {}; });
      if (!r.ok) throw new Error(data.error || 'Server error: ' + r.status);
      return data;
    });
  }
  function showForm(show) { $('#ls-formwrap').classList.toggle('hide', !show); if (show) $('#ls-q').focus(); }
  function india() { return $('#ls-india').checked; }
  function syncIndia() {
    var on = india();
    $('#ls-statewrap').classList.toggle('hide', !on);
    $('#ls-hint').textContent = 'Use either box, or both: a location and a hospital name together find that hospital in that place. A hospital name alone is searched ' + (on ? 'across India.' : 'in all available locations.');
    store('ls_india', on ? '1' : '0');
  }
  function shortName(n) { return n.split(',').slice(0, 3).join(',').trim(); }
  function scopeText(sc) { return sc === 'world' ? 'in all available locations' : 'across India'; }
  function nameBit(s) { return s.nameQ ? ' matching <b>&ldquo;' + esc(s.nameQ) + '&rdquo;</b>' : ''; }
  function showCur() {
    if (!sel) return;
    var what = sel.kind === 'name' ? 'Hospitals matching <b>&ldquo;' + esc(sel.q) + '&rdquo;</b> ' + scopeText(sel.scope)
             : sel.kind === 'area' ? 'Hospitals' + nameBit(sel) + ' in <b>' + esc(sel.label) + '</b>'
             : 'Hospitals' + nameBit(sel) + ' nearest to <b>' + esc(sel.label) + '</b>';
    var tag = sel.source === 'gps' ? 'Your GPS location' : sel.kind === 'name' ? 'Hospital name search' : 'Selected manually';
    $('#ls-cur').innerHTML = what + ' <span class="tag">' + tag + '</span>';
  }

  /* ---------- choose what to show ---------- */
  function select(s, remember) {
    sel = s; showCur(); showForm(false); $('#ls-pick').innerHTML = ''; msg('');
    if (remember && s.source !== 'gps') store('ls_sel', JSON.stringify({sel: s, ref: ref}));
    load(true);
  }

  function scope() { return india() ? 'india' : 'world'; }
  function choosePlace(p, nameQ) {
    ref = {lat: p.lat, lng: p.lng};
    select({kind: p.area ? 'area' : 'near', lat: p.lat, lng: p.lng, label: shortName(p.name), osm_type: p.osm_type, osm_id: p.osm_id, bbox: p.bbox,
            nameQ: nameQ || '', scope: scope(), source: 'manual'}, true);
  }

  function useGPS(userAction) {
    if (!navigator.geolocation) { if (userAction) { showForm(true); msg('Your browser cannot share a location. Search for a place instead.'); } return; }
    msg(userAction ? 'Detecting your location...' : '');
    navigator.geolocation.getCurrentPosition(function (p) {
      var lat = p.coords.latitude, lng = p.coords.longitude;
      ref = {lat: lat, lng: lng};
      select({kind: 'near', lat: lat, lng: lng, label: 'your current location', nameQ: $('#ls-name').value.trim(), scope: scope(), source: 'gps'}, false);
      api('/api/geo/reverse?lat=' + lat + '&lng=' + lng).then(function (j) {
        if (j.label && sel && sel.source === 'gps' && sel.lat === lat) { sel.label = j.label; showCur(); }
      }).catch(function () {});
    }, function (err) {
      showForm(true);
      msg(err && err.code === 1
        ? 'Location access is blocked. Search for a place instead, or allow location in your browser settings and try again.'
        : 'Could not detect your location. Search for a place instead.');
    }, {timeout: 10000, maximumAge: 300000});
  }

  /* ---------- search: location, hospital name, or both ---------- */
  $('#ls-form').onsubmit = function (e) {
    e.preventDefault();
    var loc = $('#ls-q').value.trim(), nm = $('#ls-name').value.trim();
    if (!loc && !nm) return msg('Enter a location, a hospital name, or both.');
    $('#ls-pick').innerHTML = '';
    if (!loc) return select({kind: 'name', q: nm, scope: scope(), source: 'manual'}, true);          // hospital name only
    msg('Searching...');
    api('/api/geo/search?q=' + encodeURIComponent(loc) + (india() ? '&country=in' : '')).then(function (places) {
      msg('');
      if (!places.length) {
        if (!nm) return msg('No matching place found. Try a nearby city, a district name or a PIN code.');
        msg('No place found for \u201c' + loc + '\u201d.'); return chooser([], nm);
      }
      if (places.length === 1) return choosePlace(places[0], nm);
      chooser(places, nm);
    }).catch(function (er) { msg(er.message || 'Search failed. Check your connection and try again.'); });
  };

  function chooser(places, nm) {
    var box = $('#ls-pick'); box.innerHTML = '<p class="mute" style="margin:.3rem 0">Select one:</p>';
    function add(label, fn) { var b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.onclick = fn; box.appendChild(b); }
    places.forEach(function (p) {
      add((nm ? '\u201c' + nm + '\u201d in ' : p.area ? 'All hospitals in ' : 'Hospitals nearest to ') + p.name, function () { choosePlace(p, nm); });
    });
    if (nm) add('Search \u201c' + nm + '\u201d without a location (' + scopeText(scope()) + ')', function () { select({kind: 'name', q: nm, scope: scope(), source: 'manual'}, true); });
  }

  $('#ls-state').onchange = function () {
    var st = this.value; this.value = ''; if (!st) return;
    msg('Searching...');
    api('/api/geo/search?q=' + encodeURIComponent(st) + '&country=in&featuretype=state').then(function (places) {
      msg(''); if (!places.length) return msg('Could not find that state. Try typing it in the search box.');
      choosePlace(places[0], $('#ls-name').value.trim());
    }).catch(function (er) { msg(er.message || 'Search failed. Try again.'); });
  };

  $('#ls-change').onclick = function () { showForm($('#ls-formwrap').classList.contains('hide')); };
  $('#ls-gps').onclick = function () { useGPS(true); };
  $('#ls-india').onchange = syncIndia;
  $('#ls-more').onclick = function () { load(false); };

  /* ---------- load + render hospitals ---------- */
  function load(first) {
    var my = ++seq;
    if (first) { items = []; offset = 0; hasMore = false; total = null; note = ''; $('#ls-sum').textContent = ''; $('#ls-more').classList.add('hide');
      $('#ls-list').innerHTML = '<p class="mute">Searching hospitals' + (sel.kind === 'area' ? ' (large areas can take a little while)' : '') + '...</p>'; }
    var u = '/api/hospitals/search?mode=' + sel.kind + '&offset=' + offset + '&limit=30';
    if (sel.kind === 'near') u += '&lat=' + sel.lat + '&lng=' + sel.lng;
    else if (sel.kind === 'area') u += '&osm_type=' + sel.osm_type + '&osm_id=' + sel.osm_id + '&lat=' + sel.lat + '&lng=' + sel.lng + (sel.bbox ? '&bbox=' + sel.bbox.join(',') : '');
    else if (ref) u += '&lat=' + ref.lat + '&lng=' + ref.lng;
    var qn = sel.kind === 'name' ? sel.q : sel.nameQ;
    if (qn) u += '&q=' + encodeURIComponent(qn);
    if (sel.kind === 'name' || (sel.kind === 'near' && qn)) u += '&scope=' + (sel.scope || scope());
    $('#ls-more').disabled = true;
    api(u).then(function (d) {
      if (my !== seq) return;
      items = items.concat(d.results || []); offset = items.length; hasMore = !!d.has_more; total = d.total; note = d.note || note; osm = d.osm;
      render(first);
    }).catch(function (err) {
  if (my !== seq) return;

  console.error('Hospital API error:', err);

  $('#ls-more').disabled = false;

  if (first) {
    $('#ls-list').innerHTML =
      '<p class="toast">Hospital search failed. Please try again.</p>';
  } else {
    msg('Could not load more hospitals: ' + err.message);
  }
});
  }

  function anchorPt() { return sel.kind === 'name' ? ref : {lat: sel.lat, lng: sel.lng}; }

  function mapLink(h) {
    var a = anchorPt();
    return a ? 'https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=' + a.lat + '%2C' + a.lng + '%3B' + h.lat + '%2C' + h.lng
             : 'https://www.openstreetmap.org/?mlat=' + h.lat + '&mlon=' + h.lng + '#map=17/' + h.lat + '/' + h.lng;
  }

  function card(h, i) {
    var badge = h.source === 'osm' ? '<span class="tag">OpenStreetMap listing</span>'
              : h.demo ? '<span class="tag red">Demo data</span>' : '<span class="tag ok">Registered with AmbuAI</span>';
    var beds;
    if (h.source === 'registered') {
      beds = 'Beds available: <b>' + esc(h.beds_available) + '</b> &middot; ICU: <b>' + esc(h.icu_available) + '</b>' + (h.demo ? ' <em>(sample numbers, not real)</em>' : '');
    } else {
      beds = 'Bed availability: <b>not available</b>' + (h.beds_capacity ? '<br><span class="mute">Listed capacity: ' + esc(h.beds_capacity) + ' beds (OpenStreetMap, not live availability)</span>' : '');
    }
    var fac = (h.facilities || []).concat(h.specialties && h.specialties.length ? ['Specialties: ' + h.specialties.join(', ')] : []);
    var tel = h.phone ? '<a href="tel:' + esc(String(h.phone).split(/[;,]/)[0].replace(/[^\d+]/g, '')) + '">' + esc(h.phone) + '</a>' : 'Not available';
    var web = h.website && /^https?:\/\//i.test(h.website) ? '<a class="btn navy" href="' + esc(h.website) + '" target="_blank" rel="noopener noreferrer">Website</a>' : '';
    return '<article class="card ls-item" data-i="' + i + '" tabindex="0">' +
      '<div class="ls-top"><h4>' + esc(h.name) + '</h4>' + (h.distance_km != null ? '<span class="ls-dist">' + esc(h.distance_km) + ' km</span>' : '') + '</div>' +
      '<p>' + badge + '</p>' +
      '<p>' + (h.address ? esc(h.address) : '<span class="mute">Address not available</span>') + '</p>' +
      '<p>' + beds + '</p>' +
      '<p>Emergency / facilities: ' + (fac.length ? esc(fac.join(' \u00b7 ')) : '<span class="mute">Not listed</span>') + '</p>' +
      (h.hours ? '<p>Hours: ' + esc(h.hours) + '</p>' : '') +
      '<p>Contact: ' + tel + '</p>' +
      '<div class="ls-act"><button type="button" class="btn navy ls-showmap">Show on map</button><a class="btn" href="' + esc(mapLink(h)) + '" target="_blank" rel="noopener noreferrer">' + (anchorPt() ? 'Directions' : 'View on map') + '</a>' + web + '</div></article>';
  }

  function render(first) {
    var list = $('#ls-list'), sum = '';
    $('#ls-more').disabled = false;
    if (osm === 'unavailable') sum += '<p class="toast">Live OpenStreetMap data is temporarily unavailable, so some hospitals may be missing. Showing hospitals registered with AmbuAI. Please try again shortly.</p>';
    if (note) sum += '<p class="mute" style="margin:.3rem 0">' + esc(note) + '</p>';
    if (!items.length) {
      list.innerHTML = ''; $('#ls-more').classList.add('hide');
      var nq = sel.kind === 'name' ? sel.q : sel.nameQ, widen = '';
      var down = osm === 'unavailable';
      var none = down ? 'Could not reach OpenStreetMap just now, so we cannot tell whether this hospital exists. Please try again in a moment.' : sel.kind === 'name' ? 'No hospital matching &ldquo;' + esc(sel.q) + '&rdquo; was found ' + scopeText(sel.scope) + '. Check the spelling, try fewer words, or add a location.'
               : nq ? 'No hospital matching &ldquo;' + esc(nq) + '&rdquo; was found ' + (sel.kind === 'area' ? 'in ' : 'near ') + esc(sel.label) + '.'
               : 'No hospitals found for ' + esc(sel.label) + '. Try another location, or turn on Search Across India.';
      if (down) widen = '<button type="button" class="btn navy" id="ls-retry">Try again</button>';
      else if (nq && sel.kind !== 'name') widen = '<button type="button" class="btn navy" id="ls-widen">Search &ldquo;' + esc(nq) + '&rdquo; ' + scopeText(scope()) + '</button>';
      $('#ls-sum').innerHTML = sum + '<div class="card"><p style="margin:.2rem 0"><b>' + none + '</b></p>' +
        '<p class="mute" style="margin:.2rem 0">OpenStreetMap may not list every hospital. If this is an emergency, call 108.</p>' + widen + '</div>';
      var rt = $('#ls-retry'); if (rt) rt.onclick = function () { load(true); };
      var w = $('#ls-widen'); if (w) w.onclick = function () { select({kind: 'name', q: nq, scope: scope(), source: 'manual'}, true); };
      if (map) { layer.clearLayers(); if (sel.kind !== 'name') { pin(); map.setView([sel.lat, sel.lng], 10); } }
      return;
    }
    var shown = items.length, of = total != null ? ' of <b>' + total + '</b>' : '', plural = (total != null ? total : shown) > 1 ? 's' : '';
    var tail = sel.kind === 'name' ? ' matching &ldquo;' + esc(sel.q) + '&rdquo; ' + scopeText(sel.scope) + (ref ? ', nearest first.' : '.')
             : sel.kind === 'area' ? nameBit(sel).replace(/<\/?b>/g, '') + ' in ' + esc(sel.label) + (sel.nameQ ? '.' : ', nearest the centre first.')
             : nameBit(sel).replace(/<\/?b>/g, '') + ', nearest to ' + esc(sel.label) + ' first.';
    sum += '<p style="margin:.3rem 0">Showing <b>' + shown + '</b>' + of + ' hospital' + plural + tail + '</p>';
    if (items.some(function (h) { return h.demo; })) sum += '<p class="mute" style="margin:.3rem 0">Hospitals tagged <b>Demo data</b> are sample entries for demonstration. Their bed numbers are not real.</p>';
    $('#ls-sum').innerHTML = sum;
    list.innerHTML = items.map(card).join('');
    $('#ls-more').classList.toggle('hide', !hasMore);
    if (map) {
      layer.clearLayers(); var pts = [], marks = [];
      if (sel.kind !== 'name') { pin(); pts.push([sel.lat, sel.lng]); }
      items.forEach(function (h, i) {
        marks[i] = L.marker([h.lat, h.lng]).addTo(layer).bindPopup('<b>' + esc(h.name) + '</b>' + (h.distance_km != null ? '<br>' + esc(h.distance_km) + ' km' : ''));
        pts.push([h.lat, h.lng]);
      });
      if (first) map.fitBounds(pts, {padding: [30, 30], maxZoom: 15});
      list.onclick = function (e) {
        var btn = e.target.closest('.ls-showmap');
        if (!btn && e.target.closest('a,button')) return;
        var c = e.target.closest('.ls-item'); if (!c) return;
        var m = marks[+c.getAttribute('data-i')]; if (!m) return;
        map.setView(m.getLatLng(), 15); m.openPopup();
        if (btn) $('#ls-map').scrollIntoView({behavior: 'smooth', block: 'center'});
      };
    }
  }

  function pin() { L.circleMarker([sel.lat, sel.lng], {radius: 8, weight: 2, fillOpacity: .8}).addTo(layer).bindPopup(sel.kind === 'area' ? 'Centre of ' + esc(sel.label) : 'Selected location'); }

  /* ---------- start ---------- */
  $('#ls-india').checked = store('ls_india') !== '0'; syncIndia();   // AmbuAI serves India, so this is on until the visitor turns it off
  function restore() {
    try { var s = JSON.parse(store('ls_sel') || 'null'); if (s && s.sel) { ref = s.ref; select(s.sel, false); return true; } } catch (e) {}
    return false;
  }
  if (navigator.permissions && navigator.permissions.query && navigator.geolocation) {
    // GPS is optional: use it automatically only if the visitor has already allowed location access; never prompt on load
    navigator.permissions.query({name: 'geolocation'}).then(function (p) { if (p.state === 'granted') useGPS(false); else restore(); }).catch(restore);
  } else restore();
})();