/* Central Data Centre is an authenticated Desk Admin capability.
 * The standalone Builder intentionally has no central-data authority.
 * Retain a safe fallback for old navigation state or callers.
 */
async function dcRender(body) {
  if (!body || !body.isConnected) return;
  body.replaceChildren(h('div',{class:'note',role:'status'},
    'Central Data Centre requires an authenticated owner. Open the HTTPS Desk Admin Control Centre.'));
}
