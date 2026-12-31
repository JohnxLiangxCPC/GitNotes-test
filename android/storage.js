(async () => {
  const name = 'upgrade-fixture';
  const version = 1;
  const empty = window.checkOrigin;
  // Only the error name crosses the WebView boundary. Keep it independent of draft data.
  const failure = name => Object.assign(new Error(), { name });
  if (location.origin !== (empty ? 'https' : 'http') + '://tauri.localhost')
    throw failure('UnexpectedOrigin');
  const listed = (await indexedDB.databases()).filter(x => x.name === name);
  if (empty || window.seed) {
    if (listed.length) throw failure(empty ? 'OriginLeak' : 'AlreadySeeded');
    if (empty) {
      console.log('isolated');
      return;
    }
  } else if (listed.length !== 1 || listed[0].version !== version) {
    throw failure(listed.length ? 'UnexpectedDatabaseVersion' : 'MissingDatabase');
  }
  const db = await new Promise((resolve, reject) => {
    const open = indexedDB.open(name, version);
    open.onerror = () => reject(failure('OpenFailed'));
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
      tx.onabort = () => fail(failure(tx.mode === 'readwrite' ? 'WriteAborted' : 'ReadAborted'));
    });
  }
  const encoder = new TextEncoder();
  const stores = ['catalog', 'body'];
  // Same path and byte count. Only the workspace and body distinguish these drafts.
  const drafts = [
    { key: 'note', scope: 'workspace-a', title: '草稿' },
    { key: 'peer', scope: 'workspace-b', title: '副本' },
  ];
  if (window.seed) {
    const tx = db.transaction(stores, 'readwrite', { durability: 'strict' });
    const done = finish(tx);
    for (const { key, scope, title } of drafts) {
      const content = '\ufeff# ' + title + ' 🌙  \r\n' + window.seed + '\r\ne\u0301\t  ';
      tx.objectStore('catalog').add({
        path: 'note.md', scope, revision: 17, size: encoder.encode(content).length,
      }, key);
      tx.objectStore('body').add(content, key);
    }
    await done;
  }
  const read = db.transaction(stores);
  const done = finish(read);
  const records = drafts.map(({ key, scope }) => ({
    scope, metadata: read.objectStore('catalog').get(key), body: read.objectStore('body').get(key),
  }));
  const totals = stores.map(s => read.objectStore(s).count());
  await done;
  if (!window.interrupt) db.close();
  if (totals.some(t => t.result !== drafts.length)) throw failure('UnexpectedCount');
  const texts = records.map(({ scope, metadata, body }) => {
    const row = metadata.result;
    if (!row || typeof body.result !== 'string') throw failure('MissingRecord');
    if (row.path !== 'note.md' || row.scope !== scope || row.revision !== 17 ||
        row.size !== encoder.encode(body.result).length) throw failure('IncompletePair');
    return body.result;
  });
  if (texts[0] === texts[1] || records[0].metadata.result.size !== records[1].metadata.result.size)
    throw failure('InvalidSibling');
  // The host checks the digest in key order, including equal-size body swaps.
  const bytes = encoder.encode(texts.join(''));
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  console.log('restored ' + bytes.length + ' ' +
    Array.from(hash, b => b.toString(16).padStart(2, '0')).join(''));
  if (window.interrupt) {
    const tx = db.transaction(stores, 'readwrite', { durability: 'strict' });
    const catalog = tx.objectStore('catalog');
    const finished = finish(tx);
    catalog.put({ path: 'note.md', scope: 'workspace-b', revision: 18, size: 0 }, 'note');
    // Only request termination after reading our uncommitted write. Queue a
    // read from each callback so the browser cannot auto-commit the half-pair.
    const check = catalog.get('note');
    check.onsuccess = () => {
      if (check.result?.revision !== 18 || check.result.scope !== 'workspace-b') return tx.abort();
      const deadline = performance.now() + 10000;
      function hold() {
        if (performance.now() >= deadline) return tx.abort();
        catalog.count().onsuccess = hold;
      }
      hold();
      console.log('pending');
    };
    await finished;
    throw failure('UnexpectedCommit');
  }
})().catch(e => console.log('failed ' + e.name));
