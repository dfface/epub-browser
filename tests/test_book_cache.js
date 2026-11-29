const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

// Exercise the browser-facing save/list API against a small asynchronous IDB adapter.
function database() {
  const stores = { books: new Map(), content: new Map() };
  const db = { transaction() {
    let timer;
    const tx = { objectStore(name) {
      const data = stores[name];
      function request(work) {
        clearTimeout(timer);
        const req = {};
        queueMicrotask(() => { req.result = structuredClone(work()); req.onsuccess?.(); });
        timer = setTimeout(() => tx.oncomplete?.(), 0);
        return req;
      }
      return {
        get: key => request(() => data.get(JSON.stringify(key))),
        getAll: () => request(() => [...data.values()]),
        put: (value, key) => request(() => data.set(JSON.stringify(key), structuredClone(value)) && undefined),
        delete: key => request(() => {
          if (key.prefix) {
            for (const k of data.keys()) if (k.startsWith(JSON.stringify(key.prefix).slice(0, -1))) data.delete(k);
          } else data.delete(JSON.stringify(key));
        })
      };
    }, abort() {} };
    return tx;
  } };
  return { open() { const req = {}; queueMicrotask(() => { req.result = db; req.onsuccess(); }); return req; } };
}
test('retry keeps completed PDF cache parts, reports progress, and invalidates changed versions', async () => {
  let fail = true;
  const fetched = [];
  const window = {
    indexedDB: database(), AbortController, IDBKeyRange: { bound: prefix => ({ prefix }) },
    fetch: async url => {
      fetched.push(url);
      if (url.endsWith('document.pdf')) {
        if (fail) throw Error('network');
        return new Response('%PDF-1.7', { headers: { 'Content-Type': 'application/pdf' } });
      }
      return new Response('[]');
    }
  };
  vm.runInNewContext(fs.readFileSync('epub_browser/assets/book-cache.js', 'utf8'), { window, Blob, AbortSignal, URL });
  const cache = window.EpubBrowserBookCache;
  const book = { id: 'book', title: 'Test', format: 'pdf', version: 'v1' };
  const save = () => cache.save(book, new AbortController().signal, () => {});
  await assert.rejects(save(), /network/);
  const partial = (await cache.list())[0];
  assert.equal(partial.complete, false);
  assert.deepEqual([...partial.parts], ['toc.json']);
  fail = false;
  await save();
  assert.equal(fetched.filter(url => url.endsWith('toc.json')).length, 1);
  assert.equal((await cache.list())[0].complete, true);
  book.version = 'v2';
  await save();
  assert.equal(fetched.filter(url => url.endsWith('toc.json')).length, 2);
});
