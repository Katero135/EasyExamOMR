/* EasyExam — logic trang làm việc (dashboard) */
(function () {
  const { $, $$, esc, api, toast, busy } = U;

  const S = {
    view: 'hub',
    classes: [],
    exams: [],
    cls: null,       // lớp đang xem
    exam: null,      // đề đang xem
    preview: null,   // dữ liệu xem trước
    showKey: false,
    editingExamId: null,
    assigningExamId: null,
    profile: null,
  };

  const lenis = U.initLenis();

  /* ================= HELPERS ================= */
  function parseSemester(raw) {
    if (!raw) return { semester: 'Học kì I', year: '', full: 'Chưa rõ học kỳ' };
    const clean = String(raw).trim();
    let sem = clean, year = '';
    if (clean.includes(' - Năm học ')) {
      [sem, year] = clean.split(' - Năm học ').map((s) => s.trim());
    } else if (/^\d{4}\s*-\s*\d{4}$/.test(clean)) {
      sem = 'Học kì I'; year = clean;
    }
    const low = sem.toLowerCase();
    if (low === 'i' || low === '1') sem = 'Học kì I';
    else if (low === 'ii' || low === '2') sem = 'Học kì II';
    else if (low === 'iii' || low === '3') sem = 'Học kì III';
    else if (!low.includes('học')) sem = `Học kì ${sem}`;
    return { semester: sem, year, full: year ? `${sem} - Năm học ${year}` : sem };
  }

  const scoreClass = (s) => (s === null || s === undefined || s === '') ? 'none' : s >= 8 ? 'hi' : s >= 5 ? 'mid' : 'lo';
  const fmtNum = (v, digits = 1) => (v === null || v === undefined || v === '') ? '–' : Number(v).toLocaleString('vi-VN', { minimumFractionDigits: digits === 2 ? 0 : 1, maximumFractionDigits: digits });
  const finalClass = (s) => (s === null || s === undefined) ? 'none' : s >= 8 ? 'hi' : s >= 4 ? 'mid' : 'lo';
  // Giống ROUND(…,1) của Excel: tính trên số nguyên để tránh 6,4499…
  const roundHalfUp = (x) => Math.round(Math.round(x * 1e6) / 1e5) / 10;
  const letterOf = (g) => g < 4 ? 'F' : g <= 4.9 ? 'D' : g <= 5.4 ? 'D+' : g <= 5.9 ? 'C' : g <= 6.9 ? 'C+' : g <= 7.9 ? 'B' : g <= 8.4 ? 'B+' : 'A';
  const fmtScore = (s) => (s === null || s === undefined || s === '') ? 'Chưa chấm' : Number(s).toLocaleString('vi-VN', { maximumFractionDigits: 2 });

  function emptyState(icon, title, text, action) {
    return `<div class="empty">
      <div class="illus">${Illus.get('empty')}</div>
      <h4>${title}</h4><p>${text}</p>${action || ''}
    </div>`;
  }

  /* ================= MODALS ================= */
  function openModal(id) {
    const m = document.getElementById(id);
    m._returnFocus = document.activeElement;
    m.setAttribute('role', 'dialog');
    m.setAttribute('aria-modal', 'true');
    const title = m.querySelector('.modal-head h3');
    if (title) { if (!title.id) title.id = id + 'Title'; m.setAttribute('aria-labelledby', title.id); }
    m.classList.add('open');
    document.body.style.overflow = 'hidden';
    requestAnimationFrame(() => {
      if (!m.classList.contains('open')) return;
      const target = m.querySelector('input:not([type="hidden"]):not([readonly]), select, textarea, .modal-foot button, button[data-close]');
      target?.focus({ preventScroll: true });
    });
    lenis && lenis.stop();
    if (window.gsap && !U.reduceMotion) {
      gsap.fromTo(m.querySelector('.modal-backdrop'), { opacity: 0 }, { opacity: 1, duration: .2 });
      gsap.fromTo(m.querySelector('.modal-box'), { y: 16, opacity: 0, scale: .985 }, { y: 0, opacity: 1, scale: 1, duration: .32, ease: 'power3.out' });
    }
  }
  function closeModal(id) {
    const m = typeof id === 'string' ? document.getElementById(id) : id;
    if (!m || !m.classList.contains('open')) return;
    let finished = false;
    const done = () => {
      if (finished) return; finished = true;
      window.gsap && gsap.set(m.querySelectorAll('.modal-box, .modal-backdrop'), { clearProps: 'all' });
      m.classList.remove('open');
      if (!$$('.modal.open').length) {
        document.body.style.overflow = '';
        lenis && lenis.start();
      }
      if (m._returnFocus?.isConnected) m._returnFocus.focus({ preventScroll: true });
    };
    if (window.gsap && !U.reduceMotion) {
      gsap.to(m.querySelector('.modal-box'), { y: 10, opacity: 0, duration: .16, ease: 'power2.in' });
      gsap.to(m.querySelector('.modal-backdrop'), { opacity: 0, duration: .18, onComplete: done });
      setTimeout(done, 260); // phòng khi tab chạy nền khiến animation không chạy
    } else done();
  }
  document.addEventListener('click', (e) => {
    const c = e.target.closest('[data-close]');
    if (c) closeModal(c.closest('.modal'));
  });
  document.addEventListener('keydown', (e) => {
    const open = $$('.modal.open');
    const modal = open[open.length - 1];
    if (e.key === 'Escape') {
      if (modal) closeModal(modal);
      else { setUserMenu(false); }
    }
    if (e.key === 'Tab' && modal) {
      const focusable = [...modal.querySelectorAll('button, a[href], input, select, textarea, [tabindex="0"]')]
        .filter((el) => !el.disabled && el.getClientRects().length);
      const first = focusable[0], last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last?.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
    }
  });

  function confirmBox(title, text, okLabel = 'Xác nhận') {
    return new Promise((resolve) => {
      $('#cfTitle').textContent = title;
      $('#cfText').textContent = text;
      const ok = $('#cfOk');
      ok.textContent = okLabel;
      const m = $('#modalConfirm');
      let settled = false;
      const finish = (v) => { if (settled) return; settled = true; ok.onclick = null; obs.disconnect(); resolve(v); };
      ok.onclick = () => { finish(true); closeModal(m); };
      const obs = new MutationObserver(() => { if (!m.classList.contains('open')) finish(false); });
      obs.observe(m, { attributes: true, attributeFilter: ['class'] });
      openModal('modalConfirm');
    });
  }

  /* ================= ROUTING ================= */
  const VIEWS = ['hub', 'classes', 'class-detail', 'exams', 'exam-detail', 'grading'];
  const NAV_OF = { hub: 'hub', classes: 'classes', 'class-detail': 'classes', exams: 'exams', 'exam-detail': 'exams', grading: 'grading' };

  function setCrumbs(items) {
    $('#crumbs').innerHTML = items.map((it, i) => {
      const last = i === items.length - 1;
      return (i ? '<span class="sep">/</span>' : '') +
        (last ? `<span class="current">${esc(it.label)}</span>` : `<a data-go="${it.go}">${esc(it.label)}</a>`);
    }).join('');
  }

  function show(view) {
    S.view = view;
    VIEWS.forEach((v) => $(`#view-${v}`).classList.toggle('hidden', v !== view));
    $$('#nav .nav-item').forEach((b) => {
      const active = b.dataset.go === NAV_OF[view];
      b.classList.toggle('active', active);
      if (active) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    });
    Motion.moveIndicator($('#nav'), $('#nav .nav-item.active'));
    window.scrollTo(0, 0); lenis && lenis.scrollTo(0, { immediate: true });
    const el = $(`#view-${view}`);
    Illus.mount(el);
    Motion.enterView(el);
    Motion.scrollReveal(el);
    const title = el.querySelector('.page-title');
    if (title && !title.dataset.split) Motion.splitWords(title);
  }

  function go(view, arg) {
    if (view === 'hub') { setCrumbs([{ label: 'Tổng quan' }]); show('hub'); loadHub(); }
    else if (view === 'classes') { setCrumbs([{ label: 'Tổng quan', go: 'hub' }, { label: 'Lớp học' }]); show('classes'); loadClasses(); }
    else if (view === 'exams') { setCrumbs([{ label: 'Tổng quan', go: 'hub' }, { label: 'Đề thi' }]); show('exams'); loadExams(); }
    else if (view === 'grading') { setCrumbs([{ label: 'Tổng quan', go: 'hub' }, { label: 'Chấm bài' }]); show('grading'); loadGrading(arg); }
    else if (view === 'class-detail') openClass(arg);
    else if (view === 'exam-detail') openExam(arg);
    const hash = arg ? `#${view}/${arg}` : `#${view}`;
    if (location.hash !== hash) history.pushState(null, '', hash);
  }

  function route() {
    const [v, arg] = (location.hash.slice(1) || 'hub').split('/');
    go(VIEWS.includes(v) ? v : 'hub', arg);
  }
  window.addEventListener('popstate', route);
  window.addEventListener('hashchange', route);

  document.addEventListener('click', (e) => {
    if (e.target.closest('.skip-link')) {
      e.preventDefault(); $('#mainContent').focus({ preventScroll: true }); return;
    }
    const g = e.target.closest('[data-go]');
    if (g && !e.target.closest('[data-stop]')) { e.preventDefault(); go(g.dataset.go, g.dataset.arg); }
    if (!e.target.closest('#userMenu')) setUserMenu(false);
  });

  /* ================= TOPBAR ================= */
  window.addEventListener('scroll', () => $('#topbar').classList.toggle('scrolled', window.scrollY > 4), { passive: true });
  function setUserMenu(open) {
    $('#userMenu').classList.toggle('open', open);
    $('#userTrigger').setAttribute('aria-expanded', String(open));
  }
  $('#userTrigger').addEventListener('click', () => setUserMenu(!$('#userMenu').classList.contains('open')));

  async function loadProfile() {
    try {
      const d = await api('/api/user/profile');
      if (d.status !== 'success') return;
      S.profile = d;
      $('#userName').textContent = d.full_name;
      $('#ddName').textContent = d.full_name;
      $('#ddDept').textContent = d.department;
      $('#userAvatar').textContent = U.initials(d.full_name);
      const hg = $('#hubGreeting');
      if (hg.dataset.name !== d.full_name) {
        hg.dataset.name = d.full_name; delete hg.dataset.split;
        hg.innerHTML = `Xin chào,<br><em>${esc(d.full_name)}</em>`;
        if (S.view === 'hub') Motion.splitWords(hg);
      }
      Motion.countUp($('#statClasses'), d.stats.total_classes);
      Motion.countUp($('#statExams'), d.stats.total_exams);
      Motion.countUp($('#statGraded'), d.stats.total_graded);
    } catch { /* bỏ qua */ }
  }

  async function logout() {
    try { await api('/api/logout', { method: 'POST' }); } catch { }
    localStorage.removeItem('user_name');
    window.location.replace('/login');
  }

  /* ================= HUB ================= */
  async function loadHub() {
    const now = new Date();
    $('#todayLabel').textContent = now.toLocaleDateString('vi-VN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    loadProfile();
    const [classes, exams] = await Promise.all([api('/api/classes'), api('/api/exams')]);
    S.classes = classes || []; S.exams = exams || [];
    updateCounts();
    Motion.countUp($('#statStudents'), S.classes.reduce((a, c) => a + (c.student_count || 0), 0));
    const nv = S.exams.reduce((a, e) => a + e.variants.length, 0);
    $('#statVariants').textContent = `${nv} mã đề đã sinh`;
    const recent = S.exams.slice(0, 4);
    $('#recentExams').innerHTML = recent.length ? recent.map((e) => `
      <div class="card-hover" data-go="exam-detail" data-arg="${e.id}" style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:var(--cream-50)">
        <div style="min-width:0">
          <div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(e.title)}</div>
          <div class="muted" style="font-size:12px">${esc(e.subject)} · ${e.num_questions} câu · ${e.variants.length} mã đề</div>
        </div>
        <i class="fa-solid fa-chevron-right" style="color:var(--ink-300);font-size:11px"></i>
      </div>`).join('')
      : `<p class="muted" style="font-size:13px">Chưa có bộ đề nào. <a style="color:var(--sage-600);font-weight:600;cursor:pointer" onclick="App.openComposer()">Soạn đề đầu tiên →</a></p>`;
  }

  function updateCounts() {
    $('#navClassCount').textContent = S.classes.length;
    $('#navExamCount').textContent = S.exams.length;
  }

  /* ================= CLASSES ================= */
  async function loadClasses() {
    $('#classGrid').innerHTML = '<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>';
    S.classes = await api('/api/classes') || [];
    updateCounts();
    const sel = $('#semesterFilter');
    const cur = sel.value;
    const sems = [...new Set(S.classes.map((c) => parseSemester(c.academic_year).full))];
    sel.innerHTML = `<option value="ALL">Tất cả học kỳ</option>` + sems.map((s) => `<option>${esc(s)}</option>`).join('');
    if (sems.includes(cur)) sel.value = cur;
    renderClasses();
  }

  function renderClasses() {
    const q = $('#classSearch').value.trim().toLowerCase();
    const sem = $('#semesterFilter').value;
    const list = S.classes.filter((c) =>
      (sem === 'ALL' || parseSemester(c.academic_year).full === sem) &&
      (!q || `${c.name} ${c.subject}`.toLowerCase().includes(q)));
    $('#classCountLabel').textContent = `${list.length} / ${S.classes.length} lớp học`;
    const grid = $('#classGrid');
    if (!S.classes.length) {
      grid.innerHTML = emptyState('fa-solid fa-user-graduate', 'Chưa có lớp học nào', 'Nhập danh sách lớp từ file Excel để bắt đầu quản lý sinh viên và điểm số.',
        `<button class="btn btn-primary" onclick="App.openModal('modalAddClass')"><i class="fa-solid fa-file-import"></i>Nhập lớp đầu tiên</button>`);
      return;
    }
    if (!list.length) { grid.innerHTML = emptyState('fa-solid fa-magnifying-glass', 'Không tìm thấy lớp phù hợp', 'Thử đổi từ khoá hoặc chọn học kỳ khác.'); return; }
    grid.innerHTML = list.map((c) => {
      const s = parseSemester(c.academic_year);
      return `<div class="card card-hover item-card" data-go="class-detail" data-arg="${c.id}">
        <div class="meta"><span class="chip sage">${esc(s.semester)}</span>${s.year ? `<span class="chip outline">${esc(s.year)}</span>` : ''}</div>
        <div><div class="title">${esc(c.name)}</div><p class="muted" style="margin-top:4px;font-size:13px">${esc(c.subject)}</p></div>
        <div class="foot"><span><b>${c.student_count}</b> sinh viên</span><i class="fa-solid fa-arrow-right arrow"></i></div>
      </div>`;
    }).join('');
    U.reveal(grid);
  }
  $('#classSearch').addEventListener('input', renderClasses);
  $('#semesterFilter').addEventListener('change', renderClasses);

  async function openClass(id) {
    const d = await api(`/api/classes/${id}`);
    if (!d || d.status === 'error') { toast(d?.message || 'Không tìm thấy lớp', 'err'); return go('classes'); }
    S.cls = d;
    setCrumbs([{ label: 'Tổng quan', go: 'hub' }, { label: 'Lớp học', go: 'classes' }, { label: d.name }]);
    const s = parseSemester(d.academic_year);
    $('#cdChips').innerHTML = `<span class="chip sage">${esc(s.semester)}</span>${s.year ? `<span class="chip outline">${esc(s.year)}</span>` : ''}`;
    $('#cdName').textContent = d.name;
    $('#cdSubject').textContent = d.subject;
    const pct = (w) => `${Math.round(w * 100)}%`;
    $('#cdInfo').innerHTML = [
      d.credits ? `<span><i class="fa-solid fa-layer-group"></i>${esc(d.credits)} tín chỉ</span>` : '',
      d.lecturer ? `<span><i class="fa-solid fa-chalkboard-user"></i>${esc(d.lecturer)}</span>` : '',
      `<span title="Điểm tổng kết = Điểm QT × ${d.weight_process} + Điểm thi × ${d.weight_exam}"><i class="fa-solid fa-scale-balanced"></i>QT ${pct(d.weight_process)} · Thi ${pct(d.weight_exam)}</span>`,
    ].join('');
    $('#thProcess').textContent = `QT ${pct(d.weight_process)}`;
    $('#thExam').textContent = `Thi ${pct(d.weight_exam)}`;
    // Lớp chưa chấm OMR (điểm nhập từ Excel) thì không cần cột Mã đề
    $('#view-class-detail table.data').classList.toggle('no-variant', !d.students.some((s) => s.variant_code));
    $('#cdExam').innerHTML = d.assigned_exam
      ? `<span class="chip clay" style="cursor:pointer" data-go="exam-detail" data-arg="${d.assigned_exam.id}"><i class="fa-regular fa-file-lines"></i>${esc(d.assigned_exam.title)} · ${d.assigned_exam.num_questions} câu</span>`
      : `<span class="chip"><i class="fa-solid fa-link-slash"></i>Chưa gán đề thi</span>`;
    $('#btnExportExcel').href = `/api/classes/${id}/export`;
    $('#studentSearch').value = '';
    renderStudents();
    renderClassStats();
    show('class-detail');
  }

  function renderStudents() {
    const q = $('#studentSearch').value.trim().toLowerCase();
    const list = S.cls.students.filter((s) => !q || `${s.full_name} ${s.student_code}`.toLowerCase().includes(q));
    $('#studentBody').innerHTML = list.length ? list.map((s, i) => `
      <tr style="--i:${Math.min(i, 30)}">
        <td class="c muted mono" style="font-size:12px">${esc(s.stt || i + 1)}</td>
        <td style="font-weight:500">${esc(s.full_name)}</td>
        <td class="mono" style="font-size:12.5px;color:var(--sage-700)">${esc(s.student_code)}</td>
        <td class="c mono col-variant" style="font-size:12.5px">${esc(s.variant_code || '—')}</td>
        <td class="c num">${fmtNum(s.process_score)}</td>
        <td class="c num">${s.score === null || s.score === undefined ? '<span class="muted" style="font-size:12px">Chưa có</span>' : fmtNum(s.score)}</td>
        <td class="c"><span class="score ${finalClass(s.final_score)}">${s.final_score === null ? '–' : fmtNum(s.final_score)}</span></td>
        <td class="c">${s.letter ? `<span class="grade-letter ${s.letter === 'F' ? 'fail' : ''}">${esc(s.letter)}</span>` : '<span class="muted">–</span>'}</td>
        <td class="c"><button class="icon-btn" title="Chỉnh sửa" onclick="App.editStudent(${s.id})"><i class="fa-solid fa-pen" style="font-size:12px"></i></button></td>
      </tr>`).join('')
      : `<tr><td colspan="9" class="c muted" style="padding:32px">${S.cls.students.length ? 'Không có sinh viên khớp từ khoá.' : 'Lớp chưa có sinh viên.'}</td></tr>`;
  }
  $('#studentSearch').addEventListener('input', renderStudents);

  function renderClassStats() {
    const st = S.cls.students;
    const sum = S.cls.summary;
    const scores = st.map((s) => s.final_score).filter((v) => v !== null && v !== undefined).map(Number);
    $('#cdCount').textContent = st.length;
    $('#cdGraded').textContent = sum.graded;
    $('#cdAvg').textContent = sum.average === null ? '–' : fmtNum(sum.average, 2);
    $('#cdMax').textContent = scores.length ? fmtNum(Math.max(...scores)) : '–';
    $('#cdMin').textContent = scores.length ? fmtNum(Math.min(...scores)) : '–';
    const rate = (n) => (sum.total ? ` · ${(n / sum.total * 100).toLocaleString('vi-VN', { maximumFractionDigits: 1 })}%` : '');
    $('#cdPass').textContent = sum.graded ? `${sum.passed}${rate(sum.passed)}` : '–';
    $('#cdFail').textContent = sum.graded ? `${sum.failed}${rate(sum.failed)}` : '–';
    $('#cdPending').textContent = st.length - sum.graded;
    // Kết luận như phần cuối bảng điểm Excel
    $('#cdVerdict').innerHTML = !st.length ? '<span class="muted">Lớp chưa có sinh viên.</span>'
      : !sum.graded ? `<span class="muted">Chưa có điểm thi. Cộng danh sách gồm <b>${st.length}</b> sinh viên.</span>`
        : `<div class="v-bar"><span class="ok" style="width:${sum.passed / st.length * 100}%"></span><span class="no" style="width:${sum.failed / st.length * 100}%"></span></div>
           <p>Cộng danh sách gồm <b>${st.length}</b> sinh viên: <b class="ok">${sum.passed} đạt</b>${rate(sum.passed)}, <b class="no">${sum.failed} không đạt</b>${rate(sum.failed)}${sum.graded < st.length ? `, ${st.length - sum.graded} chưa có điểm thi` : ''}.</p>`;
    const counts = {};
    st.forEach((s) => { if (s.letter) counts[s.letter] = (counts[s.letter] || 0) + 1; });
    const order = ['A', 'B+', 'B', 'C+', 'C', 'D+', 'D', 'F'];
    const top = order.filter((l) => counts[l]).sort((a, b) => counts[b] - counts[a])[0];
    $('#cdMode').textContent = top ? `${top} (${counts[top]})` : '–';
    $('#cdLetters').innerHTML = scores.length ? order.map((l) => `<span class="grade-letter ${l === 'F' ? 'fail' : ''} ${counts[l] ? '' : 'zero'}">${l}<small>${counts[l] || 0}</small></span>`).join('') : '';
    $('#distNote').textContent = scores.length ? `Phổ điểm tổng kết của ${scores.length} sinh viên.` : 'Chưa có điểm tổng kết.';
    const bins = [0, 0, 0, 0, 0];
    scores.forEach((x) => { bins[Math.min(4, Math.floor(x / 2))]++; });
    const max = Math.max(1, ...bins);
    const labels = ['0–2', '2–4', '4–6', '6–8', '8–10'];
    const colors = ['var(--rose-600)', 'var(--clay-500)', 'var(--gold-500)', 'var(--sage-500)', 'var(--sage-700)'];
    $('#distChart').innerHTML = bins.map((b, i) => `
      <div class="bar"><span class="num">${b || ''}</span><span class="fill" data-h="${(b / max) * 70}" style="height:0;background:${colors[i]}"></span><span class="lab">${labels[i]}</span></div>`).join('');
    requestAnimationFrame(() => $$('#distChart .fill').forEach((f, i) => setTimeout(() => { f.style.height = f.dataset.h + '%'; }, 120 + i * 90)));
    Motion.countUp($('#cdCount'), st.length);
    Motion.countUp($('#cdGraded'), sum.graded);
  }

  function editStudent(id) {
    const s = S.cls.students.find((x) => x.id === id);
    if (!s) return;
    $('#esId').value = s.id;
    $('#esName').value = s.full_name;
    $('#esCode').value = s.student_code;
    $('#esVariant').value = s.variant_code || '';
    $('#esScore').value = s.score ?? '';
    $('#esProcess').value = s.process_score ?? '';
    previewFinal();
    openModal('modalEditStudent');
  }
  // Xem trước điểm tổng kết khi đang gõ (cùng công thức với máy chủ và file Excel)
  function previewFinal() {
    const qt = $('#esProcess').value, thi = $('#esScore').value;
    if (thi === '') { $('#esPreview').textContent = 'Chưa có điểm thi → chưa tính điểm tổng kết.'; return; }
    const f = roundHalfUp((qt === '' ? 0 : +qt) * S.cls.weight_process + (+thi) * S.cls.weight_exam);
    $('#esPreview').innerHTML = `Điểm tổng kết: <b>${fmtNum(f)}</b> · hệ 4: <b>${letterOf(f)}</b> · ${f >= 4 ? '<span style="color:var(--sage-700)">Đạt</span>' : '<span style="color:var(--rose-600)">Không đạt</span>'}`;
  }
  ['#esProcess', '#esScore'].forEach((q) => $(q).addEventListener('input', previewFinal));
  $('#formEditStudent').addEventListener('submit', async (e) => {
    e.preventDefault();
    const sc = $('#esScore').value;
    const d = await api(`/api/students/${$('#esId').value}`, { method: 'PUT', json: {
      full_name: $('#esName').value.trim(), student_code: $('#esCode').value.trim(),
      variant_code: $('#esVariant').value.trim(), score: sc !== '' ? parseFloat(sc) : null,
      process_score: $('#esProcess').value !== '' ? parseFloat($('#esProcess').value) : null } });
    if (d.status === 'success') { closeModal('modalEditStudent'); toast('Đã lưu thông tin sinh viên'); openClass(S.cls.id); }
    else toast(d.message || 'Không lưu được', 'err');
  });

  function openEditClass() {
    $('#ecName').value = S.cls.name || '';
    $('#ecSubject').value = S.cls.subject || '';
    $('#ecYear').value = S.cls.academic_year || '';
    $('#ecCredits').value = S.cls.credits || '';
    $('#ecLecturer').value = S.cls.lecturer || '';
    $('#ecWp').value = S.cls.weight_process;
    $('#ecWe').value = S.cls.weight_exam;
    openModal('modalEditClass');
  }
  $('#formEditClass').addEventListener('submit', async (e) => {
    e.preventDefault();
    const d = await api(`/api/classes/${S.cls.id}`, { method: 'PUT', json: {
      name: $('#ecName').value.trim(), subject: $('#ecSubject').value.trim(), academic_year: $('#ecYear').value.trim(),
      credits: $('#ecCredits').value.trim(), lecturer: $('#ecLecturer').value.trim(),
      weight_process: $('#ecWp').value === '' ? null : parseFloat($('#ecWp').value),
      weight_exam: $('#ecWe').value === '' ? null : parseFloat($('#ecWe').value) } });
    if (d.status === 'success') { closeModal('modalEditClass'); toast('Đã cập nhật lớp'); openClass(S.cls.id); }
    else toast(d.message || 'Không lưu được', 'err');
  });

  async function deleteClass() {
    if (!await confirmBox('Xoá lớp học?', `Lớp “${S.cls.name}” cùng toàn bộ sinh viên và điểm số sẽ bị xoá vĩnh viễn.`, 'Xoá lớp')) return;
    const d = await api(`/api/classes/${S.cls.id}`, { method: 'DELETE' });
    if (d.status === 'success') { toast('Đã xoá lớp'); go('classes'); } else toast('Không xoá được lớp', 'err');
  }

  // Thêm lớp từ Excel
  function bindDrop(zone, input, onFile) {
    input.addEventListener('change', () => input.files[0] && onFile(input.files[0]));
    ['dragenter', 'dragover'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add('drag'); }));
    ['dragleave', 'drop'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove('drag'); }));
    zone.addEventListener('drop', (e) => {
      const f = e.dataTransfer.files[0];
      if (!f) return;
      const dt = new DataTransfer(); dt.items.add(f); input.files = dt.files; onFile(f);
    });
  }
  bindDrop($('#excelDrop'), $('#excelFile'), (f) => { $('#excelLabel').textContent = f.name; });
  $('#formAddClass').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = $('#excelFile').files[0];
    if (!f) return toast('Hãy chọn file Excel trước', 'err');
    const btn = e.submitter; busy(btn, true, 'Đang nhập…');
    const fd = new FormData(); fd.append('file', f);
    try {
      const d = await api('/api/upload-class-excel', { method: 'POST', body: fd });
      if (d.status === 'success') {
        closeModal('modalAddClass');
        const list = d.classes || [{ id: d.class_id }];
        toast(list.length > 1
          ? `Đã nhập ${list.length} lớp: ${list.map((c) => `${c.name} (${c.students} SV)`).join(', ')}`
          : `Đã nhập lớp ${list[0].name || ''}`.trim());
        if (d.skipped && d.skipped.length) setTimeout(() => toast(`Bỏ qua sheet chưa điền: ${d.skipped.join(', ')}`), 600);
        $('#excelFile').value = ''; $('#excelLabel').textContent = 'Kéo thả hoặc bấm để chọn file .xlsx';
        S.classes = [];
        if (list.length > 1) go('classes'); else go('class-detail', list[0].id);
      } else toast(d.message || 'File không đúng mẫu', 'err');
    } catch { toast('Không đọc được file Excel — kiểm tra lại định dạng', 'err'); }
    busy(btn, false);
  });

  /* ================= EXAMS ================= */
  async function loadExams() {
    $('#examGrid').innerHTML = '<div class="skeleton"></div><div class="skeleton"></div>';
    S.exams = await api('/api/exams') || [];
    updateCounts();
    renderExams();
  }

  function renderExams() {
    const q = $('#examSearch').value.trim().toLowerCase();
    const list = S.exams.filter((e) => !q || `${e.title} ${e.subject}`.toLowerCase().includes(q));
    const grid = $('#examGrid');
    if (!S.exams.length) {
      grid.innerHTML = emptyState('fa-regular fa-file-lines', 'Ngân hàng đề đang trống', 'Dán nội dung đề gốc, đánh dấu đáp án đúng — hệ thống sẽ sinh các mã đề hoán vị cho bạn.',
        `<button class="btn btn-primary" onclick="App.openComposer()"><i class="fa-solid fa-feather-pointed"></i>Soạn đề đầu tiên</button>`);
      return;
    }
    if (!list.length) { grid.innerHTML = emptyState('fa-solid fa-magnifying-glass', 'Không tìm thấy đề phù hợp', 'Thử từ khoá khác.'); return; }
    grid.innerHTML = list.map((e) => `
      <div class="card card-hover item-card" data-go="exam-detail" data-arg="${e.id}">
        <div style="display:flex;justify-content:space-between;gap:12px;align-items:flex-start">
          <div><span class="chip clay">${esc(e.subject)}</span><div class="title" style="margin-top:10px">${esc(e.title)}</div></div>
          <i class="fa-solid fa-arrow-right arrow" style="margin-top:6px"></i>
        </div>
        <div class="meta">
          ${e.assigned_classes.length ? e.assigned_classes.map((c) => `<span class="chip sage"><i class="fa-solid fa-user-graduate"></i>${esc(c)}</span>`).join('') : '<span class="chip"><i class="fa-solid fa-link-slash"></i>Chưa gán lớp</span>'}
        </div>
        <div class="variant-pills" data-stop>
          ${e.variants.map((v) => `<a class="variant-pill" data-stop href="/download/${encodeURIComponent(v.docx_filename)}" title="Tải file Word mã ${esc(v.variant_code)}"><i class="fa-regular fa-file-word" style="color:var(--sky-600)"></i>${esc(v.variant_code)}</a>`).join('')}
        </div>
        <div class="foot"><span><b>${e.num_questions}</b> câu · <b>${e.variants.length}</b> mã đề</span>
          <a class="btn btn-sm btn-ghost" data-stop href="/api/exams/${e.id}/download-sheet" target="_blank"><i class="fa-solid fa-table-cells"></i>Phiếu OMR</a></div>
      </div>`).join('');
    U.reveal(grid);
  }
  $('#examSearch').addEventListener('input', renderExams);

  async function openExam(id) {
    const d = await api(`/api/exams/${id}`);
    if (!d || d.status === 'error') { toast(d?.message || 'Không tìm thấy đề', 'err'); return go('exams'); }
    S.exam = d;
    setCrumbs([{ label: 'Tổng quan', go: 'hub' }, { label: 'Đề thi', go: 'exams' }, { label: d.title }]);
    $('#edSubject').textContent = d.subject;
    $('#edTitle').textContent = d.title;
    $('#edNumQ').textContent = d.num_questions;
    $('#edNumV').textContent = d.variants.length;
    $('#edClasses').innerHTML = d.assigned_classes.length
      ? d.assigned_classes.map((c) => `<span class="chip sage">${esc(c)}</span>`).join('')
      : '<span class="chip">Chưa gán lớp nào</span>';
    $('#edSheet').href = `/api/exams/${d.id}/download-sheet`;
    $('#edAssign').onclick = () => openAssign(d.id, d.title);
    $('#edEdit').onclick = () => openComposer(d);
    $('#edDelete').onclick = () => deleteExam(d.id, d.title);

    $('#edVariants').innerHTML = d.variants.map((v) => `
      <div class="card card-pad" style="display:flex;flex-direction:column;gap:14px">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <span class="muted" style="font-size:12px">Mã đề</span>
          <span class="serif" style="font-size:26px;color:var(--sage-700)">${esc(v.variant_code)}</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
          <button class="btn btn-sm btn-primary" onclick="App.preview(${d.id}, '${esc(v.variant_code)}')"><i class="fa-regular fa-eye"></i>Xem</button>
          <a class="btn btn-sm" href="/download/${encodeURIComponent(v.docx_filename)}"><i class="fa-regular fa-file-word"></i>Word</a>
        </div>
      </div>`).join('') || emptyState('fa-solid fa-shuffle', 'Chưa có mã đề', 'Bộ đề này chưa sinh mã đề nào.');

    const sel = $('#edKeySelect');
    sel.innerHTML = d.variants.map((v) => `<option value="${esc(v.variant_code)}">Mã đề ${esc(v.variant_code)}</option>`).join('');
    sel.onchange = renderKey;
    renderKey();
    $('#edRaw').textContent = d.raw_text || '';
    show('exam-detail');
  }

  function renderKey() {
    const v = S.exam.variants.find((x) => x.variant_code === $('#edKeySelect').value);
    const key = v ? v.answer_key : {};
    const nums = Object.keys(key).sort((a, b) => a - b);
    $('#edKeyGrid').innerHTML = nums.length
      ? nums.map((n) => `<div class="key-cell"><div class="n">Câu ${n}</div><div class="a">${esc(key[n])}</div></div>`).join('')
      : '<p class="muted">Chưa có đáp án.</p>';
  }

  async function deleteExam(id, title) {
    if (!await confirmBox('Xoá bộ đề?', `Bộ đề “${title}” và các mã đề đã sinh sẽ bị xoá.`, 'Xoá đề')) return;
    const d = await api(`/api/exams/${id}`, { method: 'DELETE' });
    if (d.status === 'success') { toast('Đã xoá bộ đề'); go('exams'); } else toast('Không xoá được', 'err');
  }

  // Gán lớp
  async function openAssign(examId, title) {
    S.assigningExamId = examId;
    $('#assignSub').textContent = `Chọn các lớp sẽ dùng “${title}”.`;
    const [all, assigned] = await Promise.all([api('/api/classes'), api(`/api/exams/${examId}/assigned-classes`)]);
    $('#assignList').innerHTML = all.length ? all.map((c) => `
      <label style="display:flex;align-items:center;gap:12px;padding:12px 14px;border:1px solid var(--line);border-radius:12px;cursor:pointer;background:var(--cream-50)">
        <input type="checkbox" name="assign" value="${c.id}" ${assigned.includes(c.id) ? 'checked' : ''} style="width:16px;height:16px;accent-color:var(--sage-600)">
        <div style="flex:1;min-width:0"><div style="font-weight:600">${esc(c.name)}</div><div class="muted" style="font-size:12px">${esc(c.subject)} · ${esc(parseSemester(c.academic_year).full)}</div></div>
        <span class="chip">${c.student_count} SV</span>
      </label>`).join('') : '<p class="muted">Chưa có lớp nào. Hãy nhập lớp trước.</p>';
    openModal('modalAssign');
  }
  $('#formAssign').addEventListener('submit', async (e) => {
    e.preventDefault();
    const ids = $$('input[name="assign"]:checked').map((x) => parseInt(x.value, 10));
    const btn = e.submitter; busy(btn, true, 'Đang lưu…');
    const d = await api('/api/exams/assign-classes', { method: 'POST', json: { exam_id: S.assigningExamId, class_ids: ids } });
    busy(btn, false);
    if (d.status === 'success') { closeModal('modalAssign'); toast('Đã cập nhật phân công'); if (S.view === 'exam-detail') openExam(S.assigningExamId); else loadExams(); }
    else toast('Không lưu được phân công', 'err');
  });

  /* ================= COMPOSER ================= */
  // Bộ đọc đề phía trình duyệt — bám theo core/exam_parser.parse_raw_exam_text
  function parseExam(raw) {
    const text = raw.replace(/\r\n/g, '\n').trim();
    if (!text) return [];
    const blocks = text.split(/\n(?=(?:Câu\s*\d+|\d+)[.:)])/i);
    const out = [];
    for (const b0 of blocks) {
      const b = b0.trim();
      const m = b.match(/^(?:Câu\s*)?(\d+)[.:)]\s*([\s\S]*?)(?=\s*\*?[A-D][.:)])/i);
      if (!m) continue;
      const rest = b.slice(m[0].length);
      const re = /(\*?)\s*([A-D])[.:)]\s*([\s\S]*?)(?=\s+\*?[A-D][.:)]|$)/g;
      const opts = []; let o;
      while ((o = re.exec(rest)) && opts.length < 4) { opts.push({ label: o[2], text: o[3].trim().replace(/\n/g, ' '), ok: o[1] === '*' }); if (!o[0]) re.lastIndex++; }
      if (opts.length >= 4) out.push({ num: m[1], q: m[2].trim().replace(/\n/g, ' '), opts });
    }
    return out;
  }

  function renderParsed() {
    const qs = parseExam($('#cpRaw').value);
    const noKey = qs.filter((q) => !q.opts.some((o) => o.ok)).length;
    const multi = qs.filter((q) => q.opts.filter((o) => o.ok).length > 1).length;
    $('#cpCount').textContent = `— ${qs.length} câu`;
    $('#cpWarn').innerHTML = noKey || multi
      ? `<i class="fa-solid fa-triangle-exclamation" style="color:var(--clay-600)"></i> ${noKey ? `${noKey} câu chưa đánh dấu đáp án` : ''}${noKey && multi ? ' · ' : ''}${multi ? `${multi} câu có nhiều hơn 1 đáp án` : ''}`
      : qs.length ? '<i class="fa-solid fa-circle-check" style="color:var(--sage-600)"></i> Đề hợp lệ' : '';
    $('#cpParsed').innerHTML = qs.length ? qs.map((q) => `
      <div class="parse-q ${q.opts.some((o) => o.ok) ? '' : 'warn'}">
        <div class="q"><b>Câu ${esc(q.num)}.</b> ${esc(q.q)}</div>
        <div class="opts">${q.opts.map((o) => `<span class="${o.ok ? 'ok' : ''}">${o.ok ? '✓ ' : ''}${o.label}. ${esc(o.text)}</span>`).join('')}</div>
      </div>`).join('') : '<p class="muted" style="font-size:12.5px">Chưa nhận ra câu hỏi nào. Mỗi câu bắt đầu bằng “Câu 1:” hoặc “1.”, kèm 4 phương án A–D.</p>';
    return qs;
  }
  $('#cpRaw').addEventListener('input', renderParsed);

  function openComposer(exam) {
    const editing = exam && exam.id;
    S.editingExamId = editing ? exam.id : null;
    $('#composerMeta').classList.toggle('hidden', !!editing);
    $('#composerTitle').textContent = editing ? 'Sửa nội dung đề' : 'Soạn đề & sinh mã đề';
    $('#cpSubmit').innerHTML = editing ? '<i class="fa-solid fa-rotate"></i>Lưu & sinh lại mã đề' : '<i class="fa-solid fa-shuffle"></i>Sinh mã đề';
    $('#cpRaw').value = editing ? exam.raw_text : '';
    if (!editing) { $('#cpSubject').value = ''; $('#cpTitle').value = ''; $('#cpCodes').value = '101, 102, 103, 104'; }
    renderParsed();
    openModal('modalComposer');
  }

  $('#formComposer').addEventListener('submit', async (e) => {
    e.preventDefault();
    const qs = renderParsed();
    if (!qs.length) return toast('Chưa nhận diện được câu hỏi nào', 'err');
    const btn = $('#cpSubmit'); busy(btn, true, 'Đang sinh đề…');
    let d;
    try {
      if (S.editingExamId) {
        d = await api(`/api/exams/${S.editingExamId}`, { method: 'PUT', json: { raw_text: $('#cpRaw').value } });
      } else {
        const subject = $('#cpSubject').value.trim(), title = $('#cpTitle').value.trim();
        const codes = $('#cpCodes').value.split(',').map((s) => s.trim()).filter(Boolean);
        if (!subject || !title) { busy(btn, false); return toast('Hãy nhập môn học và tiêu đề', 'err'); }
        if (!codes.length) { busy(btn, false); return toast('Hãy nhập ít nhất một mã đề', 'err'); }
        d = await api('/api/create-variants-exam', { method: 'POST', json: { subject, title, variant_codes: codes, raw_text: $('#cpRaw').value } });
      }
    } catch { d = { status: 'error', message: 'Lỗi kết nối máy chủ' }; }
    busy(btn, false);
    if (d.status === 'success') {
      closeModal('modalComposer');
      toast(S.editingExamId ? 'Đã cập nhật và sinh lại mã đề' : 'Đã sinh các mã đề');
      Motion.confetti(window.innerWidth / 2, window.innerHeight / 2);
      if (S.editingExamId) openExam(S.editingExamId); else go('exams');
    } else toast(d.message || 'Không tạo được đề', 'err');
  });

  /* ================= PREVIEW ================= */
  async function preview(examId, code) {
    const d = await api(`/api/exams/${examId}/variants/${encodeURIComponent(code)}/preview`);
    if (d.status !== 'success') return toast(d.message || 'Không xem trước được', 'err');
    S.preview = d; S.showKey = false;
    const v = (S.exam?.variants || []).find((x) => x.variant_code === code);
    $('#pvDocx').href = v ? `/download/${encodeURIComponent(v.docx_filename)}` : '#';
    $('#pvSub').textContent = `${d.subject} · Mã đề ${d.variant_code} · ${d.questions.length} câu`;
    renderPaper();
    openModal('modalPreview');
    fitPaper();
    $('#pvScroll').scrollTop = 0;
  }

  const fitPaper = () => {
    const scroll = $('#pvScroll');
    if (!scroll.clientWidth) return;
    const style = getComputedStyle(scroll);
    const available = scroll.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    $('#examPaper').style.setProperty('--paper-scale', Math.min(1, Math.max(.1, available / 794)));
  };
  if (window.ResizeObserver) new ResizeObserver(fitPaper).observe($('#pvScroll'));
  window.addEventListener('resize', fitPaper);

  // Nội dung câu hỏi từ server đã được định dạng (có thẻ <sub>/<sup>), nên giữ nguyên HTML ở đây.
  function renderPaper() {
    const d = S.preview;
    $('#pvToggle').innerHTML = S.showKey ? '<i class="fa-regular fa-eye-slash"></i><span>Ẩn đáp án</span>' : '<i class="fa-regular fa-eye"></i><span>Hiện đáp án</span>';
    $('#examPaper').innerHTML = `
      <table class="hdr"><tr>
        <td style="width:50%;text-align:center;vertical-align:top;line-height:1.3;font-size:13px">TRƯỜNG ĐẠI HỌC TÀI NGUYÊN VÀ MÔI TRƯỜNG<br>THÀNH PHỐ HỒ CHÍ MINH<br><b>KHOA KHÍ TƯỢNG, THUỶ VĂN<br>VÀ TÀI NGUYÊN NƯỚC</b></td>
        <td style="width:50%;text-align:center;vertical-align:top;line-height:1.3;font-size:13px"><b>ĐỀ THI KẾT THÚC HỌC PHẦN</b><br><b>HỌC KỲ II NĂM HỌC 2025-2026</b><br><b>Mã đề thi: ${esc(d.variant_code)}</b></td>
      </tr></table>
      <div style="border-bottom:1.5px solid #000;margin:12px 0 14px"></div>
      <p><b>MÔN THI: ${esc(d.subject.toUpperCase())}</b></p>
      <p>Lớp: ${esc(d.class_label)}</p>
      <p><b>Họ tên thí sinh:</b> ...........................................................................................</p>
      <p style="margin-bottom:18px"><b>Số báo danh:</b> ................................................................................................</p>
      ${d.questions.map((q) => `
        <div class="q">
          <p><b>Câu ${q.index}.</b> ${q.question}</p>
          <div class="opts">${q.options.map((o) => `<div class="${S.showKey && o.is_correct ? 'correct' : ''}"><b>${o.label}.</b> ${o.text}</div>`).join('')}</div>
        </div>`).join('')}
      <p style="text-align:center;font-weight:bold;letter-spacing:2px;margin-top:28px">---- HẾT ----</p>`;
  }
  $('#pvToggle').addEventListener('click', () => { S.showKey = !S.showKey; renderPaper(); });

  /* ================= GRADING ================= */
  async function loadGrading(preselect) {
    // Luôn tải lại: lớp có thể vừa được nhập / đổi tên / xoá ở trang khác
    S.classes = await api('/api/classes') || [];
    const sel = $('#gradeClass');
    preselect = preselect || sel.value;
    sel.innerHTML = S.classes.length
      ? S.classes.map((c) => `<option value="${c.id}">${esc(c.name)} — ${esc(c.subject)}</option>`).join('')
      : '<option value="">Chưa có lớp nào</option>';
    if (preselect && S.classes.some((c) => String(c.id) === String(preselect))) sel.value = String(preselect);
    updateGradeHint();
  }
  async function updateGradeHint() {
    const id = $('#gradeClass').value;
    if (!id) { $('#gradeClassHint').textContent = 'Hãy nhập lớp trước khi chấm bài.'; return; }
    const d = await api(`/api/classes/${id}`);
    $('#gradeClassHint').innerHTML = d.assigned_exam
      ? `<i class="fa-solid fa-circle-check" style="color:var(--sage-600)"></i> Đang dùng đề “${esc(d.assigned_exam.title)}” (${d.assigned_exam.num_questions} câu)`
      : `<i class="fa-solid fa-triangle-exclamation" style="color:var(--clay-600)"></i> Lớp này chưa được gán đề — hãy gán đề trước khi chấm.`;
  }
  $('#gradeClass').addEventListener('change', updateGradeHint);


  /* ---------- Chấm nhiều phiếu một lượt ---------- */
  const Q = { items: [], sel: null, running: false, seq: 0 };
  const CONCURRENCY = 3;

  // Thu nhỏ ảnh trong trình duyệt trước khi gửi (nhẹ hơn ~10 lần, máy chủ khỏi giải mã HEIC).
  // Trình duyệt nào không đọc được định dạng (vd HEIC trên Chrome) thì gửi nguyên file.
  async function shrink(file, maxSide = 2200) {
    try {
      const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
      const s = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
      const cv = document.createElement('canvas');
      cv.width = Math.round(bmp.width * s); cv.height = Math.round(bmp.height * s);
      cv.getContext('2d').drawImage(bmp, 0, 0, cv.width, cv.height);
      bmp.close && bmp.close();
      const blob = await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.9));
      return blob ? new File([blob], file.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' }) : file;
    } catch { return file; }
  }

  function addFiles(files) {
    const imgs = [...files].filter((f) => f.type.startsWith('image/') || /\.(heic|heif)$/i.test(f.name));
    if (!imgs.length) return toast('Không có file ảnh nào', 'err');
    imgs.forEach((f) => Q.items.push({ id: ++Q.seq, file: f, upload: null, state: 'wait', data: null, override: {} }));
    renderQueue();
    toast(`Đã thêm ${imgs.length} ảnh vào danh sách`);
  }

  const STATE = {
    wait: ['fa-regular fa-clock', 'Chờ chấm'],
    run: ['spin', 'Đang đọc…'],
    ok: ['fa-solid fa-circle-check', ''],
    ask: ['fa-solid fa-hand-pointer', ''],
    err: ['fa-solid fa-circle-exclamation', ''],
  };

  function itemSub(it) {
    const d = it.data;
    if (it.state === 'ok') return `${esc(d.student_name)} · ${esc(d.student_code)} · mã ${esc(d.variant_code)}`;
    if (it.state === 'ask') return d.missing === 'variant' ? `Cần chọn mã đề (đọc được “${esc(d.read_variant)}”)` : `Cần chọn sinh viên (SBD “${esc(d.read_student_id)}”)`;
    if (it.state === 'err') return esc(d.message);
    return STATE[it.state][1];
  }

  function renderQueue() {
    $('#queueWrap').classList.toggle('hidden', !Q.items.length);
    const n = Q.items.length;
    const done = Q.items.filter((i) => ['ok', 'ask', 'err'].includes(i.state)).length;
    const ok = Q.items.filter((i) => i.state === 'ok').length;
    const ask = Q.items.filter((i) => i.state === 'ask').length;
    const err = Q.items.filter((i) => i.state === 'err').length;
    $('#queueSummary').innerHTML = `${n} phiếu · <span style="color:var(--sage-600)">${ok} đã lưu</span>` +
      (ask ? ` · <span style="color:var(--clay-600)">${ask} cần chọn</span>` : '') +
      (err ? ` · <span style="color:var(--rose-600)">${err} lỗi</span>` : '');
    $('#queueBar').style.width = n ? `${(done / n) * 100}%` : '0';
    $('#queue').innerHTML = Q.items.map((it) => {
      const [ic] = STATE[it.state];
      const icon = ic === 'spin' ? '<span class="spin"></span>' : `<i class="${ic}"></i>`;
      const right = it.state === 'ok' ? `<span class="sc">${esc(it.data.score)}</span>` : it.state === 'ask' && it.data.score !== undefined ? `<span class="sc" style="color:var(--ink-400)">${esc(it.data.score)}</span>` : '';
      return `<div class="q-item ${it.state} ${Q.sel === it.id ? 'sel' : ''}" data-q="${it.id}">
        <span class="st">${icon}</span>
        <div style="min-width:0"><div class="nm">${esc(it.file.name)}</div><div class="sub">${itemSub(it)}</div></div>
        ${right}</div>`;
    }).join('');
    const pending = Q.items.some((i) => i.state === 'wait');
    $('#btnScan').disabled = Q.running || !pending;
    $('#btnScan').querySelector('span').textContent = Q.running ? `Đang chấm ${done}/${n}…` : pending ? `Chấm ${Q.items.filter((i) => i.state === 'wait').length} phiếu` : 'Chấm tất cả';
  }

  $('#queue').addEventListener('click', (e) => {
    const row = e.target.closest('[data-q]');
    if (!row) return;
    const it = Q.items.find((i) => i.id === +row.dataset.q);
    Q.sel = it.id; renderQueue();
    if (it.data) renderScan(it.data, it);
    else $('#scanResult').innerHTML = `<div class="empty" style="border:0;padding:40px 10px;background:none"><h4>${esc(it.file.name)}</h4><p>${it.state === 'run' ? 'Đang đọc phiếu…' : 'Phiếu này chưa được chấm.'}</p></div>`;
  });

  async function scanOne(it) {
    const cid = $('#gradeClass').value;
    it.state = 'run'; renderQueue();
    if (!it.upload) it.upload = await shrink(it.file);
    const fd = new FormData();
    fd.append('class_id', cid); fd.append('sheet_image', it.upload);
    if (it.override.student_code) fd.append('student_code', it.override.student_code);
    if (it.override.variant_code) fd.append('variant_code', it.override.variant_code);
    let d;
    try { d = await api('/api/scan-and-grade', { method: 'POST', body: fd }); }
    catch { d = { status: 'error', message: 'Lỗi kết nối máy chủ' }; }
    it.data = d;
    it.state = d.status === 'success' ? 'ok' : d.status === 'needs_input' ? 'ask' : 'err';
    renderQueue();
    if (Q.sel === it.id || (Q.sel === null && it.state !== 'ok')) { Q.sel = it.id; renderScan(d, it); renderQueue(); }
  }

  async function runQueue() {
    if (Q.running) return;
    if (!$('#gradeClass').value) return toast('Chưa chọn lớp', 'err');
    Q.running = true; renderQueue();
    const t0 = performance.now();
    const todo = () => Q.items.find((i) => i.state === 'wait');
    await Promise.all(Array.from({ length: CONCURRENCY }, async () => {
      let it; while ((it = todo())) await scanOne(it);
    }));
    Q.running = false; renderQueue();
    const ok = Q.items.filter((i) => i.state === 'ok').length;
    const need = Q.items.filter((i) => i.state !== 'ok').length;
    toast(`Chấm xong trong ${((performance.now() - t0) / 1000).toFixed(1)} giây — ${ok} phiếu đã lưu${need ? `, ${need} phiếu cần xem lại` : ''}`);
    if (ok) { const r = $('#queueWrap').getBoundingClientRect(); Motion.confetti(r.left + r.width / 2, r.top); }
    S.classes = [];
  }

  const drop = $('#scanDrop');
  ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('drag'); }));
  ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('drag'); }));
  drop.addEventListener('drop', (e) => addFiles(e.dataTransfer.files));
  $('#scanFile').addEventListener('change', () => { addFiles($('#scanFile').files); $('#scanFile').value = ''; });
  $('#btnClearQueue').addEventListener('click', () => {
    if (Q.running) return toast('Đang chấm, hãy đợi xong rồi xoá', 'err');
    Q.items = []; Q.sel = null; renderQueue();
  });
  $('#gradeClass').addEventListener('change', () => {
    // Đổi lớp → các phiếu chưa lưu được chấm lại theo lớp mới
    Q.items.forEach((i) => { if (i.state !== 'ok') { i.state = 'wait'; i.data = null; i.override = {}; } });
    renderQueue();
  });

  function renderScan(d, it) {
    const box = $('#scanResult');
    if (d.status === 'error') {
      box.innerHTML = `<p class="muted" style="font-size:12px;margin-bottom:8px">${esc(it.file.name)}</p><div class="notice rose"><i class="fa-solid fa-triangle-exclamation" style="margin-top:2px"></i><div><b>Không chấm được phiếu này.</b><br>${esc(d.message)}</div></div>`;
      U.reveal(box); return;
    }
    const saved = d.status === 'success';
    const read = `<p class="muted" style="font-size:12px;margin-top:6px">${esc(it.file.name)} · đọc trên phiếu: SBD <b class="mono">${esc(d.read_student_id)}</b> · mã đề <b class="mono">${esc(d.read_variant)}</b></p>`;
    const head = d.score !== undefined ? `
      <div class="result-head">
        <div><h3 class="section-title">${saved ? esc(d.student_name) : 'Chưa xác định sinh viên'}</h3>
          ${saved ? `<p class="muted" style="font-size:12.5px;margin-top:4px">MSSV <b class="mono" style="color:var(--sage-700)">${esc(d.student_code)}</b> · Mã đề <b class="mono">${esc(d.variant_code)}</b></p>` : ''}
          ${read}</div>
        <div style="text-align:right"><div class="result-score">${esc(d.score)}</div><p class="muted" style="font-size:12px;margin-top:4px">${d.correct_count}/${d.total_questions} câu đúng</p></div>
      </div>` : `<div class="result-head"><div><h3 class="section-title">Cần chọn mã đề</h3>${read}</div></div>`;

    let ask = '';
    if (d.status === 'needs_input') {
      const opts = d.missing === 'variant'
        ? d.variants.map((v) => `<option value="${esc(v)}">Mã đề ${esc(v)}</option>`).join('')
        : d.students.map((s) => `<option value="${esc(s.code)}">${esc(s.name)} — ${esc(s.code)}</option>`).join('');
      ask = `<div class="notice" style="margin-bottom:14px;flex-wrap:wrap">
        <i class="fa-solid fa-hand-pointer" style="margin-top:2px"></i>
        <div style="flex:1;min-width:220px"><b>${esc(d.message)}</b>
          <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
            <select class="select" id="scanPick" style="flex:1;min-width:200px">${opts}</select>
            <button class="btn btn-primary btn-sm" id="scanPickBtn" style="height:38px">${d.missing === 'variant' ? 'Chấm với mã này' : 'Lưu điểm'}</button>
          </div></div></div>`;
    }
    const warns = (d.warnings || []).length
      ? `<div class="notice" style="margin-bottom:14px"><i class="fa-solid fa-circle-info" style="margin-top:2px"></i><div>${d.warnings.map(esc).join('<br>')}</div></div>` : '';
    const grid = d.details ? `<div class="ans-grid" data-lenis-prevent style="max-height:300px;overflow:auto;margin-bottom:14px">
        ${d.details.map((x) => `<div class="ans-cell ${x.is_correct ? 'ok' : 'no'}"><div class="n">Câu ${x.num}</div><b>${esc(x.user_ans)}</b>${x.is_correct ? ' ✓' : ` <span style="opacity:.7">(${esc(x.correct_ans)})</span>`}</div>`).join('')}
      </div>` : '';
    const img = d.image_url ? `<details class="scan-img"><summary><i class="fa-regular fa-image"></i> Xem phiếu đã nhận diện</summary>
        <a href="${esc(d.image_url)}" target="_blank"><img src="${esc(d.image_url)}" alt="Phiếu đã nhận diện" loading="lazy"></a>
        <p class="muted" style="font-size:12px;margin-top:6px">Vòng xanh: ô được tính là đã tô · vòng cam: ô tô mờ, nên kiểm tra lại · vòng đỏ: tô nhiều ô.</p></details>` : '';
    box.innerHTML = head + ask + warns + grid + img;

    const pick = $('#scanPickBtn');
    if (pick) pick.onclick = async () => {
      it.override = { ...it.override, [d.missing === 'variant' ? 'variant_code' : 'student_code']: $('#scanPick').value };
      busy(pick, true);
      await scanOne(it);
      if (it.state === 'ok') toast(`Đã ghi điểm ${it.data.score} cho ${it.data.student_name}`);
    };
    if (saved) Motion.countUp(box.querySelector('.result-score'), d.score, 2);
    U.reveal(box);
  }

  $('#formScan').addEventListener('submit', (e) => { e.preventDefault(); runQueue(); });

  /* ---------- Quét trực tiếp bằng camera ----------
   * Trình duyệt tự tìm 4 ô góc trên từng khung hình (SheetDetect, không cần mạng).
   * Khung đứng yên ~0,5 giây → chụp 1 ảnh nét → gửi chấm như một phiếu trong danh sách.
   * Chấm xong thì đợi rút phiếu ra khỏi khung rồi mới quét tờ tiếp, để không chấm trùng. */
  const CAM = { stream: null, facing: 'environment', timer: 0, phase: 'off', prev: null, steady: 0, lost: 0, count: 0, since: 0, audio: null,
    mode: (() => { try { return localStorage.getItem('cam_mode') || 'auto'; } catch { return 'auto'; } })() };
  const DETECT_SIDE = 480, STEADY_N = 5, MOVE_TOL = 0.008, MIN_AREA = 0.12, FRAME_MS = 90;
  const small = document.createElement('canvas');

  function camStatus(text, cls = '') {
    $('#camStatus').className = 'cam-status ' + cls;
    $('#camStatusText').textContent = text;
  }

  // Tự chụp: giữ yên ~0,5 giây là chụp. Bấm chụp: khung xanh chỉ để ngắm, giảng viên tự bấm nút.
  function camSetMode(mode) {
    CAM.mode = mode;
    try { localStorage.setItem('cam_mode', mode); } catch { /* không lưu được cũng không sao */ }
    $('#cam').classList.toggle('auto', mode === 'auto');
    $$('.cam-mode button').forEach((b) => b.setAttribute('aria-checked', String(b.dataset.mode === mode)));
    CAM.steady = 0; CAM.prev = null;
    if (CAM.phase === 'wait-remove' && mode === 'manual') CAM.phase = 'search';
  }

  function camToast(it) {
    const d = it.data || {};
    const el = document.createElement('div');
    if (it.state === 'ok') {
      el.className = 'cam-toast ok';
      el.innerHTML = `<div class="ic"><i class="fa-solid fa-check"></i></div>
        <div class="tx"><b>Quét thành công · ${esc(d.student_name)}</b>MSSV ${esc(d.student_code)} · mã đề ${esc(d.variant_code)} · ${d.correct_count}/${d.total_questions} câu đúng</div>
        <div class="sc">${esc(d.score)}</div>`;
    } else if (it.state === 'ask') {
      el.className = 'cam-toast ask';
      el.innerHTML = `<div class="ic"><i class="fa-solid fa-hand-pointer"></i></div>
        <div class="tx"><b>${d.missing === 'variant' ? `Không khớp mã đề “${esc(d.read_variant)}”` : `Không có SBD “${esc(d.read_student_id)}” trong lớp`}</b>Đã giữ trong danh sách — đóng camera để chọn tay</div>
        ${d.score !== undefined ? `<div class="sc">${esc(d.score)}</div>` : ''}`;
    } else {
      el.className = 'cam-toast err';
      el.innerHTML = `<div class="ic"><i class="fa-solid fa-triangle-exclamation"></i></div><div class="tx"><b>Chưa đọc được phiếu</b>${esc(d.message || '')}</div>`;
    }
    const box = $('#camToasts');
    box.prepend(el);
    while (box.children.length > 3) box.lastElementChild.remove();
    setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 300); }, it.state === 'ok' ? 3000 : 5000);
  }

  function camMessage(html) {
    $('#camStage').querySelector('.cam-msg')?.remove();
    if (html) $('#camStage').insertAdjacentHTML('beforeend', `<div class="cam-msg"><div>${html}</div></div>`);
  }

  async function camOpen() {
    const cid = $('#gradeClass').value;
    if (!cid) return toast('Hãy chọn lớp trước khi quét', 'err');
    const opt = $('#gradeClass').selectedOptions[0];
    $('#camClass').textContent = opt ? opt.textContent : '';
    $('#cam').hidden = false;
    document.body.style.overflow = 'hidden';
    $('#camToasts').innerHTML = '';
    camSetMode(CAM.mode);
    CAM.count = 0; CAM.since = Q.seq;
    $('#camCount').textContent = 'Chưa chấm phiếu nào';
    camMessage('');
    try { CAM.audio = CAM.audio || new (window.AudioContext || window.webkitAudioContext)(); } catch { /* không có âm thanh cũng được */ }
    if (!navigator.mediaDevices?.getUserMedia) {
      camStatus('Không mở được camera', 'warn');
      return camMessage(`<i class="fa-solid fa-lock"></i><b>Trình duyệt chỉ cho mở camera trên trang HTTPS.</b><br>
        Khi web đã đưa lên mạng (vd Vercel) thì tự có HTTPS. Trên máy tính, mở bằng địa chỉ <span class="mono">localhost</span> cũng được.`);
    }
    await camStart();
  }

  async function camStart() {
    camStop(false);
    camStatus('Đang mở camera…');
    // Trình duyệt hỏi quyền lần đầu: nhắc người dùng nếu chờ lâu
    const askHint = setTimeout(() => camStatus('Trình duyệt đang hỏi quyền dùng camera — hãy bấm “Cho phép”', 'warn'), 3000);
    try {
      CAM.stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: CAM.facing }, width: { ideal: 1920 }, height: { ideal: 1080 } },
      });
    } catch (e) {
      clearTimeout(askHint);
      camStatus('Không mở được camera', 'warn');
      return camMessage(e && e.name === 'NotAllowedError'
        ? '<i class="fa-solid fa-video-slash"></i><b>Bạn đã chặn quyền dùng camera.</b><br>Hãy cho phép camera cho trang này trong cài đặt trình duyệt, rồi mở lại.'
        : '<i class="fa-solid fa-video-slash"></i><b>Không tìm thấy camera.</b><br>Máy không có camera, hoặc camera đang được ứng dụng khác dùng.');
    }
    clearTimeout(askHint);
    if ($('#cam').hidden) { camStop(); return; } // đã đóng trong lúc chờ quyền
    const v = $('#camVideo');
    v.srcObject = CAM.stream;
    await v.play().catch(() => {});
    CAM.phase = 'search'; CAM.prev = null; CAM.steady = 0;
    camStatus(CAM.mode === 'auto' ? 'Đưa phiếu vào khung hình — thấy rõ 4 ô vuông đen ở góc' : 'Căn phiếu vào khung rồi bấm nút chụp');
    camLoop();
  }

  function camStop(hide = true) {
    clearTimeout(CAM.timer);
    if (CAM.stream) CAM.stream.getTracks().forEach((t) => t.stop());
    CAM.stream = null; CAM.phase = 'off';
    const ov = $('#camOverlay'); ov.getContext('2d').clearRect(0, 0, ov.width, ov.height);
    if (hide) {
      $('#cam').hidden = true;
      document.body.style.overflow = '';
      $('#camVideo').srcObject = null;
    }
  }

  // Toạ độ trên video → toạ độ trên màn hình (video hiển thị kiểu object-fit: cover)
  function camMapper(v, ov) {
    const s = Math.max(ov.width / v.videoWidth, ov.height / v.videoHeight);
    const ox = (ov.width - v.videoWidth * s) / 2, oy = (ov.height - v.videoHeight * s) / 2;
    return ([x, y]) => [ox + x * s, oy + y * s];
  }

  function camDraw(quad, progress, color) {
    const v = $('#camVideo'), ov = $('#camOverlay'), dpr = window.devicePixelRatio || 1;
    const W = Math.round(ov.clientWidth * dpr), H = Math.round(ov.clientHeight * dpr);
    if (ov.width !== W || ov.height !== H) { ov.width = W; ov.height = H; }
    const c = ov.getContext('2d');
    c.clearRect(0, 0, W, H);
    if (!quad || !v.videoWidth) return;
    const pts = quad.map(camMapper(v, ov));
    c.lineJoin = 'round';
    c.fillStyle = color.replace('1)', '0.14)');
    c.strokeStyle = color; c.lineWidth = 3 * dpr;
    c.beginPath(); pts.forEach((p, i) => (i ? c.lineTo(...p) : c.moveTo(...p))); c.closePath(); c.fill(); c.stroke();
    pts.forEach((p) => { c.beginPath(); c.arc(p[0], p[1], 7 * dpr, 0, Math.PI * 2); c.fillStyle = color; c.fill(); });
    if (progress > 0) { // vòng tiến độ "giữ yên" ở giữa phiếu
      const cx = pts.reduce((a, p) => a + p[0], 0) / 4, cy = pts.reduce((a, p) => a + p[1], 0) / 4;
      c.lineWidth = 6 * dpr; c.strokeStyle = 'rgba(255,255,255,.35)';
      c.beginPath(); c.arc(cx, cy, 30 * dpr, 0, Math.PI * 2); c.stroke();
      c.strokeStyle = color;
      c.beginPath(); c.arc(cx, cy, 30 * dpr, -Math.PI / 2, -Math.PI / 2 + progress * Math.PI * 2); c.stroke();
    }
  }

  function camDetect() {
    const v = $('#camVideo');
    if (!v.videoWidth) return null;
    const s = DETECT_SIDE / Math.max(v.videoWidth, v.videoHeight);
    const w = Math.round(v.videoWidth * s), h = Math.round(v.videoHeight * s);
    if (small.width !== w || small.height !== h) { small.width = w; small.height = h; }
    const ctx = small.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(v, 0, 0, w, h);
    const r = SheetDetect.find(SheetDetect.grayFrom(ctx, w, h), w, h);
    if (!r) return null;
    return { quad: r.corners.map(([x, y]) => [x / s, y / s]), area: r.area, diag: Math.hypot(v.videoWidth, v.videoHeight) };
  }

  function camLoop() {
    if (CAM.phase === 'off') return;
    const t0 = performance.now();
    let r = null;
    // Đang chấm thì tạm nghỉ dò góc để máy dồn sức nén ảnh và gửi đi
    if (CAM.phase !== 'grading') try { r = camDetect(); } catch (e) { console.error(e); }
    camTick(r);
    CAM.timer = setTimeout(camLoop, Math.max(10, FRAME_MS - (performance.now() - t0)));
  }

  function camTick(r) {
    if (CAM.phase === 'grading') return;
    $('#camShot').classList.toggle('ready', !!r && r.area >= MIN_AREA);
    if (CAM.mode === 'manual') {
      // Chỉ vẽ khung để ngắm, không tự chụp
      if (!r) { camDraw(null); return camStatus('Căn phiếu vào khung — thấy rõ 4 ô vuông đen ở góc'); }
      if (r.area < MIN_AREA) { camDraw(r.quad, 0, 'rgba(231,154,142,1)'); return camStatus('Đưa camera lại gần phiếu hơn', 'warn'); }
      camDraw(r.quad, 0, 'rgba(155,209,168,1)');
      return camStatus('Đã thấy phiếu — bấm nút chụp', 'found');
    }
    if (CAM.phase === 'wait-remove') {
      // Chờ rút phiếu vừa chấm ra (mất dấu vài khung liên tiếp) rồi mới quét tờ mới
      CAM.lost = r ? 0 : CAM.lost + 1;
      camDraw(r && r.quad, 0, 'rgba(155,209,168,1)');
      if (CAM.lost >= 4) { CAM.phase = 'search'; CAM.prev = null; CAM.steady = 0; camStatus('Đưa phiếu tiếp theo vào khung hình'); }
      return;
    }
    if (!r) {
      CAM.prev = null; CAM.steady = 0; camDraw(null);
      return camStatus('Đưa phiếu vào khung hình — thấy rõ 4 ô vuông đen ở góc');
    }
    if (r.area < MIN_AREA) {
      CAM.prev = null; CAM.steady = 0; camDraw(r.quad, 0, 'rgba(231,154,142,1)');
      return camStatus('Đưa camera lại gần phiếu hơn', 'warn');
    }
    const move = CAM.prev ? Math.max(...r.quad.map((p, i) => Math.hypot(p[0] - CAM.prev[i][0], p[1] - CAM.prev[i][1]))) / r.diag : 1;
    CAM.steady = move < MOVE_TOL ? CAM.steady + 1 : 0;
    CAM.prev = r.quad;
    camDraw(r.quad, CAM.steady / STEADY_N, CAM.steady ? 'rgba(155,209,168,1)' : 'rgba(143,193,214,1)');
    if (CAM.steady >= STEADY_N) return camCapture();
    camStatus(CAM.steady ? 'Giữ yên…' : 'Đã thấy phiếu — giữ yên tay', CAM.steady ? 'steady' : 'found');
  }

  function camBeep(ok) {
    try {
      const a = CAM.audio; if (!a) return;
      const o = a.createOscillator(), g = a.createGain();
      o.frequency.value = ok ? 880 : 330; g.gain.value = 0.08;
      o.connect(g); g.connect(a.destination); o.start(); o.stop(a.currentTime + (ok ? 0.12 : 0.25));
    } catch { /* bỏ qua */ }
    if (navigator.vibrate) navigator.vibrate(ok ? 60 : [60, 60, 60]);
  }

  async function camCapture() {
    const v = $('#camVideo');
    if (!v.videoWidth || CAM.phase === 'grading') return;
    CAM.phase = 'grading';
    $('#camShot').disabled = true;
    camStatus('Đang chấm…', 'busy');
    const fl = $('#camFlash'); fl.classList.add('on'); requestAnimationFrame(() => requestAnimationFrame(() => fl.classList.remove('on')));
    const cv = document.createElement('canvas');
    cv.width = v.videoWidth; cv.height = v.videoHeight;
    cv.getContext('2d').drawImage(v, 0, 0);
    const blob = await new Promise((res) => cv.toBlob(res, 'image/jpeg', 0.92));
    const n = Q.items.filter((i) => i.source === 'cam').length + 1;
    const file = new File([blob], `camera_${String(n).padStart(2, '0')}.jpg`, { type: 'image/jpeg' });
    // Khung hình camera đã nhỏ hơn 2200px → gửi luôn, khỏi nén lại lần nữa
    const it = { id: ++Q.seq, file, upload: Math.max(cv.width, cv.height) <= 2200 ? file : null, state: 'wait', data: null, override: {}, source: 'cam' };
    Q.items.push(it);
    await scanOne(it);
    $('#camShot').disabled = false;
    camShowResult(it);
    if (CAM.phase === 'off') return;
    if (CAM.mode === 'manual') {
      CAM.phase = 'search';
      return camStatus(it.state === 'err' ? 'Chưa đọc được — chỉnh lại phiếu rồi chụp lại' : 'Xong! Đưa phiếu tiếp theo rồi bấm chụp', it.state === 'err' ? 'warn' : '');
    }
    CAM.phase = 'wait-remove'; CAM.lost = 0;
    camStatus(it.state === 'err' ? 'Không đọc được — chỉnh lại phiếu rồi giữ yên' : 'Xong! Rút phiếu ra để quét tờ tiếp theo', it.state === 'err' ? 'warn' : '');
    if (it.state === 'err') { CAM.phase = 'search'; CAM.prev = null; CAM.steady = -6; } // thử lại sau ~0,5 giây
  }

  function camShowResult(it) {
    if (it.state === 'ok') CAM.count++;
    camToast(it);
    camBeep(it.state === 'ok');
    const ask = Q.items.filter((i) => i.source === 'cam' && i.id > CAM.since && i.state === 'ask').length;
    $('#camCount').textContent = `Đã lưu ${CAM.count} phiếu` + (ask ? ` · ${ask} cần chọn tay` : '');
  }

  $('#btnCam').addEventListener('click', camOpen);
  $('#camClose').addEventListener('click', () => {
    camStop();
    if (CAM.count) toast(`Đã lưu điểm ${CAM.count} phiếu từ camera`);
    S.classes = [];
  });
  $('#camFlip').addEventListener('click', () => { CAM.facing = CAM.facing === 'environment' ? 'user' : 'environment'; if (CAM.stream) camStart(); });
  $('#camShot').addEventListener('click', () => { if (CAM.stream && CAM.phase !== 'grading') camCapture(); });
  $$('.cam-mode button').forEach((b) => b.addEventListener('click', () => {
    camSetMode(b.dataset.mode);
    if (CAM.stream) camStatus(CAM.mode === 'auto' ? 'Tự chụp: giữ phiếu yên trong khung là chụp' : 'Bấm chụp: căn phiếu rồi bấm nút tròn');
  }));
  document.addEventListener('keydown', (e) => {
    if ($('#cam').hidden) return;
    if (e.key === 'Escape') $('#camClose').click();
    if ((e.key === ' ' || e.key === 'Enter') && !(e.target.closest && e.target.closest('button'))) { e.preventDefault(); $('#camShot').click(); }
  });
  window.addEventListener('popstate', () => { if (!$('#cam').hidden) camStop(); });

  function gradeCurrentClass() { go('grading', S.cls.id); }

  /* ================= PROFILE ================= */
  U.fillDepartments();
  const syncRank = U.bindRankDegree($('#pfRank'), $('#pfDegree'));

  async function openProfile() {
    setUserMenu(false);
    const d = await api('/api/user/profile');
    if (d.status !== 'success') return toast('Không tải được hồ sơ', 'err');
    let name = d.full_name, rank = '', deg = '';
    const m = name.match(/^((?:PGS|GS)\.)?((?:ThS|TS|CN|KS)\.)?\s*(.*)$/);
    if (m) { rank = (m[1] || '').replace('.', ''); deg = (m[2] || '').replace('.', ''); name = m[3]; }
    $('#pfName').textContent = d.full_name;
    $('#pfUser').textContent = '@' + d.username;
    $('#pfAvatar').textContent = U.initials(d.full_name);
    $('#pfRank').value = rank;
    $('#pfDegree').value = deg;
    $('#pfRawName').value = name.trim();
    $('#pfDept').value = d.department;
    $('#pfEmail').value = d.email || '';
    syncRank();
    $('#pfFeedback').className = 'feedback hidden';
    openModal('modalProfile');
  }
  $('#formProfile').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = $('#pfSave'); busy(btn, true, 'Đang lưu…');
    const d = await api('/api/user/profile', { method: 'PUT', json: {
      raw_name: $('#pfRawName').value.trim(), academic_rank: $('#pfRank').value, degree: $('#pfDegree').value,
      department: $('#pfDept').value, email: $('#pfEmail').value.trim() } });
    busy(btn, false);
    if (d.status === 'success') { closeModal('modalProfile'); toast('Đã cập nhật hồ sơ'); loadProfile(); }
    else { const fb = $('#pfFeedback'); fb.className = 'feedback err'; fb.textContent = d.message; }
  });

  async function deleteAccount() {
    if (!await confirmBox('Xoá tài khoản?', 'Tài khoản cùng toàn bộ lớp, sinh viên, điểm và đề thi của bạn sẽ bị xoá vĩnh viễn. Thao tác không thể hoàn tác.', 'Xoá tài khoản')) return;
    const d = await api('/api/user/profile', { method: 'DELETE' });
    if (d.status === 'success') { localStorage.removeItem('user_name'); window.location.replace('/login'); }
    else toast(d.message || 'Không xoá được tài khoản', 'err');
  }

  function openPassword() {
    setUserMenu(false);
    $('#pwOld').value = ''; $('#pwNew').value = '';
    $('#pwFeedback').className = 'feedback hidden';
    openModal('modalPassword');
  }
  $('#formPassword').addEventListener('submit', async (e) => {
    e.preventDefault();
    const d = await api('/api/user/change-password', { method: 'POST', json: { old_password: $('#pwOld').value, new_password: $('#pwNew').value } });
    if (d.status === 'success') { closeModal('modalPassword'); toast('Đã đổi mật khẩu'); }
    else { const fb = $('#pwFeedback'); fb.className = 'feedback err'; fb.textContent = d.message; }
  });

  /* ================= PUBLIC ================= */
  window.App = {
    go, openModal, closeModal, logout, openProfile, openPassword, deleteAccount,
    openComposer, preview, editStudent, openEditClass, deleteClass, gradeCurrentClass,
  };

  // Khởi động theo hash (giữ vị trí khi tải lại trang)
  Motion.blobs();
  Motion.bindTilt();
  Motion.bindMagnet();
  window.addEventListener('resize', () => Motion.moveIndicator($('#nav'), $('#nav .nav-item.active')));
  loadProfile();
  Promise.all([api('/api/classes'), api('/api/exams')]).then(([c, e]) => {
    if (!S.classes.length) S.classes = c || [];
    if (!S.exams.length) S.exams = e || [];
    updateCounts();
  });
  route();
})();
