/* Repo Orbit Panel Controller */
(function () {
  const I18N = {
    en: {
      title: 'Repo Orbit',
      subtitle: 'Git Workspace Radar',
      'filter.all': 'All',
      'filter.dirty': 'Dirty',
      'filter.unsynced': 'Unsynced',
      'filter.worktrees': 'Worktrees',
      'filter.clean': 'Clean',
      'view.orbit': 'Orbit',
      'view.matrix': 'Matrix',
      'action.fetchAll': 'Fetch All',
      'action.manageRoots': 'Configure Scan Roots',
      'action.cancel': 'Cancel',
      'action.save': 'Save & Rescan',
      'kpi.repos': 'Repositories',
      'kpi.dirty': 'Uncommitted',
      'kpi.sync': 'Sync Queue',
      'kpi.aheadBehind': 'Ahead / Behind',
      'kpi.pulse': '14d Commit Pulse',
      'health.conflict': 'Conflict',
      'health.dirty': 'Dirty',
      'health.unsynced': 'Unsynced',
      'health.clean': 'Clean',
      'health.dormant': 'Dormant',
      'orbit.hint': 'Inner ring = active <24h · Moons = worktrees · Click to inspect',
      'col.repo': 'Repository',
      'col.branch': 'Branch',
      'col.status': 'Working Tree',
      'col.pulse': '14d Pulse',
      'col.commit': 'Latest Commit',
      'col.actions': 'Actions',
      'roots.title': 'Scan Roots & SSH',
      'roots.desc': 'Local roots: one absolute directory path per line. Satellite Git worktrees are automatically folded under their parent repository.',
      'roots.depth': 'Max scan depth',
      'ssh.title': 'SSH Projects (via local ssh)',
      'ssh.desc': 'Use a host alias from ~/.ssh/config or user@host. Repos are scanned and operated through your local ssh command (keys and agent reused, password prompts disabled).',
      'ssh.hostPlaceholder': 'host (e.g. helix)',
      'ssh.rootPlaceholder': 'remote root (e.g. /home/me/Projects)',
      'ssh.depth': 'Depth',
      'ssh.add': 'Add SSH project',
      'ssh.remove': 'Remove',
      'ssh.errorsTitle': 'SSH hosts that failed in the last scan:',
      searchPlaceholder: 'Filter repo, host or branch…',
      rings: ['<24h', '1–7d', '7–30d', '30d+'],
      sourcesCount: (r, s, err) => `${r} root${r === 1 ? '' : 's'}${s ? ` · ${s} SSH` : ''}${err ? ` · ${err} SSH failed` : ''}`,
      rootsCount: (n) => `${n} root${n === 1 ? '' : 's'}`,
      worktreesCount: (n) => `${n} worktree${n === 1 ? '' : 's'}`,
      stashesCount: (n) => (n > 0 ? `${n} stash` : '0 stash'),
      conflictsCount: (n) => (n > 0 ? `${n} conflicts` : 'No conflicts'),
      unsyncedCount: (n) => `${n} repos pending`,
      activeRings: (hot, warm) => `${hot} <24h · ${warm} 7d`,
      cleanBadge: 'clean',
      noChanges: 'Working tree clean',
      noDiff: 'No unstaged or staged diff',
      noCommits: 'No commits yet',
      secWorktrees: 'Satellite Worktrees',
      secStatus: 'Working Tree Status',
      secDiff: 'Diff Summary',
      secCommits: 'Recent Commits',
      secBranches: 'Local Branches',
      btnFetch: 'Fetch',
      btnPull: 'Pull --ff-only',
      btnCode: 'VS Code',
      btnTerm: 'Terminal',
      btnFinder: 'Finder',
      btnRemote: 'Remote ↗',
      loading: 'Inspecting repository…',
      toastFetchedAll: (ok, fail) => `Fetched ${ok} repos${fail ? ` (${fail} failed)` : ''}`,
      toastActionOk: (act) => `Action "${act}" completed`,
      toastActionErr: (msg) => `Action failed: ${msg}`,
      toastRootsSaved: 'Scan roots saved & rescanned',
      emptyTitle: 'No matching repositories',
      emptySub: 'Try clearing filters, or add a local root / SSH project in Scan Roots & SSH.',
      justNow: 'just now',
      mAgo: (n) => `${n}m ago`,
      hAgo: (n) => `${n}h ago`,
      dAgo: (n) => `${n}d ago`,
    },
    'zh-CN': {
      title: 'Repo Orbit · 仓库星轨',
      subtitle: 'Git 工作区星轨雷达',
      'filter.all': '全部',
      'filter.dirty': '未提交',
      'filter.unsynced': '待同步',
      'filter.worktrees': '含 Worktree',
      'filter.clean': '干净',
      'view.orbit': '星轨图',
      'view.matrix': '矩阵表',
      'action.fetchAll': '全部 Fetch',
      'action.manageRoots': '配置扫描目录',
      'action.cancel': '取消',
      'action.save': '保存并重扫',
      'kpi.repos': '仓库',
      'kpi.dirty': '未提交仓库',
      'kpi.sync': '待同步提交',
      'kpi.aheadBehind': '领先 / 落后',
      'kpi.pulse': '14 天提交脉冲',
      'health.conflict': '冲突',
      'health.dirty': '未提交',
      'health.unsynced': '待同步',
      'health.clean': '干净',
      'health.dormant': '休眠',
      'orbit.hint': '内环 = 24h 内活跃 · 卫星点 = worktree · 点击查看详情',
      'col.repo': '仓库',
      'col.branch': '分支',
      'col.status': '工作区状态',
      'col.pulse': '14天脉冲',
      'col.commit': '最近提交',
      'col.actions': '快捷操作',
      'roots.title': '扫描目录与 SSH 项目',
      'roots.desc': '本机扫描目录：每行一个绝对路径。Git worktree 会自动折叠归属到主仓库下，不会重复刷屏。',
      'roots.depth': '最大扫描深度',
      'ssh.title': 'SSH 远程项目（通过本机 ssh）',
      'ssh.desc': '填写 ~/.ssh/config 中的主机别名或 user@host；插件通过本机 ssh 命令扫描与操作远程仓库（复用密钥与 agent，不弹密码输入）。',
      'ssh.hostPlaceholder': '主机（如 helix）',
      'ssh.rootPlaceholder': '远程目录（如 /home/todd/Projects）',
      'ssh.depth': '深度',
      'ssh.add': '添加 SSH 项目',
      'ssh.remove': '移除',
      'ssh.errorsTitle': '上次扫描失败的 SSH 主机：',
      searchPlaceholder: '搜索仓库、主机或分支…',
      rings: ['24小时内', '1–7天', '7–30天', '30天+'],
      sourcesCount: (r, s, err) => `${r} 个目录${s ? ` · ${s} 个 SSH 项目` : ''}${err ? ` · ${err} 台 SSH 失败` : ''}`,
      rootsCount: (n) => `${n} 个目录`,
      worktreesCount: (n) => `${n} 个 worktree`,
      stashesCount: (n) => `${n} 个 stash`,
      conflictsCount: (n) => (n > 0 ? `${n} 个冲突` : '无冲突'),
      unsyncedCount: (n) => `${n} 个仓库待同步`,
      activeRings: (hot, warm) => `${hot} 个今日活跃 · ${warm} 个本周`,
      cleanBadge: '干净',
      noChanges: '工作区干净，无未提交改动',
      noDiff: '暂无 diff 变更',
      noCommits: '暂无提交记录',
      secWorktrees: '关联 Worktree 卫星',
      secStatus: '工作区状态 (git status)',
      secDiff: '改动统计 (diff --stat)',
      secCommits: '最近提交',
      secBranches: '本地分支',
      btnFetch: 'Fetch',
      btnPull: 'Pull (ff-only)',
      btnCode: 'VS Code',
      btnTerm: '终端',
      btnFinder: '访达',
      btnRemote: '远程仓库 ↗',
      loading: '正在读取仓库详情…',
      toastFetchedAll: (ok, fail) => `已完成 ${ok} 个仓库 fetch${fail ? `（${fail} 个失败）` : ''}`,
      toastActionOk: (act) => `操作 ${act} 已完成`,
      toastActionErr: (msg) => `操作失败：${msg}`,
      toastRootsSaved: '扫描目录已保存并完成重扫',
      emptyTitle: '没有匹配的仓库',
      emptySub: '可以清空筛选条件，或在右上角配置扫描目录与 SSH 项目。',
      justNow: '刚刚',
      mAgo: (n) => `${n} 分钟前`,
      hAgo: (n) => `${n} 小时前`,
      dAgo: (n) => `${n} 天前`,
    },
  };

  const state = {
    lang: (navigator.language || '').toLowerCase().startsWith('zh') ? 'zh-CN' : 'en',
    theme: 'dark',
    view: 'orbit',
    filter: 'all',
    search: '',
    snapshot: null,
    selectedPath: '',
  };

  const $ = (id) => document.getElementById(id);
  const L = () => I18N[state.lang] || I18N.en;

  let radar = null;
  let toastTimer = null;

  function showToast(msg) {
    const el = $('toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
  }

  function applyTheme(theme) {
    state.theme = theme === 'light' ? 'light' : 'dark';
    document.body.classList.toggle('light', state.theme === 'light');
    if (radar) radar.setTheme(state.theme);
  }

  function applyI18n() {
    document.documentElement.lang = state.lang;
    const dict = L();
    $('tTitle').textContent = dict.title;
    $('tSubtitle').textContent = dict.subtitle;
    $('searchInput').placeholder = dict.searchPlaceholder;
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const k = el.getAttribute('data-i18n');
      if (dict[k]) el.textContent = dict[k];
    });
    document.querySelectorAll('.ssh-host').forEach((el) => { el.placeholder = dict['ssh.hostPlaceholder']; });
    document.querySelectorAll('.ssh-root').forEach((el) => { el.placeholder = dict['ssh.rootPlaceholder']; });
    document.querySelectorAll('.ssh-row .btn-icon').forEach((el) => { el.title = dict['ssh.remove']; });
    if (radar) radar.setRingLabels(dict.rings);
  }

  function relTime(ts) {
    if (!ts) return '—';
    const diff = Math.max(0, Math.floor((Date.now() - ts) / 1000));
    const dict = L();
    if (diff < 60) return dict.justNow;
    if (diff < 3600) return dict.mAgo(Math.floor(diff / 60));
    if (diff < 86400) return dict.hAgo(Math.floor(diff / 3600));
    return dict.dAgo(Math.floor(diff / 86400));
  }

  function esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function sparkSvg(pulse) {
    const arr = Array.isArray(pulse) && pulse.length ? pulse : new Array(14).fill(0);
    const max = Math.max(1, ...arr);
    const w = 78;
    const h = 20;
    const bw = 4;
    const gap = 1.6;
    const rects = arr
      .map((v, i) => {
        const bh = v > 0 ? Math.max(3, Math.round((v / max) * (h - 2))) : 2;
        const x = (i * (bw + gap)).toFixed(1);
        const y = h - bh;
        const fill = v > 0 ? (i === arr.length - 1 ? 'var(--accent)' : 'rgba(56,189,248,0.52)') : 'var(--border)';
        return `<rect x="${x}" y="${y}" width="${bw}" height="${bh}" rx="1.2" fill="${fill}"/>`;
      })
      .join('');
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">${rects}</svg>`;
  }

  function filteredRepos() {
    const all = state.snapshot?.repos || [];
    const q = state.search.trim().toLowerCase();
    return all.filter((r) => {
      if (state.filter === 'dirty' && r.dirty_total === 0 && r.conflicts === 0) return false;
      if (state.filter === 'unsynced' && r.ahead === 0 && r.behind === 0) return false;
      if (state.filter === 'worktrees' && (!r.worktrees || r.worktrees.length === 0)) return false;
      if (state.filter === 'clean' && r.health !== 'clean') return false;
      if (q) {
        const hay = `${r.name} ${r.branch} ${r.root} ${r.host || ''} ${r.path || ''} ${r.last_commit_subject || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderBadges(r) {
    const parts = [];
    if (r.conflicts > 0) parts.push(`<span class="badge conflict">!${r.conflicts}</span>`);
    if (r.staged > 0) parts.push(`<span class="badge staged">+${r.staged}</span>`);
    if (r.modified > 0) parts.push(`<span class="badge mod">~${r.modified}</span>`);
    if (r.untracked > 0) parts.push(`<span class="badge untracked">?${r.untracked}</span>`);
    if (r.ahead > 0 || r.behind > 0) {
      parts.push(`<span class="badge sync">↑${r.ahead} ↓${r.behind}</span>`);
    }
    if (r.worktrees && r.worktrees.length > 0) {
      parts.push(`<span class="badge wt">⎇ ${r.worktrees.length}</span>`);
    }
    if (!parts.length) {
      parts.push(`<span class="badge clean">${esc(L().cleanBadge)}</span>`);
    }
    return parts.join('');
  }

  function renderKpis() {
    const snap = state.snapshot;
    if (!snap) return;
    const s = snap.summary;
    const dict = L();

    $('kTotal').textContent = String(s.total);
    $('kRootsCount').textContent = dict.sourcesCount(
      (snap.roots || []).length,
      (snap.ssh || []).length,
      (snap.ssh_errors || []).length
    );
    const hot = snap.repos.filter((r) => r.orbit_ring === 0).length;
    const warm = snap.repos.filter((r) => r.orbit_ring <= 1).length;
    $('kRingsSub').textContent = dict.activeRings(hot, warm);

    const kDirty = $('kDirty');
    kDirty.textContent = String(s.dirty);
    kDirty.className = 'kpi-val' + (s.conflicts > 0 ? ' err' : s.dirty > 0 ? ' warn' : '');
    $('kStashSub').textContent = dict.stashesCount(s.stashes || 0);
    $('kConflictSub').textContent = dict.conflictsCount(s.conflicts || 0);

    $('kSync').textContent = `↑${s.ahead_commits} ↓${s.behind_commits}`;
    $('kUnsyncedSub').textContent = dict.unsyncedCount(s.unsynced || 0);

    $('kCommits').textContent = String(s.commits_14d || 0);
    $('kWtSub').textContent = dict.worktreesCount(s.worktrees || 0);

    const bars = $('kPulseBars');
    bars.innerHTML = '';
    const pulse = s.pulse_14d || [];
    const maxV = Math.max(1, ...pulse);
    pulse.forEach((v, i) => {
      const b = document.createElement('div');
      b.className = 'pulse-bar' + (i === pulse.length - 1 ? ' today' : '');
      b.style.height = `${v > 0 ? Math.max(16, Math.round((v / maxV) * 100)) : 8}%`;
      bars.append(b);
    });

    // Update filter counts
    $('cAll').textContent = String(s.total);
    $('cDirty').textContent = String(s.dirty);
    $('cUnsynced').textContent = String(s.unsynced);
    $('cWt').textContent = String(snap.repos.filter((r) => (r.worktrees || []).length > 0).length);
    $('cClean').textContent = String(s.clean);
  }

  function renderMatrix(repos) {
    const tbody = $('matrixBody');
    const dict = L();
    tbody.innerHTML = repos
      .map(
        (r) => `
      <tr class="matrix-row ${(r.id || r.path) === state.selectedPath ? 'selected' : ''}" data-id="${esc(r.id || r.path)}">
        <td>
          <div class="repo-cell">
            <span class="health-dot ${esc(r.health)}"></span>
            <div>
              <div class="repo-name">${esc(r.name)}</div>
              <div class="repo-root">${esc(r.root)}${r.host ? `<span class="ssh-tag" title="${esc(r.host)}">SSH · ${esc(r.host)}</span>` : ''}</div>
            </div>
          </div>
        </td>
        <td><span class="branch-pill" title="${esc(r.branch)}">${esc(r.branch)}</span></td>
        <td><div class="badge-row">${renderBadges(r)}</div></td>
        <td>${sparkSvg(r.pulse_14d)}</td>
        <td class="commit-cell">
          <div class="commit-subj" title="${esc(r.last_commit_subject)}">${esc(r.last_commit_subject || '—')}</div>
          <div class="commit-meta">${esc(r.last_commit_hash || '')} · ${esc(relTime(r.last_commit_ts))}</div>
        </td>
        <td>
          <div class="row-actions">
            <button class="mini-btn" data-act="fetch" data-repo="${esc(r.id || r.path)}">${esc(dict.btnFetch)}</button>
            <button class="mini-btn" data-act="open_vscode" data-repo="${esc(r.id || r.path)}">${esc(dict.btnCode)}</button>
            ${r.host ? '' : `<button class="mini-btn" data-act="open_terminal" data-repo="${esc(r.id || r.path)}">${esc(dict.btnTerm)}</button>`}
          </div>
        </td>
      </tr>`
      )
      .join('');
  }

  function renderView() {
    const repos = filteredRepos();
    const isEmpty = repos.length === 0;
    $('emptyState').classList.toggle('hidden', !isEmpty);
    $('emptyTitle').textContent = L().emptyTitle;
    $('emptySub').textContent = L().emptySub;

    $('orbitWrap').classList.toggle('hidden', isEmpty || state.view !== 'orbit');
    $('matrixWrap').classList.toggle('hidden', isEmpty || state.view !== 'matrix');

    if (!isEmpty) {
      if (radar) {
        radar.setRepos(repos);
        radar.setSelected(state.selectedPath);
        if (state.view === 'orbit') radar.resize();
      }
      renderMatrix(repos);
    }
  }

  function showTooltip(repo, cx, cy) {
    const tt = $('tooltip');
    if (!repo) {
      tt.classList.remove('show');
      return;
    }
    const wtTxt = repo.worktrees?.length ? ` · ${L().worktreesCount(repo.worktrees.length)}` : '';
    const hostTxt = repo.host ? `@${repo.host}:` : '';
    tt.innerHTML = `
      <div class="tt-head">
        <span class="tt-name">${esc(repo.name)}</span>
        <span class="tt-branch">${esc(repo.branch)}</span>
      </div>
      <div class="tt-badges">${renderBadges(repo)}</div>
      <div class="tt-subj">${esc(repo.last_commit_subject || '—')}</div>
      <div class="tt-foot">
        <span>${esc(hostTxt)}${esc(repo.root)}${esc(wtTxt)}</span>
        <span>${esc(relTime(repo.last_commit_ts))}</span>
      </div>`;
    tt.classList.add('show');
    const pad = 14;
    const rect = tt.getBoundingClientRect();
    const left = Math.min(window.innerWidth - rect.width - pad, cx + 14);
    const top = Math.min(window.innerHeight - rect.height - pad, cy + 14);
    tt.style.left = `${Math.max(pad, left)}px`;
    tt.style.top = `${Math.max(pad, top)}px`;
  }

  async function runAction(action, repoPath) {
    try {
      const resp = await fetch('/api/repo-orbit/action', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, repo: repoPath || '' }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showToast(L().toastActionErr(data.error || data.output || resp.status));
        return false;
      }
      if (action === 'fetch_all') {
        showToast(L().toastFetchedAll(data.fetched || 0, data.failed || 0));
      } else {
        showToast(L().toastActionOk(action));
      }
      if (action === 'fetch' || action === 'pull' || action === 'fetch_all') {
        await loadSnapshot(true);
        if (state.selectedPath && $('drawer').classList.contains('open')) {
          const cur = (state.snapshot?.repos || []).find((r) => (r.id || r.path) === state.selectedPath);
          if (cur) openDrawer(cur);
        }
      }
      return true;
    } catch (err) {
      showToast(L().toastActionErr(err.message));
      return false;
    }
  }

  async function openDrawer(repo) {
    const repoRef = repo.id || repo.path;
    state.selectedPath = repoRef;
    if (radar) radar.setSelected(repoRef);
    const dict = L();

    $('dDot').className = `health-dot ${repo.health}`;
    $('dName').textContent = repo.name;
    $('dBranch').textContent = repo.branch;
    $('dPath').textContent = repo.host ? `${repo.host}:${repo.path}` : repo.path;

    const remoteBtn = repo.remote_url
      ? `<a class="btn" href="${esc(repo.remote_url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none">${esc(dict.btnRemote)}</a>`
      : '';
    const localActions = repo.host
      ? ''
      : `<button class="btn" data-dact="open_terminal">${esc(dict.btnTerm)}</button>
      <button class="btn" data-dact="open_finder">${esc(dict.btnFinder)}</button>`;
    $('dActions').innerHTML = `
      <button class="btn btn-primary" data-dact="fetch">${esc(dict.btnFetch)}</button>
      <button class="btn" data-dact="pull">${esc(dict.btnPull)}</button>
      <button class="btn" data-dact="open_vscode">${esc(dict.btnCode)}</button>
      ${localActions}
      ${remoteBtn}`;

    $('dActions').querySelectorAll('[data-dact]').forEach((btn) => {
      btn.addEventListener('click', () => runAction(btn.getAttribute('data-dact'), repoRef));
    });

    $('drawerBody').innerHTML = `<div style="color:var(--text-muted);font-size:12px">${esc(dict.loading)}</div>`;
    $('drawerBackdrop').classList.add('open');
    $('drawer').classList.add('open');
    $('drawer').setAttribute('aria-hidden', 'false');

    try {
      const resp = await fetch(`/api/repo-orbit/inspect?repo=${encodeURIComponent(repoRef)}`);
      const detail = await resp.json();
      if (!resp.ok || !detail.ok) {
        $('drawerBody').innerHTML = `<div style="color:var(--conflict)">${esc(detail.error || 'Inspect failed')}</div>`;
        return;
      }

      const wtSection =
        repo.worktrees && repo.worktrees.length
          ? `<div>
              <div class="sec-title">${esc(dict.secWorktrees)} (${repo.worktrees.length})</div>
              <div class="wt-list">
                ${repo.worktrees
                  .map(
                    (wt) => `
                  <div class="wt-item">
                    <div class="wt-info">
                      <div class="wt-name">${esc(wt.name)} ${wt.dirty > 0 ? `<span class="badge mod">*${wt.dirty}</span>` : ''}</div>
                      <div class="wt-branch">${esc(wt.branch)}</div>
                    </div>
                    <div class="row-actions" style="opacity:1">
                      <button class="mini-btn" data-wtact="open_vscode" data-wtpath="${esc(wt.id || wt.path)}">${esc(dict.btnCode)}</button>
                      ${repo.host ? '' : `<button class="mini-btn" data-wtact="open_terminal" data-wtpath="${esc(wt.id || wt.path)}">${esc(dict.btnTerm)}</button>
                      <button class="mini-btn" data-wtact="open_finder" data-wtpath="${esc(wt.id || wt.path)}">${esc(dict.btnFinder)}</button>`}
                    </div>
                  </div>`
                  )
                  .join('')}
              </div>
            </div>`
          : '';

      const commitsHtml = (detail.commits || []).length
        ? detail.commits
            .map(
              (c) => `
            <div class="commit-row">
              <span class="commit-hash">${esc(c.hash)}</span>
              <span class="commit-msg" title="${esc(c.subject)}">${esc(c.subject)}</span>
              <span class="commit-time">${esc(relTime(c.ts))}</span>
            </div>`
            )
            .join('')
        : `<div style="color:var(--text-dim);font-size:12px">${esc(dict.noCommits)}</div>`;

      const branchesHtml = (detail.branches || [])
        .map((b) => `<span class="branch-pill">${esc(b)}</span>`)
        .join('');

      $('drawerBody').innerHTML = `
        ${wtSection}
        <div>
          <div class="sec-title">${esc(dict.secStatus)}</div>
          <pre class="code-box">${esc(detail.status_short || dict.noChanges)}</pre>
        </div>
        <div>
          <div class="sec-title">${esc(dict.secDiff)}</div>
          <pre class="code-box">${esc(detail.diff_stat || dict.noDiff)}</pre>
        </div>
        <div>
          <div class="sec-title">${esc(dict.secCommits)}</div>
          <div class="commit-list">${commitsHtml}</div>
        </div>
        <div>
          <div class="sec-title">${esc(dict.secBranches)}</div>
          <div class="branch-wrap">${branchesHtml}</div>
        </div>`;

      $('drawerBody').querySelectorAll('[data-wtact]').forEach((btn) => {
        btn.addEventListener('click', () =>
          runAction(btn.getAttribute('data-wtact'), btn.getAttribute('data-wtpath'))
        );
      });
    } catch (err) {
      $('drawerBody').innerHTML = `<div style="color:var(--conflict)">${esc(err.message)}</div>`;
    }
  }

  function closeDrawer() {
    $('drawerBackdrop').classList.remove('open');
    $('drawer').classList.remove('open');
    $('drawer').setAttribute('aria-hidden', 'true');
  }

  function addSshRow(entry) {
    const wrap = $('sshRows');
    const row = document.createElement('div');
    row.className = 'ssh-row';

    const host = document.createElement('input');
    host.className = 'input ssh-host';
    host.type = 'text';
    host.placeholder = L()['ssh.hostPlaceholder'];
    host.value = entry && entry.host ? entry.host : '';

    const root = document.createElement('input');
    root.className = 'input ssh-root';
    root.type = 'text';
    root.placeholder = L()['ssh.rootPlaceholder'];
    root.value = entry && entry.root ? entry.root : '';

    const depth = document.createElement('select');
    depth.className = 'btn ssh-depth';
    depth.style.padding = '0 6px';
    [1, 2, 3, 4, 5].forEach((n) => {
      const opt = document.createElement('option');
      opt.value = String(n);
      opt.textContent = String(n);
      depth.append(opt);
    });
    depth.value = String((entry && entry.max_depth) || 3);

    const del = document.createElement('button');
    del.className = 'btn btn-icon';
    del.textContent = '✕';
    del.title = L()['ssh.remove'];
    del.addEventListener('click', () => row.remove());

    row.append(host, root, depth, del);
    wrap.append(row);
  }

  function renderSshRows(entries) {
    const wrap = $('sshRows');
    wrap.innerHTML = '';
    (entries || []).forEach((entry) => addSshRow(entry));
  }

  function renderSshErrors() {
    const box = $('sshErrors');
    box.innerHTML = '';
    const errors = state.snapshot?.ssh_errors || [];
    if (!errors.length) return;
    const title = document.createElement('div');
    title.textContent = L()['ssh.errorsTitle'];
    box.append(title);
    errors.forEach((e) => {
      const line = document.createElement('div');
      line.textContent = `${e.host}: ${e.error || ''}`;
      box.append(line);
    });
  }

  async function openRootsModal() {
    try {
      const resp = await fetch('/api/repo-orbit/roots');
      const data = await resp.json();
      $('rootsInput').value = (data.roots || []).join('\n');
      $('depthSelect').value = String(data.max_depth || 3);
      renderSshRows(data.ssh || []);
    } catch (_) {
      renderSshRows([]);
    }
    renderSshErrors();
    $('rootsModal').classList.add('open');
  }

  function closeRootsModal() {
    $('rootsModal').classList.remove('open');
  }

  async function saveRoots() {
    const roots = $('rootsInput')
      .value.split('\n')
      .map((s) => s.trim())
      .filter(Boolean);
    const max_depth = Number($('depthSelect').value || 3);
    const ssh = [];
    $('sshRows').querySelectorAll('.ssh-row').forEach((row) => {
      const host = row.querySelector('.ssh-host').value.trim();
      const root = row.querySelector('.ssh-root').value.trim();
      const depth = Number(row.querySelector('.ssh-depth').value || 3);
      if (host || root) ssh.push({ host, root, max_depth: depth });
    });
    const resp = await fetch('/api/repo-orbit/roots', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ roots, max_depth, ssh }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.ok) {
      showToast(L().toastActionErr(data.error || resp.status));
      return;
    }
    closeRootsModal();
    showToast(L().toastRootsSaved);
    await loadSnapshot(true);
  }

  async function syncHostSettings() {
    try {
      const resp = await fetch('/api/settings');
      if (!resp.ok) return;
      const s = await resp.json();
      // /api/settings answers { ok, settings: { ui_language, … } } — the language lives one level down.
      const settings = (s && (s.settings || s)) || {};
      const lang = String(settings.ui_language || '').toLowerCase();
      if (lang.startsWith('zh')) state.lang = 'zh-CN';
      else if (lang.startsWith('en')) state.lang = 'en';
      applyI18n();
    } catch (_) {}
  }

  async function loadSnapshot(force) {
    const btn = $('btnRefresh');
    btn.classList.add('spinning');
    try {
      const resp = await fetch(`/api/repo-orbit/snapshot?refresh=${force ? 1 : 0}`);
      const data = await resp.json();
      if (data && data.ok) {
        state.snapshot = data;
        if (data.theme && !document.body.dataset.themeLocked) {
          applyTheme(data.theme);
        }
        renderKpis();
        renderView();
      }
    } finally {
      btn.classList.remove('spinning');
    }
  }

  function bindUI() {
    $('filterPills').addEventListener('click', (e) => {
      const btn = e.target.closest('.pill-btn');
      if (!btn) return;
      state.filter = btn.getAttribute('data-filter') || 'all';
      $('filterPills').querySelectorAll('.pill-btn').forEach((b) => b.classList.toggle('active', b === btn));
      renderView();
    });

    $('viewSwitch').addEventListener('click', (e) => {
      const btn = e.target.closest('.pill-btn');
      if (!btn) return;
      state.view = btn.getAttribute('data-view') || 'orbit';
      $('viewSwitch').querySelectorAll('.pill-btn').forEach((b) => b.classList.toggle('active', b === btn));
      renderView();
    });

    $('searchInput').addEventListener('input', (e) => {
      state.search = e.target.value || '';
      renderView();
    });

    $('btnRefresh').addEventListener('click', () => loadSnapshot(true));

    $('btnFetchAll').addEventListener('click', async () => {
      const btn = $('btnFetchAll');
      btn.disabled = true;
      btn.classList.add('spinning');
      await runAction('fetch_all', '');
      btn.classList.remove('spinning');
      btn.disabled = false;
    });

    $('btnRoots').addEventListener('click', openRootsModal);
    $('btnEmptyRoots').addEventListener('click', openRootsModal);
    $('btnCloseRoots').addEventListener('click', closeRootsModal);
    $('btnCancelRoots').addEventListener('click', closeRootsModal);
    $('btnSaveRoots').addEventListener('click', saveRoots);
    $('btnAddSsh').addEventListener('click', () => addSshRow(null));

    $('btnCloseDrawer').addEventListener('click', closeDrawer);
    $('drawerBackdrop').addEventListener('click', closeDrawer);
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        closeDrawer();
        closeRootsModal();
      }
    });

    $('matrixBody').addEventListener('click', (e) => {
      const actBtn = e.target.closest('[data-act]');
      if (actBtn) {
        e.stopPropagation();
        runAction(actBtn.getAttribute('data-act'), actBtn.getAttribute('data-repo'));
        return;
      }
      const row = e.target.closest('.matrix-row');
      if (!row) return;
      const id = row.getAttribute('data-id');
      const repo = (state.snapshot?.repos || []).find((r) => (r.id || r.path) === id);
      if (repo) openDrawer(repo);
    });

    window.addEventListener('message', (e) => {
      if (e.data && e.data.type === 'ihub:theme' && e.data.theme) {
        document.body.dataset.themeLocked = '1';
        applyTheme(e.data.theme);
      }
    });
  }

  async function init() {
    radar = new window.RepoOrbitRadar($('orbitCanvas'), {
      onHover: showTooltip,
      onSelect: openDrawer,
    });
    applyI18n();
    bindUI();
    await syncHostSettings();
    await loadSnapshot(false);
  }

  init();
})();
