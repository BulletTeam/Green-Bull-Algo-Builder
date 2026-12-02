"""Small separate HTTPS identity/admin UI. No trading routes, no external scripts."""
from starlette.responses import HTMLResponse,Response
from starlette.routing import Route

HTML="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Green Bull Private Desk</title><link rel="stylesheet" href="/desk.css"><script src="/desk.js" defer></script>
<main><h1>Green Bull Private Desk</h1><p>Development workspace · Live order routing disabled</p><p id="message" role="status"></p>
<section id="auth"><h2>Sign in / Invite-only registration</h2><form id="login"><label>Username<input name="username" required autocomplete="username"></label><label>Password<input type="password" name="password" required autocomplete="current-password"></label><button>Sign in</button></form>
<form id="signup"><label>Username<input name="username" required></label><label>New password<input type="password" name="password" minlength="12" required autocomplete="new-password"></label><label>Invitation<input name="invite" required autocomplete="off"></label><button>Register</button></form></section>
<section id="workspace" hidden><h2 id="principal"></h2><button id="logout">Sign out</button><button id="logoutAll">Sign out all sessions</button><h3>Private legacy imports (read-only)</h3><div id="imports"></div><h3>Private history archive (never live)</h3><div id="history"></div></section>
<section id="admin" hidden><h2>Super Admin · Account Management</h2><form id="invite"><label>Username<input name="username" required></label><label>Role<select name="role"><option>trader</option><option>researcher</option><option>team_lead</option></select></label><button>Create invitation</button></form><output id="inviteResult"></output><h3>Users</h3><div id="users"></div><button id="next" hidden>Next page</button></section>
</main></html>"""
CSS="""*{box-sizing:border-box}body{margin:0;background:#0a1710;color:#e7f4ea;font:16px system-ui,sans-serif}main{max-width:780px;margin:auto;padding:24px}section{background:#13271b;border:1px solid #34513d;border-radius:14px;padding:18px;margin:16px 0}label{display:block;margin:12px 0}input,select,button{font:inherit;padding:10px;border:1px solid #64816c;border-radius:8px}input,select{width:100%;background:#0a1710;color:white}button{background:#91e5a9;color:#102418;margin:6px 8px 6px 0;cursor:pointer}button:disabled{opacity:.5}output{overflow-wrap:anywhere}article{border-top:1px solid #34513d;padding:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}[hidden]{display:none!important}"""
JS="""'use strict';
const $=id=>document.getElementById(id);
let cursor=null;
async function api(path,body){
 const r=await fetch(path,{cache:'no-store',credentials:'same-origin',...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
 const j=await r.json();if(!r.ok)throw Error(j.error||'Request failed');return j;
}
function msg(t){$('message').textContent=t;}
function clear(){ $('auth').hidden=false;$('workspace').hidden=true;$('admin').hidden=true;$('users').replaceChildren();$('imports').replaceChildren();$('history').replaceChildren();$('inviteResult').textContent='';$('principal').textContent='';$('next').hidden=true;cursor=null; }
function node(tag,text){const e=document.createElement(tag);e.textContent=text;return e;}
async function users(after=''){
 const r=await api('/api/admin/users?after='+encodeURIComponent(after));$('users').replaceChildren();
 for(const u of r.items){const row=node('article',u.username+' · '+u.role+' · '+(u.active?'Active':'Inactive'));if(u.role!=='owner'){const btn=node('button',u.active?'Deactivate':'Reactivate');btn.onclick=async()=>{if(!confirm(btn.textContent+' '+u.username+'?'))return;btn.disabled=true;try{await api('/api/admin/'+(u.active?'deactivate':'reactivate'),{username:u.username});await users(after);}catch(e){msg(e.message);}finally{btn.disabled=false;}};row.append(btn);}$('users').append(row);}
 cursor=r.next;$('next').hidden=!cursor;
}
async function refresh(){
 clear();let me;try{me=await api('/api/auth/me');}catch(e){if(e.message!=='authentication_required')msg(e.message);return;}
 $('auth').hidden=true;$('workspace').hidden=false;$('principal').textContent=me.username+' · '+me.role;
 try{const r=await api('/api/workspace/imports');$('imports').replaceChildren();for(const i of r.items)$('imports').append(node('article',i.holdings+' holdings · '+i.watchlists+' watchlists · '+i.created_at));if(!r.items.length)$('imports').textContent='No imported snapshots';}catch(e){msg(e.message);}
 try{const r=await api('/api/workspace/history');$('history').replaceChildren();for(const i of r.items){const row=node('article',i.category+' · '+i.reconciliation.state+' · '+i.created_at);const btn=node('button','View archived records');const detail=node('pre','');btn.onclick=async()=>{btn.disabled=true;try{const d=await api('/api/workspace/history/snapshot?source_id='+encodeURIComponent(i.source_id)+'&category='+encodeURIComponent(i.category));detail.textContent=JSON.stringify(d.records,null,2);}catch(e){msg(e.message);}finally{btn.disabled=false;}};row.append(btn,detail);$('history').append(row);}if(!r.items.length)$('history').textContent='No imported history';}catch(e){msg(e.message);}
 if(me.role==='owner'){$('admin').hidden=false;try{await users();}catch(e){msg(e.message);}}
}
function form(id,path,done){$(id).onsubmit=async e=>{e.preventDefault();const btn=$(id).querySelector('button');btn.disabled=true;try{const r=await api(path,Object.fromEntries(new FormData($(id))));$(id).reset();await done(r);}catch(e){msg(e.message);}finally{btn.disabled=false;}};}
form('login','/api/auth/login',async()=>{msg('Signed in');await refresh();});
form('signup','/api/auth/signup',async()=>msg('Registered. Sign in with your password.'));
form('invite','/api/admin/invites',async r=>{$('inviteResult').textContent=r.invite;msg('Invitation generated. Share privately with intended trader.');});
$('next').onclick=async()=>{try{if(cursor)await users(cursor);}catch(e){msg(e.message);}};
for(const [id,path] of [['logout','logout'],['logoutAll','logout-all']])$(id).onclick=async()=>{try{await api('/api/auth/'+path,{});clear();msg('Signed out');}catch(e){clear();msg(e.message);}};
refresh().catch(e=>msg(e.message));
"""

def panel_routes(origin):
    from urllib.parse import urlsplit
    host=urlsplit(origin).netloc
    async def serve(request):
        if request.url.scheme!="https" or request.headers.get("host")!=host:
            return Response("HTTPS origin required",403)
        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
                 "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}
        if request.url.path=="/desk.js":return Response(JS,media_type="application/javascript",headers=headers)
        if request.url.path=="/desk.css":return Response(CSS,media_type="text/css",headers=headers)
        return HTMLResponse(HTML,headers=headers)
    return [Route(p,serve,methods=["GET"]) for p in ("/","/desk.js","/desk.css")]
