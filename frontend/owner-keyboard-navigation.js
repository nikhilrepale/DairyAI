/* Desktop keyboard navigation for owner side menu and workspace tabs.
 * Spreadsheet cells, typing, dialogs and mobile navigation keep their own keys.
 */
(() => {
  'use strict';
  if (typeof document === 'undefined' || !document.addEventListener) return;
  const desktop = () => !window.matchMedia || window.matchMedia('(min-width: 721px)').matches;
  const isVisible = el => !!el && !el.disabled && el.getClientRects().length > 0;
  const sideButtons = () => [...document.querySelectorAll('#sideNav button')].filter(isVisible);
  const tabGroups = () => [...document.querySelectorAll('#view [role="tablist"],#view .tabs')].filter(isVisible);
  const tabs = group => [...group.querySelectorAll('button')].filter(isVisible);
  const selected = buttons => buttons.find(button => button.getAttribute('aria-selected') === 'true' ||
    button.classList.contains('active') || button.hasAttribute('aria-current')) || buttons[0];
  let intent = null;
  const keyFor = button => button.dataset.page ? 'page:' + button.dataset.page :
    'action:' + button.dataset.action + ':' + (button.dataset.value || '');
  const findKey = (buttons, key) => buttons.find(button => keyFor(button) === key);
  function restoreFocus() {
    if (!intent || !desktop()) return;
    const buttons = intent.area === 'side' ? sideButtons() :
      tabGroups().flatMap(group => tabs(group));
    const target = intent.key ? findKey(buttons, intent.key) : selected(buttons);
    if (target) { intent = null; target.focus(); }
  }
  // The owner replaces #view on every page/subtab change, sometimes after an
  // API call. Restore focus to the new tab instead of losing the keyboard user.
  if (typeof MutationObserver !== 'undefined')
    new MutationObserver(restoreFocus).observe(document.body, {childList:true,subtree:true});
  function move(buttons, current, direction) {
    const index = buttons.indexOf(current);
    if (index < 0 || !buttons.length) return;
    buttons[(index + direction + buttons.length) % buttons.length].focus();
  }
  function openSubtabs() {
    const group = tabGroups()[0];
    const button = group && selected(tabs(group));
    if (button) { button.focus(); return true; }
    return false;
  }
  document.addEventListener('keydown', event => {
    if (!desktop() || event.defaultPrevented || event.isComposing ||
        event.ctrlKey || event.metaKey || event.altKey || event.shiftKey ||
        document.querySelector('dialog[open]')) return;
    const target = event.target;
    if (event.key === 'F6') {
      event.preventDefault();
      if (target.closest?.('#sideNav')) {
        if (!openSubtabs()) document.querySelector('#view button')?.focus();
      } else (selected(sideButtons()))?.focus();
      return;
    }
    if (target.closest?.('#sideNav') && target.matches?.('button')) {
      const buttons = sideButtons();
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();move(buttons,target,event.key === 'ArrowDown' ? 1 : -1);
      } else if (event.key === 'Home' || event.key === 'End') {
        event.preventDefault();buttons[event.key === 'Home' ? 0 : buttons.length-1]?.focus();
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();if (!openSubtabs()) document.querySelector('#view button')?.focus();
      } else if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();intent = {area:'side',key:keyFor(target)};target.click();
      }
      return;
    }
    const group = target.closest?.('#view [role="tablist"],#view .tabs');
    if (!group || !target.matches?.('button')) return;
    const options = tabs(group);
    if (['ArrowRight','ArrowLeft','Home','End'].includes(event.key)) {
      event.preventDefault();
      const current = options.indexOf(target);
      const index = event.key === 'Home' ? 0 : event.key === 'End' ? options.length-1 :
        (current + (event.key === 'ArrowRight' ? 1 : -1) + options.length) % options.length;
      const next = options[index];
      if (!next) return;
      next.focus();
      if (next !== target) { intent = {area:'tab',key:keyFor(next)};next.click(); }
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();selected(sideButtons())?.focus();
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      const controls = [...document.querySelectorAll('#view button,#view input,#view select')]
        .filter(node => isVisible(node) && !group.contains(node));
      controls[0]?.focus();
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();intent = {area:'tab',key:keyFor(target)};target.click();
    }
  });
})();
