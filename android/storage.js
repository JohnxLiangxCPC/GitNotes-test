(async () => {
  const name = 'upgrade-fixture';
  const version = 1;
  const empty = window.checkOrigin;
  if (location.origin !== (empty ? 'https' : 'http') + '://tauri.localhost')
    throw Error('unexpected origin');
  const listed = (await indexedDB.databases()).filter(x => x.name === name);
  if (empty || window.seed) {
    if (listed.length) throw Error('unexpected prior data');
    if (empty) {
      console.log('isolated');
      return;
    }
  } else if (listed.length !== 1 || listed[0].version !== version) {
    throw Error('expected database missing');
  }
  const db = await new Promise((resolve, reject) => {
    const open = indexedDB.open(name, version);
    open.onerror = () => reject(Error('open'));
    open.onupgradeneeded = () => {
      if (!window.seed) return open.transaction.abort();
      open.result.createObjectStore('catalog');
      open.result.createObjectStore('body');
    };
    open.onsuccess = () => resolve(open.result);
  });
  function finish(tx) {
    return new Promise((ok, fail) => {
      tx.oncomplete = ok;
      tx.onabort = () => fail(Error('aborted'));
    });
  }
  const encoder = new TextEncoder();
  const stores = ['catalog', 'body'];
  if (window.seed) {
    const tx = db.transaction(stores, 'readwrite', { durability: 'strict' });
    const done = finish(tx);
    const content = '\ufeff# 草稿 🌙  \r\n' + window.seed + '\r\ne\u0301\t  ';
    tx.objectStore('catalog').add({ revision: 17, size: encoder.encode(content).length }, 'note');
    tx.objectStore('body').add(content, 'note');
    await done;
  }
  const read = db.transaction(stores);
  const done = finish(read);
  const metadata = read.objectStore('catalog').get('note');
  const body = read.objectStore('body').get('note');
  const totals = stores.map(s => read.objectStore(s).count());
  await done;
  db.close();
  const bytes = encoder.encode(body.result);
  if (metadata.result.revision !== 17 || metadata.result.size !== bytes.length ||
      totals.some(t => t.result !== 1)) throw Error('incomplete pair');
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  console.log('restored ' + bytes.length + ' ' +
    Array.from(hash, b => b.toString(16).padStart(2, '0')).join(''));
})().catch(e => console.log('failed ' + e.name));
