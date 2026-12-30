// Standalone engine check. Compare a CSS Color 5 control against channel lists.
const style = document.createElement('style');
style.textContent = [
  'body { --ink: 12, 72, 135; background: white }',
  'body.night { --ink: 182, 207, 231; background: black }',
  'button { width: 160px; height: 48px; display: block; background: none }',
  'button.item { height: auto; min-height: 48px; overflow-wrap: anywhere }',
  'button.item:focus { outline: 2px solid rgb(var(--ink)); outline-offset: -2px }',
  '.mixed { background: color-mix(in srgb, rgb(var(--ink)) 20%, transparent) }',
  'button[aria-current] { background: rgba(var(--ink), .2); box-shadow: inset 4px 0 rgb(var(--ink)) }'
].join('\n');
document.head.append(style);
document.body.insertAdjacentHTML('beforeend',
  '<button class="mixed">Control</button><button>Alpha</button><button>Beta</button>');
const [control, a, b] = document.querySelectorAll('button');
a.className = b.className = 'item';
b.textContent = '遠足'.repeat(30) + '.md';
const mixed = CSS.supports('background', 'color-mix(in srgb, teal, transparent)');
function check(test, name) { if (!test) throw Error(name); }
const deadline = performance.now() + 10000;
requestAnimationFrame(function verify() {
  try {
    // Android can paint the first frame before the activity has window focus.
    if (!document.hasFocus() && performance.now() < deadline) {
      requestAnimationFrame(verify);
      return;
    }
    check(document.hasFocus(), 'WebView focus');
    let count = 0;
    for (const dark of [false, true]) {
      document.body.classList.toggle('night', dark);
      const rgb = dark ? '182, 207, 231' : '12, 72, 135';
      const clear = 'rgba(0, 0, 0, 0)';
      check((getComputedStyle(control).backgroundColor !== clear) === mixed, 'control');
      for (const [on, off] of [[a,b],[b,a]]) {
        const before = on.getBoundingClientRect();
        on.focus();
        check(document.activeElement === on, 'initial focus');
        off.removeAttribute('aria-current');
        on.setAttribute('aria-current', 'page');
        off.focus();
        const active = getComputedStyle(on), other = getComputedStyle(off);
        check(document.activeElement === off && off.matches(':focus'), 'separate focus');
        check(other.outlineStyle === 'solid', 'outline ' + other.outlineStyle);
        check(active.backgroundColor === 'rgba(' + rgb + ', 0.2)', 'tint');
        check(active.boxShadow.includes('inset') && active.boxShadow.includes(rgb), 'marker');
        check(other.backgroundColor === clear && other.boxShadow === 'none', 'unselected');
        const after = on.getBoundingClientRect();
        check(before.width === after.width && before.height === after.height && after.height >= 48, 'size');
        check(b.offsetHeight > a.offsetHeight && b.scrollWidth <= b.clientWidth, 'long name');
        count++;
      }
    }
    check(count === 4, 'selection count');
    verifyInput(count);
  } catch (e) {
    console.log('FAIL ' + e.message);
  }
});

function verifyInput(count) {
  function select(on, off) {
    off.removeAttribute('aria-current');
    on.setAttribute('aria-current', 'page');
    check(getComputedStyle(on).boxShadow.includes('inset') &&
          getComputedStyle(off).boxShadow === 'none', 'selection marker');
  }
  select(b, a);
  control.focus();
  let keyboard = false, touch = false;
  b.addEventListener('pointerdown', e => { touch = e.isTrusted && e.pointerType === 'touch'; });
  document.addEventListener('click', e => {
    try {
      check(e.isTrusted, 'untrusted click');
      if (!keyboard) {
        check(e.target === a && document.activeElement === a && e.detail === 0, 'keyboard activation');
        check(b.hasAttribute('aria-current') && !a.hasAttribute('aria-current') &&
              getComputedStyle(a).outlineStyle === 'solid', 'tab changed selection');
        select(a, b);
        keyboard = true;
        // Measure the wrapped row after keyboard activation and scrolling.
        b.scrollIntoView({block: 'center'});
        requestAnimationFrame(() => {
          const rect = b.getBoundingClientRect();
          const x = Math.round((rect.left + rect.width / 2) * devicePixelRatio);
          const y = Math.round((rect.top + rect.height / 2) * devicePixelRatio);
          console.log('TAP ' + x + ' ' + y);
        });
      } else {
        check(touch && e.target === b && a.hasAttribute('aria-current'), 'touch activation');
        select(b, a);
        console.log('PASS color-mix=' + mixed + ' themes=2 selections=' + count + ' focus=ok wrap=ok keys=ok touch=ok');
      }
    } catch (e) {
      console.log('FAIL ' + e.message);
    }
  });
  console.log('TAB');
}
