// Sanitized, bounded observation projection. Never derive trade/execution authority here.
const failure = (reason) => ({ok:false,reason,metrics:{assets:null,warm:null,issues:null},assets:[],audit:'Unknown',source:null});
const safeLabel = (s,max) => typeof s === 'string' ? s.slice(0,max) : 'Unknown';

export function projectSnapshot(raw,nowMs=Date.now(),{kind='gateway'}={}) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw) || raw.error || raw.cursor==='starting') return failure('Snapshot unavailable');
  if (typeof raw.cursor!=='string' || !raw.cursor || raw.cursor.length>128 ||
    typeof raw.generated_at!=='number' || !Number.isFinite(raw.generated_at) || raw.generated_at<=0 ||
    !Number.isFinite(nowMs)) return failure('Invalid source identity');
  const ageSeconds=Math.round((nowMs/1000-raw.generated_at)*10)/10;
  if (ageSeconds>30 || ageSeconds< -30) return failure('Snapshot stale or clock mismatch');
  const items=raw.status?.assets;
  if (!Array.isArray(items) || items.length>500 || items.some(a=>!a || typeof a!=='object' || Array.isArray(a))) return failure('Incomplete asset telemetry');
  const assets=items.map(a=>({
    symbol:safeLabel(a.symbol,32),
    warm:a.warm===true?'Ready':a.warm===false?'Warming':'Unknown',
    feed:a.last_error?'Reported issue':'No issue reported'
  }));
  return {
    ok:true,reason:'recent',metrics:{assets:assets.length,warm:items.filter(a=>a.warm===true).length,issues:items.filter(a=>Boolean(a.last_error)).length},
    assets,
    audit:safeLabel(raw.audit?.status,80),
    source:{kind:kind==='synthetic'?'synthetic':'gateway',cursor:raw.cursor,generated_at:raw.generated_at,ageSeconds}
  };
}

export function demoSnapshot(nowMs=Date.now()) {
  // Only populated on explicit user click. Not a gateway response or market evidence.
  return {
    cursor:`synthetic-${Math.floor(nowMs)}`,generated_at:nowMs/1000,
    status:{assets:[
      {symbol:'NQ',warm:true,last_error:null},
      {symbol:'ES',warm:true,last_error:null},
      {symbol:'ETHUSD',warm:false,last_error:null},
      {symbol:'SOLUSD',warm:true,last_error:'Synthetic feed warning'}
    ]},audit:{status:'SIMULATED FIXTURE — no live broker or gateway'}
  };
}
