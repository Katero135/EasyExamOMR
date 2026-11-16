/* EasyExam — bộ hình minh hoạ SVG (vẽ tay bằng mã, dùng màu của theme)
   Gắn vào trang bằng: <div data-illus="hero"></div>
   Các phần tử có class (float, bubble, bar, scanline, pop…) sẽ được GSAP làm chuyển động. */
(function () {
  const C = {
    cream: '#F8F3E8', paper: '#FFFDF8', line: '#E7DFCF', line2: '#D8CDB8',
    ink: '#2E2A24', ink5: '#7A7166', ink3: '#BDB4A6',
    sage: '#4F7262', sage5: '#6A8C7B', sage1: '#E3ECE5',
    clay: '#C27C55', clay1: '#F6E5D8', sky: '#4C6F8C', sky1: '#E2EAF1',
    gold: '#C9A55A', gold1: '#F5ECD4', rose: '#A8473F',
  };

  // Một tờ phiếu trả lời OMR thu nhỏ: rows x 4 ô tròn, tô sẵn theo mẫu `pick`
  function omrSheet(x, y, w, rows, pick, cls = '') {
    const pad = 14, gap = (w - pad * 2 - 18) / 3, rowH = 15;
    let s = `<g class="${cls}" transform="translate(${x} ${y})">
      <rect width="${w}" height="${pad * 2 + 30 + rows * rowH}" rx="8" fill="${C.paper}" stroke="${C.line2}"/>
      <rect x="6" y="6" width="7" height="7" fill="${C.ink}"/><rect x="${w - 13}" y="6" width="7" height="7" fill="${C.ink}"/>
      <rect x="${pad + 4}" y="${pad}" width="${w * 0.45}" height="5" rx="2.5" fill="${C.line2}"/>
      <rect x="${pad + 4}" y="${pad + 10}" width="${w * 0.28}" height="5" rx="2.5" fill="${C.line}"/>`;
    for (let r = 0; r < rows; r++) {
      const cy = pad + 34 + r * rowH;
      s += `<text x="${pad}" y="${cy + 3}" font-size="7" font-family="Be Vietnam Pro, sans-serif" fill="${C.ink3}">${r + 1}</text>`;
      for (let c = 0; c < 4; c++) {
        const filled = pick[r % pick.length] === c;
        s += `<circle cx="${pad + 18 + c * gap}" cy="${cy}" r="4.6" fill="${filled ? C.ink : 'none'}" stroke="${filled ? C.ink : C.ink3}" stroke-width="1.2" ${filled ? 'class="bubble"' : ''}/>`;
      }
    }
    return s + '</g>';
  }

  function textLines(x, y, w, n, color = C.line) {
    let s = '';
    for (let i = 0; i < n; i++) s += `<rect x="${x}" y="${y + i * 11}" width="${w * (i % 3 === 2 ? .55 : i % 2 ? .82 : 1)}" height="5" rx="2.5" fill="${color}"/>`;
    return s;
  }

  const sparkle = (x, y, s, color, cls = 'twinkle') =>
    `<path class="${cls}" transform="translate(${x} ${y}) scale(${s})" d="M0 -10 C1 -3 3 -1 10 0 C3 1 1 3 0 10 C-1 3 -3 1 -10 0 C-3 -1 -1 -3 0 -10Z" fill="${color}"/>`;

  const leaf = (d, color) => `<path d="${d}" fill="${color}"/>`;

  function plant(x, y, s = 1) {
    return `<g class="sway" transform="translate(${x} ${y}) scale(${s})" style="transform-origin:${x}px ${y + 40 * s}px">
      ${leaf('M20 40 C 4 30 2 12 12 0 C 18 14 22 26 20 40Z', C.sage5)}
      ${leaf('M22 40 C 30 24 44 18 52 20 C 46 32 34 40 22 40Z', C.sage)}
      ${leaf('M20 40 C 10 30 -8 28 -12 32 C -4 40 10 42 20 40Z', '#86A595')}
      <path d="M2 40 h38 l-5 26 h-28z" fill="${C.clay}"/><rect x="0" y="38" width="42" height="7" rx="3" fill="#B06E49"/>
    </g>`;
  }

  const ILL = {};

  /* ---------- Tổng quan: bàn làm việc của giảng viên ---------- */
  ILL.hero = () => `
  <svg viewBox="0 0 420 300" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Bàn làm việc với đề thi, phiếu trả lời và biểu đồ điểm">
    <ellipse cx="215" cy="278" rx="185" ry="14" fill="${C.ink}" opacity=".06"/>
    <circle class="float-slow" cx="330" cy="70" r="58" fill="${C.sage1}"/>
    <circle class="float-slow" cx="88" cy="96" r="34" fill="${C.clay1}"/>

    <!-- màn hình laptop với biểu đồ -->
    <g class="float-a">
      <rect x="196" y="74" width="170" height="114" rx="10" fill="${C.ink}"/>
      <rect x="204" y="82" width="154" height="98" rx="5" fill="${C.paper}"/>
      <rect x="214" y="92" width="60" height="6" rx="3" fill="${C.line2}"/>
      <g transform="translate(0 0)">
        <rect class="bar" x="220" y="128" width="16" height="42" rx="3" fill="${C.sage5}"/>
        <rect class="bar" x="244" y="112" width="16" height="58" rx="3" fill="${C.sage}"/>
        <rect class="bar" x="268" y="140" width="16" height="30" rx="3" fill="${C.gold}"/>
        <rect class="bar" x="292" y="104" width="16" height="66" rx="3" fill="${C.sage}"/>
        <rect class="bar" x="316" y="124" width="16" height="46" rx="3" fill="${C.clay}"/>
      </g>
      <rect x="214" y="171" width="128" height="1.5" fill="${C.line2}"/>
      <path d="M180 188 h202 l-14 14 h-174z" fill="#4A443B"/>
    </g>

    <!-- chồng đề thi -->
    <g class="float-b">
      <rect x="44" y="146" width="128" height="104" rx="8" fill="${C.cream}" stroke="${C.line2}" transform="rotate(-7 108 198)"/>
      <rect x="50" y="140" width="128" height="104" rx="8" fill="${C.paper}" stroke="${C.line2}" transform="rotate(-2 114 192)"/>
      <g transform="rotate(-2 114 192)">
        <rect x="64" y="154" width="58" height="7" rx="3.5" fill="${C.clay}"/>
        ${textLines(64, 172, 98, 6)}
        <rect x="140" y="152" width="28" height="14" rx="4" fill="${C.sage1}"/>
        <text x="154" y="162" text-anchor="middle" font-size="8" font-weight="700" font-family="Be Vietnam Pro, sans-serif" fill="${C.sage}">101</text>
      </g>
    </g>

    <!-- phiếu OMR -->
    ${omrSheet(230, 196, 92, 4, [1, 3, 0, 2], 'float-c')}

    <!-- bút chì -->
    <g class="pencil" transform="translate(330 214) rotate(-35)">
      <rect x="0" y="0" width="64" height="10" rx="2" fill="${C.gold}"/>
      <rect x="0" y="0" width="10" height="10" rx="2" fill="${C.clay}"/>
      <rect x="10" y="0" width="5" height="10" fill="${C.line2}"/>
      <path d="M64 0 l12 5 l-12 5z" fill="#E9D9B8"/><path d="M72 3.3 l4 1.7 l-4 1.7z" fill="${C.ink}"/>
    </g>

    ${plant(372, 186, .95)}

    <!-- huy hiệu nổi -->
    <g class="pop"><circle cx="186" cy="56" r="17" fill="${C.sage}"/><path d="M178 56 l6 6 l11 -12" stroke="#fff" stroke-width="3.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>
    <g class="pop"><rect x="18" y="200" width="44" height="26" rx="13" fill="${C.paper}" stroke="${C.line2}"/><text x="40" y="217" text-anchor="middle" font-size="12" font-weight="800" font-family="Be Vietnam Pro, sans-serif" fill="${C.sage}">9.5</text></g>
    <!-- mũ tốt nghiệp -->
    <g class="float-a" transform="translate(98 34)">
      <path d="M0 18 L34 4 L68 18 L34 32Z" fill="${C.ink}"/><path d="M14 24 v14 c0 6 40 6 40 0 v-14 l-20 8z" fill="#4A443B"/>
      <path d="M62 20 v16" stroke="${C.gold}" stroke-width="2"/><circle cx="62" cy="38" r="3" fill="${C.gold}"/>
    </g>
    ${sparkle(40, 140, .8, C.gold)}${sparkle(400, 130, .6, C.sage5)}${sparkle(160, 22, .55, C.clay)}
  </svg>`;

  /* ---------- Lớp học: bảng đen + học sinh ---------- */
  ILL.classes = () => `
  <svg viewBox="0 0 200 130" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle class="float-slow" cx="150" cy="40" r="34" fill="${C.sage1}"/>
    <g class="float-a">
      <rect x="22" y="14" width="118" height="74" rx="6" fill="${C.sage}"/>
      <rect x="28" y="20" width="106" height="62" rx="3" fill="#3F5E4E"/>
      <path d="M38 40 q10 -10 20 0 t20 0" stroke="#E3ECE5" stroke-width="2" fill="none" stroke-linecap="round"/>
      <text x="40" y="66" font-size="11" font-family="Be Vietnam Pro, sans-serif" font-weight="700" fill="#F5ECD4">A + B = ?</text>
      <rect x="110" y="86" width="22" height="4" rx="2" fill="${C.gold}"/>
    </g>
    ${[0, 1, 2].map((i) => `<g class="pop" transform="translate(${56 + i * 40} ${92})">
      <circle cx="12" cy="8" r="8" fill="${[C.clay, C.sky, C.gold][i]}"/>
      <path d="M-2 34 c0 -14 28 -14 28 0z" fill="${[C.clay1, C.sky1, C.gold1][i]}" stroke="${[C.clay, C.sky, C.gold][i]}" stroke-width="1.5"/>
    </g>`).join('')}
    ${sparkle(176, 92, .55, C.gold)}${sparkle(14, 100, .45, C.sage5)}
  </svg>`;

  /* ---------- Đề thi: đảo đề ---------- */
  ILL.exams = () => `
  <svg viewBox="0 0 200 130" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle class="float-slow" cx="52" cy="44" r="34" fill="${C.clay1}"/>
    <g class="shuffle-a"><rect x="36" y="22" width="62" height="84" rx="6" fill="${C.paper}" stroke="${C.line2}"/>
      <rect x="44" y="32" width="30" height="6" rx="3" fill="${C.clay}"/>${textLines(44, 46, 44, 5)}
      <text x="86" y="100" text-anchor="end" font-size="9" font-weight="700" font-family="Be Vietnam Pro, sans-serif" fill="${C.clay}">101</text></g>
    <g class="shuffle-b"><rect x="104" y="22" width="62" height="84" rx="6" fill="${C.paper}" stroke="${C.line2}"/>
      <rect x="112" y="32" width="30" height="6" rx="3" fill="${C.sage}"/>${textLines(112, 46, 44, 5)}
      <text x="154" y="100" text-anchor="end" font-size="9" font-weight="700" font-family="Be Vietnam Pro, sans-serif" fill="${C.sage}">102</text></g>
    <g class="spin-slow" style="transform-origin:101px 64px">
      <circle cx="101" cy="64" r="15" fill="${C.ink}"/>
      <path d="M93 60 h12 l-3 -3 M109 68 h-12 l3 3" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    ${sparkle(178, 30, .6, C.gold)}${sparkle(20, 110, .45, C.sage5)}
  </svg>`;

  /* ---------- Chấm bài: điện thoại quét phiếu ---------- */
  ILL.grading = () => `
  <svg viewBox="0 0 200 130" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle class="float-slow" cx="140" cy="48" r="36" fill="${C.sky1}"/>
    ${omrSheet(24, 20, 78, 4, [2, 0, 3, 1])}
    <g class="float-a">
      <rect x="96" y="12" width="62" height="108" rx="12" fill="${C.ink}"/>
      <rect x="101" y="20" width="52" height="92" rx="7" fill="${C.paper}"/>
      <rect x="108" y="30" width="38" height="50" rx="3" fill="none" stroke="${C.sky}" stroke-width="1.6" stroke-dasharray="4 3"/>
      <rect class="scanline" x="108" y="32" width="38" height="2.5" rx="1" fill="${C.sky}" opacity=".85"/>
      <rect x="110" y="88" width="34" height="14" rx="7" fill="${C.sage}"/>
      <text x="127" y="98" text-anchor="middle" font-size="8" font-weight="800" font-family="Be Vietnam Pro, sans-serif" fill="#fff">8.75</text>
    </g>
    <g class="pop"><circle cx="168" cy="96" r="12" fill="${C.sage}"/><path d="M162 96 l4 4 l8 -8" stroke="#fff" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>
    ${sparkle(184, 24, .55, C.gold)}
  </svg>`;

  /* ---------- Trạng thái trống: sách mở ---------- */
  ILL.empty = () => `
  <svg viewBox="0 0 160 110" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <ellipse cx="80" cy="98" rx="58" ry="6" fill="${C.ink}" opacity=".06"/>
    <circle class="float-slow" cx="80" cy="48" r="40" fill="${C.sage1}"/>
    <g class="float-a">
      <path d="M80 34 C 64 24 40 24 26 30 V 86 C 40 80 64 80 80 90Z" fill="${C.paper}" stroke="${C.line2}"/>
      <path d="M80 34 C 96 24 120 24 134 30 V 86 C 120 80 96 80 80 90Z" fill="${C.paper}" stroke="${C.line2}"/>
      <path d="M80 34 V 90" stroke="${C.line2}"/>
      ${textLines(36, 42, 34, 4)}${textLines(90, 42, 34, 4)}
    </g>
    ${sparkle(30, 20, .6, C.gold)}${sparkle(136, 16, .5, C.clay)}${sparkle(142, 70, .4, C.sage5)}
  </svg>`;

  /* ---------- Đăng nhập: cảnh lớn ---------- */
  ILL.login = () => `
  <svg viewBox="0 0 460 360" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <ellipse cx="230" cy="338" rx="200" ry="14" fill="${C.ink}" opacity=".06"/>
    <circle class="float-slow" cx="330" cy="110" r="88" fill="#fff" opacity=".55"/>
    <circle class="float-slow" cx="110" cy="230" r="60" fill="${C.clay1}" opacity=".8"/>
    <!-- chồng sách -->
    <g class="float-b">
      <rect x="40" y="282" width="150" height="22" rx="4" fill="${C.sage}"/><rect x="50" y="288" width="120" height="3" fill="#ffffff55"/>
      <rect x="54" y="260" width="130" height="22" rx="4" fill="${C.clay}"/><rect x="62" y="266" width="100" height="3" fill="#ffffff55"/>
      <rect x="46" y="238" width="140" height="22" rx="4" fill="${C.sky}"/><rect x="56" y="244" width="110" height="3" fill="#ffffff55"/>
      <g transform="translate(78 196)">
        <path d="M0 18 L40 2 L80 18 L40 34Z" fill="${C.ink}"/><path d="M16 25 v16 c0 7 48 7 48 0 v-16 l-24 9z" fill="#4A443B"/>
        <path d="M74 20 v18" stroke="${C.gold}" stroke-width="2.4"/><circle cx="74" cy="40" r="3.5" fill="${C.gold}"/>
      </g>
    </g>
    <!-- phiếu OMR lớn -->
    ${omrSheet(214, 90, 170, 9, [1, 3, 0, 2, 2, 1, 3, 0, 1], 'float-a')}
    <!-- bút chì -->
    <g class="pencil" transform="translate(360 250) rotate(-40)">
      <rect x="0" y="0" width="86" height="13" rx="2" fill="${C.gold}"/><rect x="0" y="0" width="13" height="13" rx="2" fill="${C.clay}"/>
      <rect x="13" y="0" width="6" height="13" fill="${C.line2}"/>
      <path d="M86 0 l15 6.5 l-15 6.5z" fill="#E9D9B8"/><path d="M96 4.3 l5 2.2 l-5 2.2z" fill="${C.ink}"/>
    </g>
    <!-- thẻ điểm -->
    <g class="pop"><rect x="300" y="40" width="110" height="46" rx="12" fill="${C.paper}" stroke="${C.line2}"/>
      <circle cx="322" cy="63" r="11" fill="${C.sage}"/><path d="M316 63 l4 4 l8 -8" stroke="#fff" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
      <text x="340" y="60" font-size="9" font-family="Be Vietnam Pro, sans-serif" fill="${C.ink5}">Điểm</text>
      <text x="340" y="75" font-size="15" font-weight="800" font-family="Be Vietnam Pro, sans-serif" fill="${C.ink}">9.25</text></g>
    <g class="pop"><rect x="150" y="120" width="70" height="30" rx="15" fill="${C.ink}"/>
      <text x="185" y="139" text-anchor="middle" font-size="11" font-weight="700" font-family="Be Vietnam Pro, sans-serif" fill="#fff">Mã 101</text></g>
    ${plant(406, 274, 1)}
    ${sparkle(60, 120, 1, C.gold)}${sparkle(430, 180, .7, C.sage5)}${sparkle(250, 40, .6, C.clay)}${sparkle(200, 300, .5, C.gold)}
  </svg>`;

  // Gắn hình vào các phần tử có data-illus
  function mount(root = document) {
    root.querySelectorAll('[data-illus]').forEach((el) => {
      if (el.dataset.mounted) return;
      const fn = ILL[el.dataset.illus];
      if (fn) { el.innerHTML = fn(); el.dataset.mounted = '1'; window.Motion && Motion.animateIllus(el); }
    });
  }

  window.Illus = { get: (k) => (ILL[k] ? ILL[k]() : ''), mount };
})();
