/* Browser-independent snapshot guard, also exercised by the browser integration test. */
globalThis.AABySnapshot = class {
  constructor() {
    this.id = crypto.randomUUID(); this.target = null;
    if (!document.querySelector('#aaby-highlight-style')) {
      const style = document.createElement('style'); style.id = 'aaby-highlight-style';
      style.textContent = '[data-aaby-highlight] { outline:4px solid #8250df !important; }';
      document.head.append(style);
    }
  }
  clear() { if (this.target) this.target.removeAttribute('data-aaby-highlight'); this.target = null; }
  invalidate() { this.clear(); this.id = crypto.randomUUID(); }
  apply(hint, elements) {
    this.clear();
    if (hint.snapshot_id !== this.id || !hint.highlight_element_id) return false;
    const target = elements.get(hint.highlight_element_id);
    if (!target || !target.isConnected || target.disabled || !target.getClientRects().length) return false;
    target.setAttribute('data-aaby-highlight', ''); this.target = target;
    target.scrollIntoView({block:'center', behavior:'smooth'}); return true;
  }
};
