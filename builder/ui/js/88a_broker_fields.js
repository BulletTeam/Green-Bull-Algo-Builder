/* Extend existing Profile Hub broker fields. No separate credential screen. */
BROKERS.upstox[1].push(['analytics_token','Analytics Token (read-only, optional)',1]);
BROKERS.angel[1].push(['refresh_token','Refresh Token (optional)',1],['feed_token','Feed Token (optional)',1]);
BROKERS.kotak[1].push(['session_id','Session ID (optional)',1]);
BROKERS.fyers=['FYERS',[['app_id','App ID'],['api_secret','App Secret',1],['access_token','Access Token',1],['refresh_token','Refresh Token (optional)',1]]];
BROKERS.breeze=['ICICI Breeze',[['api_key','API Key',1],['api_secret','API Secret',1],['session_token','API Session Token',1]]];
BROKERS.shoonya=['Shoonya',[['user_id','User ID'],['vendor_code','Vendor Code'],['api_key','API Key',1],['token','Session Token',1]]];
BROKERS.groww=['Groww',[['ucc','Groww UCC'],['access_token','Read-only access token (paper)',1]]];


/* Display registry only. The secure desk still validates every assigned account. */
const PROFILE_BROKER_SLOTS=Object.freeze([
  Object.freeze({slot:1,provider:'dhan',label:'Dhan'}),
  Object.freeze({slot:2,provider:'upstox',label:'Upstox'}),
  Object.freeze({slot:3,provider:'kotak',label:'Kotak Neo'}),
  Object.freeze({slot:4,provider:'groww',label:'Groww'}),
  Object.freeze({slot:5,provider:null,label:'Reserved 1'}),
  Object.freeze({slot:6,provider:null,label:'Reserved 2'})
]);
function profileBrokerSlots(){
  return PROFILE_BROKER_SLOTS.map(s=>({...s,reserved:s.provider===null}));
}
