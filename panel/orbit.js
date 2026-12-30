/* Interactive Concentric Orbital Radar Canvas for Repo Orbit */
(function () {
  const HEALTH_COLORS = {
    dark: {
      conflict: '#f43f5e',
      dirty: '#f59e0b',
      unsynced: '#a78bfa',
      clean: '#34d399',
      dormant: '#64748b',
      ring: 'rgba(148, 163, 184, 0.14)',
      ringText: 'rgba(148, 163, 184, 0.58)',
      cross: 'rgba(148, 163, 184, 0.06)',
      sweep: 'rgba(56, 189, 248, 0.09)',
      hubFill: 'rgba(13, 19, 34, 0.92)',
      hubStroke: 'rgba(56, 189, 248, 0.45)',
      label: '#e2e8f0',
      labelBg: 'rgba(7, 11, 20, 0.72)',
      moon: '#38bdf8',
      star: 'rgba(226, 232, 240, 0.25)',
    },
    light: {
      conflict: '#e11d48',
      dirty: '#d97706',
      unsynced: '#7c3aed',
      clean: '#059669',
      dormant: '#94a3b8',
      ring: 'rgba(15, 23, 42, 0.11)',
      ringText: 'rgba(71, 85, 105, 0.72)',
      cross: 'rgba(15, 23, 42, 0.05)',
      sweep: 'rgba(2, 132, 199, 0.08)',
      hubFill: 'rgba(255, 255, 255, 0.96)',
      hubStroke: 'rgba(2, 132, 199, 0.42)',
      label: '#0f172a',
      labelBg: 'rgba(255, 255, 255, 0.82)',
      moon: '#0284c7',
      star: 'rgba(15, 23, 42, 0.09)',
    },
  };

  function hashStr(s) {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return (h >>> 0) / 4294967295;
  }

  class OrbitRadar {
    constructor(canvas, opts) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.onHover = opts.onHover || (() => {});
      this.onSelect = opts.onSelect || (() => {});
      this.theme = 'dark';
      this.ringLabels = ['<24h', '1–7d', '7–30d', '30d+'];
      this.repos = [];
      this.nodes = [];
      this.selectedPath = '';
      this.hoveredNode = null;
      this.width = 600;
      this.height = 420;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.stars = Array.from({ length: 56 }, (_, i) => ({
        x: hashStr('sx' + i),
        y: hashStr('sy' + i),
        r: 0.6 + hashStr('sr' + i) * 1.1,
        a: 0.25 + hashStr('sa' + i) * 0.55,
      }));
      this._raf = 0;
      this._t0 = performance.now();

      this._bindEvents();
      this.resize();
      this._loop();
    }

    setTheme(theme) {
      this.theme = theme === 'light' ? 'light' : 'dark';
    }

    setRingLabels(labels) {
      if (Array.isArray(labels) && labels.length === 4) {
        this.ringLabels = labels;
      }
    }

    setSelected(path) {
      this.selectedPath = path || '';
    }

    setRepos(repos) {
      this.repos = Array.isArray(repos) ? repos : [];
      this._layout();
    }

    resize() {
      const rect = this.canvas.parentElement.getBoundingClientRect();
      this.width = Math.max(260, Math.floor(rect.width));
      this.height = Math.max(220, Math.floor(rect.height));
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.canvas.width = Math.floor(this.width * this.dpr);
      this.canvas.height = Math.floor(this.height * this.dpr);
      this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      this._layout();
    }

    _ringRadii() {
      const maxR = Math.min(this.width, this.height) * 0.44;
      const hubR = Math.max(24, Math.min(36, maxR * 0.16));
      const span = maxR - hubR;
      return {
        cx: this.width / 2,
        cy: this.height / 2,
        hubR,
        maxR,
        rings: [
          hubR + span * 0.25,
          hubR + span * 0.50,
          hubR + span * 0.75,
          hubR + span * 0.98,
        ],
      };
    }

    _layout() {
      const { cx, cy, rings } = this._ringRadii();
      const buckets = [[], [], [], []];
      for (const r of this.repos) {
        const idx = Math.max(0, Math.min(3, Number(r.orbit_ring ?? 3)));
        buckets[idx].push(r);
      }

      const nodes = [];
      buckets.forEach((list, ringIdx) => {
        if (!list.length) return;
        // Sort deterministically by hash so planets stay stable across refreshes
        const ordered = [...list].sort((a, b) => hashStr(a.path) - hashStr(b.path));
        const baseR = rings[ringIdx];
        const step = (Math.PI * 2) / ordered.length;
        const phase = ringIdx * 0.72 + 0.35;

        ordered.forEach((repo, i) => {
          const jitter = ordered.length > 1 ? (hashStr(repo.name + ringIdx) - 0.5) * Math.min(0.24, step * 0.26) : 0;
          const angle = phase + i * step + jitter;
          const radialOffset = ordered.length > 10 ? ((i % 2 === 0 ? -1 : 1) * 9) : 0;
          const dist = Math.max(36, baseR + radialOffset);
          const commits = Number(repo.commits_14d || 0);
          const radius = Math.max(6.5, Math.min(15.5, 6.5 + Math.log2(commits + 1) * 2.2));
          nodes.push({
            repo,
            ringIdx,
            angle,
            dist,
            x: cx + Math.cos(angle) * dist,
            y: cy + Math.sin(angle) * dist,
            r: radius,
          });
        });
      });

      this.nodes = nodes;
    }

    _hitTest(mx, my) {
      let best = null;
      let bestD = Infinity;
      for (const n of this.nodes) {
        const dx = mx - n.x;
        const dy = my - n.y;
        const d = Math.hypot(dx, dy);
        if (d <= n.r + 10 && d < bestD) {
          best = n;
          bestD = d;
        }
      }
      return best;
    }

    _bindEvents() {
      const ro = new ResizeObserver(() => this.resize());
      ro.observe(this.canvas.parentElement);

      this.canvas.addEventListener('mousemove', (e) => {
        const rect = this.canvas.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const hit = this._hitTest(mx, my);
        this.hoveredNode = hit;
        this.canvas.style.cursor = hit ? 'pointer' : 'default';
        this.onHover(hit ? hit.repo : null, e.clientX, e.clientY);
      });

      this.canvas.addEventListener('mouseleave', () => {
        this.hoveredNode = null;
        this.canvas.style.cursor = 'default';
        this.onHover(null, 0, 0);
      });

      this.canvas.addEventListener('click', (e) => {
        const rect = this.canvas.getBoundingClientRect();
        const hit = this._hitTest(e.clientX - rect.left, e.clientY - rect.top);
        if (hit) {
          this.selectedPath = hit.repo.id || hit.repo.path;
          this.onSelect(hit.repo);
        }
      });
    }

    _loop() {
      const draw = (now) => {
        this._render((now - this._t0) / 1000);
        this._raf = requestAnimationFrame(draw);
      };
      this._raf = requestAnimationFrame(draw);
    }

    _render(t) {
      const ctx = this.ctx;
      const pal = HEALTH_COLORS[this.theme];
      const { cx, cy, hubR, maxR, rings } = this._ringRadii();

      ctx.clearRect(0, 0, this.width, this.height);

      // Subtle starfield
      for (const st of this.stars) {
        ctx.fillStyle = pal.star;
        ctx.globalAlpha = st.a * (0.75 + 0.25 * Math.sin(t * 0.9 + st.x * 12));
        ctx.beginPath();
        ctx.arc(st.x * this.width, st.y * this.height, st.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;

      // Subtle crosshair axes
      ctx.strokeStyle = pal.cross;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(cx - maxR - 14, cy);
      ctx.lineTo(cx + maxR + 14, cy);
      ctx.moveTo(cx, cy - maxR - 14);
      ctx.lineTo(cx, cy + maxR + 14);
      ctx.stroke();

      // Rotating radar sweep sector
      const sweepAngle = (t * 0.28) % (Math.PI * 2);
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(sweepAngle);
      const grad = ctx.createRadialGradient(0, 0, hubR, 0, 0, maxR);
      grad.addColorStop(0, 'rgba(56, 189, 248, 0)');
      grad.addColorStop(1, pal.sweep);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.arc(0, 0, maxR, -0.32, 0);
      ctx.closePath();
      ctx.fill();
      ctx.restore();

      // Concentric orbital rings + labels
      ctx.font = '500 10.5px system-ui, -apple-system, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      rings.forEach((r, idx) => {
        ctx.strokeStyle = pal.ring;
        ctx.lineWidth = 1;
        ctx.setLineDash(idx === 3 ? [4, 5] : []);
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);

        ctx.fillStyle = pal.ringText;
        ctx.fillText(this.ringLabels[idx], cx, cy - r - 9);
      });

      // Central observatory hub
      ctx.fillStyle = pal.hubFill;
      ctx.strokeStyle = pal.hubStroke;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(cx, cy, hubR, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = pal.label;
      ctx.font = '600 14px system-ui, -apple-system, sans-serif';
      ctx.fillText(String(this.repos.length), cx, cy - 3);
      ctx.fillStyle = pal.ringText;
      ctx.font = '500 9.5px system-ui, -apple-system, sans-serif';
      ctx.fillText('REPOS', cx, cy + 10);

      // Planets (repos) & orbiting moons (worktrees)
      const showAllLabels = this.nodes.length <= 22;
      for (const n of this.nodes) {
        const repo = n.repo;
        const color = pal[repo.health] || pal.clean;
        const isHovered = this.hoveredNode === n;
        const isSelected = this.selectedPath && (repo.id || repo.path) === this.selectedPath;

        // Pulsing halo for dirty/conflict or hovered/selected
        if (repo.health === 'conflict' || repo.health === 'dirty' || isHovered || isSelected) {
          const pulse = isHovered || isSelected ? 1.0 : 0.65 + 0.35 * Math.sin(t * 2.8 + n.angle * 3);
          const auraR = n.r + (isHovered || isSelected ? 11 : 7) * pulse;
          const aura = ctx.createRadialGradient(n.x, n.y, n.r * 0.4, n.x, n.y, auraR);
          aura.addColorStop(0, color + '55');
          aura.addColorStop(1, color + '00');
          ctx.fillStyle = aura;
          ctx.beginPath();
          ctx.arc(n.x, n.y, auraR, 0, Math.PI * 2);
          ctx.fill();
        }

        // Orbiting satellite moons for git worktrees
        const wts = Array.isArray(repo.worktrees) ? repo.worktrees : [];
        if (wts.length > 0) {
          const moonOrbitR = n.r + 6.5;
          ctx.strokeStyle = pal.ring;
          ctx.lineWidth = 0.8;
          ctx.beginPath();
          ctx.arc(n.x, n.y, moonOrbitR, 0, Math.PI * 2);
          ctx.stroke();

          wts.slice(0, 6).forEach((wt, wi) => {
            const ma = t * 0.7 + (wi * Math.PI * 2) / Math.min(6, wts.length);
            const mx = n.x + Math.cos(ma) * moonOrbitR;
            const my = n.y + Math.sin(ma) * moonOrbitR;
            ctx.fillStyle = wt.dirty > 0 ? pal.dirty : pal.moon;
            ctx.beginPath();
            ctx.arc(mx, my, 2.3, 0, Math.PI * 2);
            ctx.fill();
          });
        }

        // Planet core
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(n.x, n.y, isHovered ? n.r + 1.5 : n.r, 0, Math.PI * 2);
        ctx.fill();

        // Selection ring
        if (isSelected || isHovered) {
          ctx.strokeStyle = pal.label;
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.arc(n.x, n.y, n.r + 4.5, 0, Math.PI * 2);
          ctx.stroke();
        }

        // Label
        const shouldLabel =
          showAllLabels || isHovered || isSelected || repo.health === 'conflict' || repo.health === 'dirty' || n.ringIdx === 0;
        if (shouldLabel) {
          const text = repo.name.length > 18 ? repo.name.slice(0, 17) + '…' : repo.name;
          ctx.font = `${isHovered || isSelected ? '600' : '500'} 11px system-ui, -apple-system, sans-serif`;
          const tw = ctx.measureText(text).width;
          const ly = n.y + n.r + 13;
          ctx.fillStyle = pal.labelBg;
          const rx = n.x - tw / 2 - 4;
          const ry = ly - 7;
          ctx.beginPath();
          ctx.roundRect(rx, ry, tw + 8, 14, 4);
          ctx.fill();
          ctx.fillStyle = pal.label;
          ctx.fillText(text, n.x, ly);
        }
      }
    }
  }

  window.RepoOrbitRadar = OrbitRadar;
})();
