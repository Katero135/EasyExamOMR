/* EasyExam — tiện ích dùng chung cho mọi trang */
(function () {
  const U = {};

  U.$ = (sel, root = document) => root.querySelector(sel);
  U.$$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  U.esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  U.api = async (url, opts = {}) => {
    const o = { ...opts };
    if (o.json !== undefined) {
      o.headers = { 'Content-Type': 'application/json', ...(o.headers || {}) };
      o.body = JSON.stringify(o.json);
      delete o.json;
    }
    const res = await fetch(url, o);
    if (res.status === 401) { window.location.replace('/login'); return {}; }
    const ct = res.headers.get('content-type') || '';
    return ct.includes('application/json') ? res.json() : res;
  };

  U.toast = (msg, type = 'ok') => {
    const box = document.getElementById('toasts');
    if (!box) return;
    const el = document.createElement('div');
    el.className = 'toast' + (type === 'err' ? ' err' : '');
    el.innerHTML = `<i class="fa-solid ${type === 'err' ? 'fa-circle-exclamation' : 'fa-circle-check'}"></i><span>${U.esc(msg)}</span>`;
    box.appendChild(el);
    if (window.gsap && !U.reduceMotion) gsap.from(el, { y: 12, opacity: 0, duration: .3, ease: 'power2.out' });
    setTimeout(() => {
      if (window.gsap && !U.reduceMotion) gsap.to(el, { opacity: 0, y: 8, duration: .25, onComplete: () => el.remove() });
      else el.remove();
    }, 3200);
  };

  U.busy = (btn, on, label) => {
    if (!btn) return;
    if (on) {
      btn.dataset.label = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = `<span class="spin"></span>${label ? `<span>${U.esc(label)}</span>` : ''}`;
    } else {
      btn.disabled = false;
      if (btn.dataset.label) btn.innerHTML = btn.dataset.label;
    }
  };

  U.reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Native scrolling keeps tables, dialogs and touch gestures predictable.
  U.initLenis = () => null;
  window.matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', (e) => {
    U.reduceMotion = e.matches;
    if (e.matches && window.gsap) {
      // Finish in-flight UI transitions instead of leaving partly hidden content.
      gsap.globalTimeline.getChildren(true, true, false).forEach((tween) => tween.totalProgress(1));
    }
  });

  // Hiện dần các phần tử .reveal trong một vùng
  U.reveal = (root) => {
    const els = U.$$('.reveal, .stagger > *', root);
    if (!window.gsap || U.reduceMotion || !els.length) return;
    gsap.fromTo(els, { y: 14, opacity: 0 }, { y: 0, opacity: 1, duration: .35, ease: 'power2.out', stagger: .025, clearProps: 'opacity,transform', overwrite: true });
  };

  U.DEPARTMENTS = [
    'Khoa Khí tượng, Thuỷ văn và Tài nguyên nước',
    'Khoa Công nghệ Thông tin',
    'Khoa Môi trường',
    'Khoa Địa chất & Khoáng sản',
    'Khoa Quản lý Đất đai',
    'Khoa Kinh tế & Quản lý',
    'Khoa Khoa học Đại cương',
  ];

  U.fillDepartments = () => {
    U.$$('.dept-select').forEach((s) => {
      s.innerHTML = U.DEPARTMENTS.map((d) => `<option value="${U.esc(d)}">${U.esc(d)}</option>`).join('');
    });
  };

  // GS/PGS bắt buộc học vị TS
  U.bindRankDegree = (rankSel, degSel, after) => {
    const sync = () => {
      const r = rankSel.value;
      if (r === 'GS' || r === 'PGS') { degSel.value = 'TS'; degSel.disabled = true; }
      else degSel.disabled = false;
      after && after();
    };
    rankSel.addEventListener('change', sync);
    degSel.addEventListener('change', () => after && after());
    return sync;
  };

  U.initials = (name) => {
    const parts = String(name || '').trim().split(/\s+/);
    const last = parts[parts.length - 1] || 'G';
    return (last[0] || 'G').toUpperCase();
  };

  // Give existing clickable cards, upload areas and form fields keyboard access.
  function enhance(root) {
    root.querySelectorAll('[data-go]:not(button):not(a), .item-card[onclick], .q-item[onclick]').forEach((el) => {
      el.setAttribute('role', 'button'); el.tabIndex = 0;
    });
    root.querySelectorAll('.dropzone').forEach((el) => {
      el.setAttribute('role', 'button'); el.tabIndex = 0;
      el.setAttribute('aria-label', el.querySelector('b')?.textContent || 'Chọn tệp');
    });
    root.querySelectorAll('.field').forEach((field) => {
      const label = field.querySelector('label:not(.dropzone)');
      const control = field.querySelector('input:not([type="file"]), select, textarea');
      if (label && control?.id && !label.htmlFor) label.htmlFor = control.id;
    });
    root.querySelectorAll('input[placeholder], textarea[placeholder]').forEach((el) => {
      if (!el.labels?.length && !el.hasAttribute('aria-label')) el.setAttribute('aria-label', el.placeholder);
    });
    root.querySelectorAll('button[title]').forEach((el) => {
      if (!el.hasAttribute('aria-label')) el.setAttribute('aria-label', el.title);
    });
    root.querySelectorAll('button[data-close]').forEach((el) => {
      if (!el.textContent.trim()) el.setAttribute('aria-label', 'Đóng hộp thoại');
    });
  }
  enhance(document);
  const enhancements = new MutationObserver((mutations) => {
    mutations.forEach((mutation) => mutation.addedNodes.forEach((node) => {
      if (node.nodeType === 1) enhance(node.parentElement || node);
    }));
  });
  enhancements.observe(document.body, { childList: true, subtree: true });
  document.addEventListener('keydown', (e) => {
    const el = e.target.closest('[role="button"]');
    if (!el || e.target !== el || !['Enter', ' '].includes(e.key)) return;
    e.preventDefault();
    if (el.matches('.dropzone')) el.querySelector('input[type="file"]')?.click();
    else el.click();
  });

  window.U = U;
})();
