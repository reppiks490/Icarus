// Local-only read-only adapter SDK. Adapters transform verified sanitized telemetry,
// NOT raw provider data, runtime commands, arbitrary gateway URLs or credentials.
function freezeDeep(value) {
  if (value && typeof value==='object' && !Object.isFrozen(value)) {
    Object.freeze(value);
    for (const key of Object.keys(value)) freezeDeep(value[key]);
  }
  return value;
}

export function createAdapterRegistry() {
  const adapters=new Map();
  return Object.freeze({
    register(name,project) {
      if(typeof name!=='string' || !/^[a-z][a-z0-9-]{0,40}$/.test(name) || typeof project!=='function') {
        throw new TypeError('Invalid adapter registration.');
      }
      if(adapters.has(name)) throw new Error('Adapter already registered.');
      adapters.set(name,project);
    },
    list() { return [...adapters.keys()].sort(); },
    read(name,projection) {
      if(!projection || projection.ok!==true || !projection.source || !projection.metrics || !Array.isArray(projection.assets)) {
        throw new TypeError('Adapter requires verified snapshot projection.');
      }
      const adapter=adapters.get(name);
      if(!adapter) throw new Error('Unknown adapter.');
      const copy=freezeDeep(structuredClone(projection));
      return adapter(copy);
    }
  });
}
