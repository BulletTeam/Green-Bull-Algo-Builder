/* ---------- Reliability Centre pointer (GB-16-10) ----------
   The authenticated Admin Reliability Centre (services, heartbeat, incidents, acknowledge, resource graphs,
   daily reports) lives in the Secure Desk admin section on the HTTPS desk, where the owner session and the
   /api/admin/guardian endpoints exist. The legacy builder server has no such endpoint, so this tab never
   queries one and never invents data. */
const REL_DESK_URL = 'https://127.0.0.1:8443/';
function renderReliabilityCentre(box) {
  box.innerHTML = '';
  box.append(panel('Reliability Centre',
    h('p', {}, 'সার্ভিস স্ট্যাটাস, heartbeat, incident (acknowledge সহ), রিসোর্স গ্রাফ ও দৈনিক রিপোর্ট শুধু মালিকের লগইন করা Secure Desk-এর Admin অংশে আছে।'),
    h('p', {}, h('small', {}, 'Incident assign/close, admin action history ও recovery policy Secure Desk-এ আছে। Incident close করলেও service status বা alerts বদলায় না।')),
    h('a', {class: 'btn', href: REL_DESK_URL, target: '_blank', rel: 'noopener'}, 'Secure Desk (Admin) খুলুন')));
}
