/* Calm, finite transitions. Controls stay still under the pointer. */
(function () {
  const g = window.gsap;
  const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
  const enabled = () => !!g && !preference.matches;
  const M = { get ok() { return enabled(); } };
  const visibleItems = (root, selector) => [...root.querySelectorAll(selector)]
    .filter((el) => el.getClientRects().length && !el.parentElement.closest('.reveal'));

  M.animateIllus = (root) => {
    if (!enabled()) return;
    const svg = root.querySelector('svg');
    if (svg) g.fromTo(svg, { opacity: .3, y: 6 }, {
      opacity: 1, y: 0, duration: .55, ease: 'power2.out', clearProps: 'opacity,transform', overwrite: true,
    });
  };

  M.countUp = (el, to, decimals = 0) => {
    if (!el) return;
    const n = Number(to) || 0;
    const previous = Number(el.dataset.prev || 0);
    if (el._counter) g && g.killTweensOf(el._counter);
    el.dataset.prev = n;
    if (!enabled() || previous === n || !el.getClientRects().length) {
      el.textContent = n.toFixed(decimals); return;
    }
    const counter = el._counter = { value: previous };
    g.to(counter, { value: n, duration: .55, ease: 'power2.out',
      onUpdate: () => { el.textContent = counter.value.toFixed(decimals); },
      onComplete: () => { el.textContent = n.toFixed(decimals); delete el._counter; },
    });
  };

  // Keep Vietnamese headings intact for natural wrapping and screen readers.
  M.splitWords = (el) => {
    if (!el || el.dataset.split) return;
    el.dataset.split = '1';
  };

  M.enterView = (view) => {
    if (!enabled()) return;
    g.fromTo(view, { opacity: .4, y: 8 }, {
      opacity: 1, y: 0, duration: .32, ease: 'power2.out', clearProps: 'opacity,transform', overwrite: true,
    });
    const items = visibleItems(view, '.reveal, .stagger > *');
    if (items.length) g.fromTo(items, { opacity: .5, y: 10 }, {
      opacity: 1, y: 0, duration: .42, ease: 'power2.out', stagger: .035,
      clearProps: 'opacity,transform', overwrite: true,
    });
  };

  M.scrollReveal = (root) => {
    if (!enabled() || !window.IntersectionObserver) return;
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(({ target, isIntersecting }) => {
        if (!isIntersecting) return;
        observer.unobserve(target);
        if (enabled()) g.fromTo(target, { y: 10, opacity: .5 }, {
          y: 0, opacity: 1, duration: .45, ease: 'power2.out', clearProps: 'opacity,transform', overwrite: true,
        });
      });
    }, { threshold: .08 });
    root.querySelectorAll('[data-scroll]').forEach((el) => {
      if (el.dataset.st) return;
      el.dataset.st = '1'; observer.observe(el);
    });
  };

  // Hover feedback is handled by CSS, avoiding pointer-move listeners and drift.
  M.bindTilt = () => {};
  M.bindMagnet = () => {};
  M.blobs = () => {};

  M.moveIndicator = (nav, active) => {
    const ind = nav.querySelector('.nav-indicator');
    if (!ind || !active) return;
    const props = { x: active.offsetLeft, y: active.offsetTop, width: active.offsetWidth, height: active.offsetHeight, opacity: 1 };
    if (enabled()) g.to(ind, { ...props, duration: .3, ease: 'power2.out', overwrite: true });
    else {
      ind.style.transform = `translate(${props.x}px, ${props.y}px)`;
      Object.assign(ind.style, { width: props.width + 'px', height: props.height + 'px', opacity: 1 });
    }
  };

  M.confetti = (x, y) => {
    if (!enabled()) return;
    for (let i = 0; i < 9; i++) {
      const dot = document.createElement('i');
      dot.className = 'confetti';
      dot.style.cssText = `left:${x}px;top:${y}px;width:5px;height:5px;border-radius:50%;background:${['#6f9077', '#b7c99d', '#c9a55a'][i % 3]}`;
      document.body.appendChild(dot);
      const angle = i * Math.PI * 2 / 9;
      g.to(dot, { x: Math.cos(angle) * 48, y: Math.sin(angle) * 40 - 12, opacity: 0,
        duration: .7, ease: 'power2.out', onComplete: () => dot.remove() });
    }
  };
  window.Motion = M;
})();
