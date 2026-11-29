const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

class Element {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.listeners = {}; }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener(type, fn) { this.listeners[type] = fn; }
  setAttribute(name, value) { this[name] = value; }
  removeAttribute(name) { delete this[name]; }
  contains(node) { return this.children.includes(node); }
  closest() { return null; }
  hasAttribute() { return true; }
  focus() {}
}
const flush = () => new Promise(resolve => setImmediate(resolve));

test('progress keeps the cancel button mounted and cancelling does not wait for account lookup', async () => {
  const trigger = new Element('button');
  trigger.dataset = { bookId: 'book', bookTitle: 'Test', bookFormat: 'pdf', chapterCount: '1', bookVersion: 'v1' };
  const body = new Element('div');
  const doc = { documentElement: { lang: 'en' }, createElement: tag => new Element(tag),
    querySelectorAll: () => [trigger], addEventListener: (_, fn) => { doc.ready = fn; } };
  let report, signal, listCalls = 0;
  const window = { EpubBrowserI18n: { t: key => key }, EpubDialog: {
    panel: () => ({ body, closeButton: new Element('button') })
  }, EpubBrowserBookCache: {
    supported: () => true, activeAccount: async () => 'static', inspect: async () => null,
    list: () => { listCalls++; return new Promise(() => {}); },
    save: (_, nextSignal, progress) => {
      signal = nextSignal; report = progress;
      return new Promise((_, reject) => signal.addEventListener('abort', () => reject(Error('cancelled'))));
    }
  } };
  vm.runInNewContext(fs.readFileSync('epub_browser/assets/book-cache-ui.js', 'utf8'), { window, document: doc, AbortController, Intl, Map });
  doc.ready();
  trigger.listeners.click();
  await flush();
  const actions = body.children[2];
  actions.children[0].listeners.click();
  const cancel = actions.children[0];
  report(0, 2, 100, .1);
  assert.equal(actions.children[0], cancel, 'a progress update must not detach the pointer target');
  cancel.listeners.click();
  await flush();
  assert.equal(signal.aborted, true);
  assert.equal(body.children[0].textContent, 'bookCache.cancelled');
  assert.equal(listCalls, 0, 'cancel cleanup must not require a network/session lookup');
  assert.equal(actions.children[0].textContent, 'bookCache.save');
});
