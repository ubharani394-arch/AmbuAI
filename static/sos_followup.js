/* SOS follow-up (put in static/sos_followup.js).
   The ambulance is dispatched FIRST. Everything here happens after that and can be ignored:
   it never delays, holds or cancels the ambulance.

   sosFollowup(r) - "Emergency Confirmation" panel, emergency-contact status and optional photos/video. */

function sosFollowup(r){
  var old=document.getElementById('sos-follow'); if(old) old.remove();
  var box=document.createElement('div'); box.id='sos-follow';
  box.setAttribute('role','dialog'); box.setAttribute('aria-label','Emergency confirmation');
  box.style.cssText='position:fixed;left:50%;bottom:1rem;transform:translateX(-50%);width:380px;max-width:94vw;max-height:85vh;overflow:auto;background:#fff;color:#111;border-radius:12px;padding:1rem;box-shadow:0 6px 24px rgba(0,0,0,.35);z-index:9999;font-size:.95rem';
  function esc(t){return String(t==null?'':t).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
  var amb=(r&&r.amb)||{}, eta=(r&&r.eta)!=null?r.eta:'?';
  box.innerHTML=
    '<div style="display:flex;justify-content:space-between;align-items:start;gap:.5rem"><b style="font-size:1.1rem"><span aria-hidden="true">&#128680;</span> Emergency Confirmation</b><button type="button" class="x" aria-label="Close" style="border:0;background:none;font-size:1.3rem;cursor:pointer">&times;</button></div>'+
    '<p style="margin:.3rem 0;font-size:.9rem;color:#444">Ambulance '+(amb.plate?esc(amb.plate)+' ':'')+'is on its way, ETA about '+esc(eta)+' min. Keep your phone on.</p>'+
    '<div class="q"><p style="margin:.7rem 0 .2rem;font-size:1.05rem"><b>Are you facing a real emergency?</b></p>'+
    '<p style="margin:0 0 .6rem;font-size:.9rem;color:#555">Please confirm so emergency staff can assist you.</p>'+
    '<div style="background:#f3f4f6;border-radius:10px;padding:.7rem;display:flex;flex-direction:column;align-items:flex-start;gap:.5rem">'+
    '<button type="button" class="yes" style="padding:.45rem 1rem;border:1px solid #86efac;border-radius:999px;background:#dcfce7;color:#166534;font-weight:600;cursor:pointer">Confirm Emergency</button>'+
    '<button type="button" class="no" style="padding:.45rem 1rem;border:0;border-radius:999px;background:#e5e7eb;color:#374151;cursor:pointer">Cancel Request</button></div>'+
    '<p style="margin:.5rem 0 0;font-size:.8rem;color:#666">Cancelling does not dismiss an alert that has already been sent. Hospital staff will confirm with you by phone before the ambulance stands down.</p></div>'+
    '<p class="cmsg" style="margin:.5rem 0;font-size:.9rem"></p>'+
    '<p class="emsg" style="margin:.4rem 0;font-size:.85rem;color:#444">Notifying your emergency contact...</p>'+
    '<hr style="margin:.7rem 0;border:0;border-top:1px solid #ddd">'+
    '<p style="margin:.2rem 0"><b>Add photos or a video of the scene</b> <span style="font-size:.85rem;color:#555">(optional)</span></p>'+
    '<input class="files" type="file" accept="image/*,video/*" multiple>'+
    '<p class="mmsg" style="margin:.4rem 0;font-size:.85rem"></p>'+
    '<button type="button" class="send" style="padding:.45rem .8rem;border:0;border-radius:8px;background:#0b3b6f;color:#fff;cursor:pointer">Send files</button>';
  document.body.appendChild(box);

  var cmsg=box.querySelector('.cmsg'), mmsg=box.querySelector('.mmsg'), emsg=box.querySelector('.emsg');
  box.querySelector('.x').onclick=function(){box.remove()};

  /* emergency contact status (filled in by the server a moment after dispatch) */
  var tries=0;
  (function poll(){
    fetch('/api/request/'+r.id,{credentials:'same-origin'}).then(function(res){return res.json()}).then(function(j){
      var n=j&&j.contact_note;
      if(n){
        emsg.textContent = n.indexOf('No emergency contact')===0
          ? 'No emergency contact on file. Add one in your dashboard profile so we can alert them next time.'
          : n.indexOf('SMS sent')>-1 ? 'Your emergency contact has been notified.'
          : n.indexOf('demo mode')>-1 ? 'Emergency contact alert recorded ('+n+').'
          : 'Emergency contact: '+n;
      } else if(++tries<6) setTimeout(poll,1500); else emsg.textContent='';
    }).catch(function(){emsg.textContent=''});
  })();

  function answer(yes){
    cmsg.textContent='Sending...';
    fetch('/api/request/'+r.id+'/confirm',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirmed:yes})})
      .then(function(res){if(!res.ok)throw new Error();
        box.querySelector('.q').style.display='none';
        cmsg.textContent=yes
          ?'Thank you. Staff and the crew know this is a real emergency.'
          :'Request noted as cancelled. The ambulance stays on its way until hospital staff confirm with you by phone that it can stand down. If you still need help, call 108.';})
      .catch(function(){cmsg.textContent='Could not send your answer. The ambulance is still on its way.'});
  }
  box.querySelector('.yes').onclick=function(){answer(true)};
  box.querySelector('.no').onclick=function(){answer(false)};

  box.querySelector('.send').onclick=function(){
    var fs=Array.prototype.slice.call(box.querySelector('.files').files);
    if(!fs.length){mmsg.textContent='Choose a file first.';return}
    if(fs.length>5||fs.some(function(f){return f.size>25*1024*1024})){mmsg.textContent='Up to 5 files, 25 MB each.';return}
    var fd=new FormData(); fs.forEach(function(f){fd.append('media',f)});
    mmsg.textContent='Uploading...';
    fetch('/api/request/'+r.id+'/media',{method:'POST',body:fd,credentials:'same-origin'})
      .then(function(res){return res.json().catch(function(){return {}}).then(function(j){
        if(!res.ok) throw new Error(j.error||'Upload failed'); mmsg.textContent='Sent to the crew.';})})
      .catch(function(e){mmsg.textContent=e.message});
  };
}
