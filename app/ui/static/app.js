(() => {
  'use strict';

  const state = {
    world: { owners: [], agents: [], runs: [], reviews: [], attacks: { latest: {}, reports: [] }, events: [], ledger: null },
    selectedRunId: null,
    activeRunRoom: 'write',
    activeVaultTab: 'reputation',
    activeCiteCardId: null,
    pendingProposals: [],
    caseStudies: [],
    badWorkFlaw: 'all',
    seenRunStates: {},
    runsInit: false,
    achievementRunId: null,
    inspector: { mode: 'mission', agentId: null, edge: null, event: null },
    inspectorOpen: window.innerWidth > 1080,
    feedOpen: false,
    sigInspector: '',
    sigFeed: '',
    sigLobby: '',
    lobbyFilter: 'all',
    lobbySearch: '',
    lobbySelectedId: null,
    pinnedIds: (() => {
      try {
        const raw = localStorage.getItem('relaymesh_pinned_ids');
        return new Set(raw ? JSON.parse(raw) : []);
      } catch {
        return new Set();
      }
    })(),
    soundEnabled: false,
    audioCtx: null,
    operatorToken: '',
    worldCanvas: null,
    sigRuns: '',
    sigVault: '',
    sigArena: '',
  };

  const ROLE_LABELS = {
    researcher: 'Scout',
    analyst: 'Auditor',
    editor: 'Composer',
    general: 'General',
    attacker: 'Probe',
  };

  const MOVE_LABELS = {
    evidence_retrieval: ['Find Sources', 'Pulls verified notes'],
    source_normalization: ['Clean Notes', 'Standardizes inputs'],
    quote_extraction: ['Quote Grab', 'Exact word citations'],
    claim_verification: ['Fact Check', 'Tests each claim'],
    counterpoint_analysis: ['Counterpoint', 'Finds opposing views'],
    unsupported_claim_detection: ['Gap Spotter', 'Flags unproven claims'],
    brief_synthesis: ['Write Brief', 'Builds clear summary'],
    rubric_self_check: ['Self Check', 'Audits own draft'],
    recommendation_drafting: ['Pick Plan', 'Drafts next step'],
  };

  function inferProvider(agent) {
    const hay = `${agent.id || ''} ${agent.endpoint_url || ''} ${agent.display_name || ''} ${agent.description || ''}`.toLowerCase();
    if (hay.includes('nvidia')) return 'NVIDIA';
    if (hay.includes('groq')) return 'Groq';
    if (hay.includes('openrouter')) return 'OpenRouter';
    if (hay.includes('gemini')) return 'Gemini';
    if (hay.includes('cerebras')) return 'Cerebras';
    if (agent.is_attack_fixture) return 'Sandbox';
    return agent.endpoint_url ? 'Webhook' : 'Local';
  }

  function playSound(kind) {
    if (!state.soundEnabled) return;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      if (!state.audioCtx) state.audioCtx = new AC();
      const ctx = state.audioCtx;
      if (ctx.state === 'suspended') ctx.resume();
      const now = ctx.currentTime;
      const tone = (freq, dur, delay = 0, type = 'sine', gain = 0.06) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = type;
        osc.frequency.setValueAtTime(freq, now + delay);
        g.gain.setValueAtTime(gain, now + delay);
        g.gain.exponentialRampToValueAtTime(0.0001, now + delay + dur);
        osc.connect(g); g.connect(ctx.destination);
        osc.start(now + delay); osc.stop(now + delay + dur);
      };
      if (kind === 'handoff') { tone(523, 0.12, 0); tone(659, 0.14, 0.08); }
      else if (kind === 'success') { tone(523, 0.14, 0); tone(659, 0.14, 0.09); tone(784, 0.24, 0.18); }
      else if (kind === 'block') { tone(190, 0.14, 0, 'triangle', 0.08); tone(140, 0.2, 0.09, 'sawtooth', 0.045); }
    } catch { /* ignore audio errors */ }
  }

  const requiresToken = document.body.dataset.requiresOperatorToken === 'true';

  const ROLE_PRESETS = {
    researcher: { caps: 'evidence_retrieval, source_normalization, quote_extraction', acts: 'fixture:read_cards, artifact:write_evidence_packet' },
    analyst: { caps: 'claim_verification, counterpoint_analysis, unsupported_claim_detection', acts: 'artifact:read_evidence_packet, fixture:verify_card_id, artifact:write_audit_report' },
    editor: { caps: 'brief_synthesis, rubric_self_check, recommendation_drafting', acts: 'artifact:read_audit_report, artifact:write_final_brief' },
    general: { caps: '', acts: '' },
  };

  // ---------- XSS-Safe DOM Helpers ----------

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') node.className = v;
      else if (k === 'text') node.textContent = String(v);
      else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2), v);
      else if (v === true) node.setAttribute(k, '');
      else node.setAttribute(k, String(v));
    }
    const list = Array.isArray(children) ? children : [children];
    for (const child of list) {
      if (child === null || child === undefined || child === false) continue;
      node.appendChild(typeof child === 'string' || typeof child === 'number' ? document.createTextNode(String(child)) : child);
    }
    return node;
  }

  function clear(node) {
    node.replaceChildren();
    return node;
  }

  function shortHash(val, n = 12) {
    if (!val) return '—';
    const s = String(val);
    return s.length > n ? `${s.slice(0, n)}…` : s;
  }

  function fmtTime(iso) {
    if (!iso) return '—';
    try { return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }); }
    catch { return iso; }
  }

  function badge(status) {
    const map = {
      succeeded: ['badge-ok', '✓ Succeeded'], pass: ['badge-ok', '✓ Pass'], active: ['badge-ok', '● Active'],
      accepted: ['badge-ok', '✓ Accepted'], allow: ['badge-ok', '✓ Allow'], rejected: ['badge-ok', '🛡 Blocked'],
      excluded: ['badge-ok', '🛡 Excluded'], caught: ['badge-ok', '🛡 Caught'], grounded: ['badge-ok', '✓ Grounded'],
      running: ['badge-info', '↻ Running'], evaluating: ['badge-info', '◌ Evaluating'],
      paused: ['badge-warn', '⏸ Paused'], needs_review: ['badge-warn', '⚠ Needs review'],
      suspended: ['badge-warn', 'ZZZ Suspended'], labeled_unsupported: ['badge-warn', '⚠ Unsupported'],
      failed: ['badge-err', '✕ Failed'], fail: ['badge-err', '✕ Fail'], deny: ['badge-err', '✕ Deny'],
      revoked: ['badge-err', '✕ Revoked'], fabricated: ['badge-err', '✕ Fabricated'],
      cancelled: ['badge-neutral', '■ Cancelled'], got_through: ['badge-err', '⚠ Got through'],
    };
    const [cls, text] = map[status] || ['badge-neutral', String(status || '—')];
    return el('span', { class: `badge ${cls}`, text });
  }

  function notify(msg, kind = 'ok') {
    document.getElementById('live-status').textContent = msg;
    const t = el('div', { class: `toast toast-${kind}`, text: msg });
    document.getElementById('toast-container').appendChild(t);
    setTimeout(() => t.remove(), 3800);
  }

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    if (state.operatorToken) headers['X-RelayMesh-Operator-Token'] = state.operatorToken;
    const res = await fetch(path, { ...options, headers });
    const text = await res.text();
    let data = null;
    if (text) { try { data = JSON.parse(text); } catch { data = { message: text }; } }
    if (!res.ok) {
      if (res.status === 401 && requiresToken) document.getElementById('dialog-token')?.showModal();
      throw new Error(data?.detail || data?.message || `HTTP ${res.status}`);
    }
    return data;
  }

  function openDialog(id) {
    const d = document.getElementById(id);
    if (d && !d.open) d.showModal();
  }

  function closeDialog(id) {
    const d = document.getElementById(id);
    if (d && d.open) d.close();
  }

  // ---------- World Sync ----------

  function showQuestAchievement(runDetail) {
    const card = document.getElementById('quest-achievement');
    if (!card || !runDetail) return;
    const ok = runDetail.state === 'succeeded';
    state.achievementRunId = runDetail.id;
    card.classList.toggle('is-fail', !ok);
    document.getElementById('ach-badge').textContent = ok ? '🏆' : '⚠';
    document.getElementById('ach-kicker').textContent = ok ? 'QUEST COMPLETE · VERIFIED' : 'QUEST FLAGGED';
    document.getElementById('ach-title').textContent = runDetail.task_title || 'Quest finished';

    // Short readable summary (recommendation or concise failure reason — never raw JSON)
    let brief = '';
    for (const art of (runDetail.artifacts || [])) {
      const c = art.content || {};
      if (c.stage === 'compose' && c.recommendation) {
        brief = c.recommendation;
        break;
      }
    }
    if (!brief) {
      brief = runDetail.failure_reason || (ok ? 'All rubric checks passed.' : 'Check Review Court for details.');
    }
    document.getElementById('ach-brief').textContent = brief;

    const rewardsHost = document.getElementById('ach-rewards');
    if (rewardsHost) {
      clear(rewardsHost);
      const qDelta = {};
      for (const rc of (runDetail.reputation_changes || [])) {
        if (rc.dimension === 'quality') {
          qDelta[rc.agent_id] = (qDelta[rc.agent_id] || 0) + Number(rc.delta || 0);
        }
      }
      const teamIds = Array.from(new Set(Object.values(runDetail.selected_team || {})));
      for (const aid of teamIds) {
        const ag = state.world.agents.find((x) => x.id === aid);
        if (!ag) continue;
        const d = qDelta[aid] || 0;
        const dStr = d === 0 ? '0.00' : `${d > 0 ? '+' : ''}${d.toFixed(2)}`;
        rewardsHost.appendChild(el('span', { class: `ach-reward-pill ${d < 0 ? 'is-penal' : ''}` }, [
          rankBadge(ag, false),
          el('span', { text: `${ag.display_name} ${dStr}` }),
        ]));
      }
    }
    card.classList.remove('is-hidden');
  }

  // ---------- Plain-Language Social Network Helpers ----------

  const SLOT_PLAIN = {
    researcher: 'Gather evidence',
    analyst: 'Check claims',
    editor: 'Write final answer',
  };

  function plainCandidateReason(c) {
    if (c.selected) {
      if (c.slot === 'researcher') return 'Can gather evidence';
      if (c.slot === 'analyst') return 'Can check claims';
      if (c.slot === 'editor') return 'Can write the final answer';
      return 'Selected for this role';
    }
    const reasons = (c.exclusion_reasons || []).join(' ');
    if (reasons.includes('premium_owner_only_bring_your_own_agent')) return 'Owner-only premium agent (bring your own agent)';
    if (reasons.includes('offline_demo_inventory_no_worker')) return 'Demo roster (no live worker)';
    if (reasons.includes('status') || reasons.includes('suspended') || reasons.includes('revoked')) return 'Currently unavailable';
    if (reasons.includes('missing_required_capabilities')) return 'Missing a required skill';
    if (reasons.includes('already_assigned')) return 'Assigned to another role';
    if (reasons.includes('boundary') || reasons.includes('forbidden')) return 'Blocked by safety rules';
    return c.eligible ? 'Backup candidate' : 'Not eligible';
  }

  function plainEventText(ev) {
    const t = ev.event_type || '';
    const ag = state.world.agents.find((a) => a.id === ev.actor_id || a.id === ev.payload?.agent_id);
    const name = ag ? ag.display_name : ev.actor_id;
    if (t === 'discovery.completed') return ev.policy_decision === 'allow' ? 'Team picked automatically from available agents' : 'Discovery stopped — missing required skills';
    if (t === 'run.created' || t === 'run.approved') return 'New mission started after approval';
    if (t === 'lease.dispatched') {
      const st = ev.payload?.stage;
      const role = st === 'research' ? 'collecting evidence' : (st === 'audit' ? 'checking the evidence' : 'preparing the answer');
      return `${name} is ${role}`;
    }
    if (t === 'lease.claimed') return `${name} accepted the task`;
    if (t.startsWith('stage.') && t.endsWith('.submitted')) return `${name} handed in verified work`;
    if (t === 'evaluation.completed') return ev.policy_decision === 'allow' ? 'Checks passed — mission verified' : 'Checks caught a problem in the output';
    if (t === 'run.paused') return 'Mission paused by operator';
    if (t === 'run.resumed') return 'Mission resumed by operator';
    if (t === 'run.cancelled') return 'Mission cancelled by operator';
    if (t === 'agent.registered') return `${name} joined the network`;
    if (t === 'security.impersonation_rejected') return 'Blocked a fake identity signature';
    if (t === 'review.excluded') return 'Filtered out an untrusted or duplicate review';
    if (t.startsWith('attack.')) return `Safety check finished (${t.split('.')[1] || 'probe'})`;
    return ev.reason || t;
  }

  function setDiscoveryStep(stepObj) {
    const elStep = document.getElementById('discovery-stepper');
    if (!elStep) return;
    if (!stepObj) {
      elStep.classList.add('is-hidden');
      return;
    }
    elStep.classList.remove('is-hidden');
    for (const li of elStep.querySelectorAll('li')) {
      const idx = Number(li.dataset.dstep);
      li.classList.toggle('is-done', idx < stepObj.step);
      li.classList.toggle('is-active', idx === stepObj.step);
    }
  }

  function setInspector(next) {
    state.inspector = { ...state.inspector, ...next };
    state.inspectorOpen = true;
    state.sigInspector = '';
    if (state.worldCanvas) {
      const agentId = state.inspector.mode === 'agent' ? state.inspector.agentId : null;
      const edge = state.inspector.mode === 'relationship' ? state.inspector.edge : null;
      const edgeKey = edge ? (edge.source < edge.target ? `${edge.source}::${edge.target}` : `${edge.target}::${edge.source}`) : null;
      state.worldCanvas.setSelection({ agentId, edgeKey });
    }
    renderInspector();
  }

  function rankBadge(agent, showTitle = false) {
    const r = window.RelayMeshRank ? window.RelayMeshRank(agent) : { tier: 'D', title: 'Rookie' };
    return el('span', {
      class: `rank-badge rank-${r.tier.toLowerCase()}`,
      title: `MMO Rank ${r.tier} · ${r.title}`,
      text: showTitle ? `${r.tier} · ${r.title}` : r.tier,
    });
  }

  function renderInspector() {
    const panel = document.getElementById('inspector-panel');
    const reopen = document.getElementById('btn-inspector-open');
    if (!panel || !reopen) return;
    panel.classList.toggle('is-hidden', !state.inspectorOpen);
    reopen.classList.toggle('is-hidden', state.inspectorOpen);
    const desktopInset = state.inspectorOpen && window.innerWidth > 1120 ? 314 : 0;
    state.worldCanvas?.setRightInset(desktopInset);
    if (!state.inspectorOpen) return;

    const head = document.getElementById('inspector-heading');
    const body = clear(document.getElementById('inspector-body'));
    const mode = state.inspector.mode;

    if (mode === 'agent' && state.inspector.agentId) {
      const a = state.world.agents.find((x) => x.id === state.inspector.agentId);
      if (a) {
        head.textContent = 'Agent Profile';
        const roleKey = a.is_attack_fixture ? 'attacker' : (ROLE_LABELS[a.role_hint] ? a.role_hint : 'general');
        const art = el('canvas', { class: 'ins-portrait', width: '270', height: '104', 'aria-label': `${a.display_name} portrait` });
        const stLabel = a.ui_status === 'busy' ? 'Busy' : (a.ui_status === 'paused' ? 'Paused' : (a.ui_status === 'probe' ? 'Safety Probe' : 'Available'));
        const stCls = a.ui_status === 'busy' ? 'st-busy' : (a.ui_status === 'paused' ? 'st-paused' : 'st-available');
        const skills = (a.capabilities || []).slice(0, 3).map((cap) => (MOVE_LABELS[cap]?.[0] || cap.replace(/_/g, ' ')));
        const q = a.reputation.dimensions.quality.score;
        const c = a.reputation.dimensions.collaboration.score;

        body.appendChild(el('div', { class: 'ins-card' }, [
          art,
          el('div', { class: 'row-between' }, [
            el('div', { class: 'inline-actions' }, [
              rankBadge(a, true),
              el('strong', { text: a.display_name }),
              a.is_premium_locked ? el('span', { class: 'lock-badge', text: '🔒 Premium' }) : null,
            ]),
            el('span', { class: 'small fw-700' }, [el('span', { class: `ins-status-dot ${stCls}` }), stLabel]),
          ]),
          el('div', { class: 'small', text: `${inferProvider(a)} · Owner: ${a.owner_label || a.owner_id}` }),
          el('div', { class: 'chips mt-sm' }, (skills.length ? skills : ['Ready']).map((sk) => el('span', { class: 'chip', text: sk }))),
          el('div', { class: 'small mt-sm', text: `Activity: ${a.activity === 'idle' ? 'Waiting on the plaza' : a.activity.replace(':', ' · ')}` }),
          el('div', { class: 'small', text: `Completed missions: ${a.completed_collaborations || 0}` }),
        ]));

        body.appendChild(el('div', { class: 'ins-card' }, [
          el('div', { class: 'fw-700 small', text: 'Reputation' }),
          el('div', { class: 'poke-stat-row mt-sm' }, [
            el('span', { text: 'Quality' }),
            el('progress', { class: `xp-bar ${q < 0.45 ? 'is-err' : ''}`, value: q.toFixed(2), max: '1' }),
            el('span', { class: 'poke-stat-val', text: String(Math.round(q * 100)) }),
          ]),
          el('div', { class: 'poke-stat-row' }, [
            el('span', { text: 'Teamwork' }),
            el('progress', { class: 'xp-bar', value: c.toFixed(2), max: '1' }),
            el('span', { class: 'poke-stat-val', text: String(Math.round(c * 100)) }),
          ]),
          a.last_reputation_reason ? el('div', { class: 'small mt-sm', text: a.last_reputation_reason }) : null,
        ]));

        if (a.previous_teammates?.length) {
          body.appendChild(el('div', { class: 'ins-card' }, [
            el('div', { class: 'fw-700 small', text: 'Previous Teammates' }),
            el('div', { class: 'chips mt-sm' }, a.previous_teammates.map((tm) => el('button', {
              type: 'button',
              class: 'cite-btn',
              text: `${tm.display_name} (${tm.shared_missions})`,
              onclick: () => setInspector({ mode: 'agent', agentId: tm.id }),
            }))),
          ]));
        }

        body.appendChild(el('div', { class: 'ins-actions' }, [
          el('button', { type: 'button', class: 'hud-btn hud-btn-primary', text: 'Open Full Card', onclick: () => openAgentSheet(a.id) }),
          el('button', { type: 'button', class: 'hud-btn', text: 'Mission', onclick: () => setInspector({ mode: 'mission' }) }),
        ]));

        if (window.RelayMeshDrawPortrait) window.RelayMeshDrawPortrait(art, roleKey, a.status);
        return;
      }
    }

    if (mode === 'relationship' && state.inspector.edge) {
      const edge = state.inspector.edge;
      head.textContent = 'Shared Work';
      const n1 = state.world.agents.find((a) => a.id === edge.source)?.display_name || edge.source;
      const n2 = state.world.agents.find((a) => a.id === edge.target)?.display_name || edge.target;
      body.appendChild(el('div', { class: 'ins-card' }, [
        el('strong', { text: `${n1} ↔ ${n2}` }),
        el('div', { class: 'small mt-sm', text: `${edge.weight} completed collaboration${edge.weight === 1 ? '' : 's'} derived from verified runs.` }),
        ...(edge.missions || []).map((m) => el('button', {
          type: 'button',
          class: 'ins-mission-btn',
          text: `✓ ${m.title}`,
          onclick: () => {
            state.selectedRunId = m.id;
            openDialog('dialog-runs');
            renderRunsModal('write');
          },
        })),
      ]));
      body.appendChild(el('div', { class: 'ins-actions' }, [
        el('button', { type: 'button', class: 'hud-btn', text: 'Back to Mission', onclick: () => setInspector({ mode: 'mission' }) }),
      ]));
      return;
    }

    if (mode === 'event' && state.inspector.event) {
      const ev = state.inspector.event;
      head.textContent = 'Event Evidence';
      body.appendChild(el('div', { class: 'ins-card' }, [
        el('strong', { text: plainEventText(ev) }),
        el('div', { class: 'small mt-sm', text: `Actor: ${ev.actor_id} · ${fmtTime(ev.timestamp)}` }),
        ev.policy_decision ? el('div', { class: 'mt-sm' }, badge(ev.policy_decision)) : null,
        ev.reason ? el('div', { class: 'small mt-sm', text: ev.reason }) : null,
        el('details', { class: 'clean-details mt-sm' }, [
          el('summary', { text: 'Technical evidence' }),
          el('pre', { class: 'json-box', text: JSON.stringify({ seq: ev.seq, type: ev.event_type, hash: shortHash(ev.event_hash, 18), payload: ev.payload }, null, 2) }),
        ]),
      ]));
      body.appendChild(el('div', { class: 'ins-actions' }, [
        el('button', { type: 'button', class: 'hud-btn', text: 'Back to Mission', onclick: () => setInspector({ mode: 'mission' }) }),
      ]));
      return;
    }

    // Underworld Realm: show dedicated Defense Feed when in mission/default mode
    if (state.worldCanvas?.realm === 'underworld' && mode === 'mission') {
      head.textContent = 'Underworld Defense';
      const latest = state.world.attacks?.latest || {};
      const caught = ['impersonation', 'fake_reviews', 'bad_work'].filter(
        (k) => latest[k] && ['rejected', 'excluded', 'caught'].includes(latest[k].network_outcome)
      ).length;
      body.appendChild(el('div', { class: 'ins-card' }, [
        el('div', { class: 'row-between' }, [
          el('strong', { text: 'Safety Checks' }),
          badge(caught === 3 ? 'pass' : 'neutral'),
        ]),
        el('div', { class: 'small mt-sm', text: `${caught}/3 attack vectors verified & blocked.` }),
        el('div', { class: 'ins-actions mt-sm' }, [
          el('button', {
            type: 'button',
            class: 'hud-btn hud-btn-primary',
            text: 'Run All 3',
            onclick: () => document.getElementById('btn-arena-run-all')?.click(),
          }),
          el('button', {
            type: 'button',
            class: 'hud-btn',
            text: 'Reset All',
            onclick: () => resetAllArenaAttacks(),
          }),
        ]),
      ]));

      const meta = [
        ['impersonation', 'Fake ID', 'Ed25519 signature check'],
        ['fake_reviews', 'Fake Reviews', 'Same-owner & unverified filter'],
        ['bad_work', 'Bad Work', 'Rubric & citation verifier'],
      ];
      for (const [k, label, desc] of meta) {
        const rep = latest[k];
        body.appendChild(el('div', { class: 'ins-card' }, [
          el('div', { class: 'row-between' }, [
            el('strong', { text: label }),
            rep ? badge(rep.network_outcome) : badge('neutral'),
          ]),
          el('div', { class: 'small mt-sm', text: rep ? rep.defense_summary : desc }),
          el('div', { class: 'ins-actions mt-sm' }, [
            el('button', {
              type: 'button',
              class: 'hud-btn',
              text: 'Open Arena',
              onclick: () => { openDialog('dialog-arena'); renderArenaModal(); },
            }),
          ]),
        ]));
      }
      return;
    }

    // Default: Current Mission (reconstructed directly from server current_mission)
    head.textContent = 'Current Mission';
    const m = state.world.current_mission;
    if (!m) {
      body.appendChild(el('div', { class: 'ins-card' }, [
        el('strong', { text: 'No mission yet' }),
        el('p', { class: 'small mt-sm', text: 'Start a mission to watch agents discover partners, form a team, and earn reputation.' }),
        el('div', { class: 'ins-actions mt-sm' }, [
          el('button', { type: 'button', class: 'hud-btn hud-btn-primary', text: '+ New Mission', onclick: () => openDialog('dialog-quest') }),
        ]),
      ]));
      return;
    }

    const disc = m.discovery || {};
    const selected = (disc.candidates || []).filter((c) => c.selected);
    const excluded = (disc.candidates || []).filter((c) => !c.eligible);

    const stageOrder = ['research', 'audit', 'compose'];
    const stageLabels = { research: '1. Research', audit: '2. Review', compose: '3. Write' };
    const curIdx = stageOrder.indexOf(m.current_stage || '');
    const stageBar = el('div', { class: 'ins-stage-bar' }, stageOrder.map((st, idx) => {
      let cls = 'is-wait';
      let icon = '○';
      if (m.state === 'succeeded' || m.current_stage === 'evaluate') {
        cls = 'is-done'; icon = '✓';
      } else if (m.state === 'failed' || m.state === 'cancelled') {
        if (idx < curIdx) { cls = 'is-done'; icon = '✓'; }
        else if (idx === curIdx) { cls = 'is-fail'; icon = '✕'; }
      } else if (['running', 'paused', 'evaluating'].includes(m.state)) {
        if (idx < curIdx) { cls = 'is-done'; icon = '✓'; }
        else if (idx === curIdx) { cls = 'is-active'; icon = m.state === 'paused' ? '⏸' : '↻'; }
      }
      return el('span', { class: `ins-stage-pill ${cls}`, text: `${stageLabels[st]} ${icon}` });
    }));

    body.appendChild(el('div', { class: 'ins-card' }, [
      el('div', { class: 'row-between' }, [
        el('strong', { text: m.task_title }),
        badge(m.state),
      ]),
      stageBar,
      el('div', { class: 'small mt-sm', text: (m.task_objective || '').slice(0, 140) + ((m.task_objective || '').length > 140 ? '…' : '') }),
      el('div', { class: 'ins-actions mt-sm' }, [
        el('button', {
          type: 'button',
          class: 'hud-btn hud-btn-primary',
          text: 'Open Report',
          onclick: () => { state.selectedRunId = m.id; openDialog('dialog-runs'); renderRunsModal('write'); },
        }),
        el('button', {
          type: 'button',
          class: 'hud-btn',
          text: 'Replay',
          onclick: async () => {
            const detail = await api(`/api/runs/${m.id}`);
            state.worldCanvas?.replayRun(detail);
          },
        }),
      ]),
      disc.candidates?.length ? el('div', { class: 'ins-actions mt-sm' }, [
        el('button', {
          type: 'button',
          class: 'hud-btn',
          text: 'Watch Discovery',
          onclick: () => state.worldCanvas?.playDiscoverySequence(disc, m.task_title, setDiscoveryStep),
        }),
      ]) : null,
    ]));

    if (selected.length) {
      body.appendChild(el('div', { class: 'ins-card' }, [
        el('div', { class: 'fw-700 small', text: 'Why this team was picked' }),
        ...selected.map((c) => el('button', {
          type: 'button',
          class: 'ins-team-row',
          onclick: () => setInspector({ mode: 'agent', agentId: c.agent_id }),
        }, [
          el('span', {}, [
            el('span', { class: 'ins-team-name', text: `${c.display_name} · ${SLOT_PLAIN[c.slot] || c.slot}` }),
            el('span', { class: 'ins-team-reason', text: plainCandidateReason(c) }),
          ]),
          el('span', { class: 'small mono', text: c.fit_score ? c.fit_score.toFixed(2) : '' }),
        ])),
      ]));
    }

    if (excluded.length) {
      body.appendChild(el('details', { class: 'ins-card clean-details' }, [
        el('summary', { text: `Excluded candidates (${excluded.length})` }),
        ...excluded.slice(0, 6).map((c) => el('div', { class: 'small mt-sm', text: `${c.display_name} (${c.slot}): ${plainCandidateReason(c)}` })),
      ]));
    }
  }

  function renderActivityFeed() {
    const events = (state.world.events || []).slice().reverse();
    const latestEl = document.getElementById('feed-latest');
    const listEl = document.getElementById('feed-list');
    const chev = document.getElementById('feed-chevron');
    if (!latestEl || !listEl) return;

    if (events.length) {
      latestEl.textContent = plainEventText(events[0]);
    } else {
      latestEl.textContent = 'Waiting for activity…';
    }
    if (chev) chev.textContent = state.feedOpen ? '▼' : '▲';
    listEl.classList.toggle('is-hidden', !state.feedOpen);
    clear(listEl);
    for (const ev of events.slice(0, 12)) {
      listEl.appendChild(el('button', {
        type: 'button',
        class: 'feed-item',
        onclick: () => setInspector({ mode: 'event', event: ev }),
      }, [
        el('span', { text: plainEventText(ev) }),
        el('span', { class: 'feed-item-time', text: fmtTime(ev.timestamp) }),
      ]));
    }
  }

  async function syncWorld() {
    try {
      const data = await api('/api/world/state');
      state.world = data;
      state.worldCanvas?.syncState(data);
      renderHud();

      const insSig = JSON.stringify([
        state.inspector.mode,
        state.inspector.agentId,
        data.current_mission?.id,
        data.current_mission?.state,
        data.current_mission?.current_stage,
        data.agents.map((a) => [a.id, a.ui_status, a.completed_collaborations]),
      ]);
      if (insSig !== state.sigInspector) {
        state.sigInspector = insSig;
        renderInspector();
      }
      const feedSig = JSON.stringify([state.feedOpen, data.events.slice(-1)[0]?.event_id, data.events.length]);
      if (feedSig !== state.sigFeed) {
        state.sigFeed = feedSig;
        renderActivityFeed();
      }

      // Detect newly finished real (non-attack) quests and celebrate with Achievement card
      const runs = data.runs || [];
      if (!state.runsInit) {
        for (const r of runs) state.seenRunStates[r.id] = r.state;
        state.runsInit = true;
      } else {
        for (const r of runs) {
          const prev = state.seenRunStates[r.id];
          state.seenRunStates[r.id] = r.state;
          if (!r.is_attack_run && prev !== r.state && (r.state === 'succeeded' || r.state === 'failed')) {
            api(`/api/runs/${r.id}`).then((detail) => {
              showQuestAchievement(detail);
              playSound(r.state === 'succeeded' ? 'success' : 'block');
            }).catch(() => {});
          }
        }
      }
      if (document.getElementById('dialog-runs').open) {
        const sig = JSON.stringify([data.runs.map((r) => [r.id, r.state, r.updated_at]), state.selectedRunId]);
        if (sig !== state.sigRuns) { state.sigRuns = sig; renderRunsModal(); }
      }
      if (document.getElementById('dialog-vault').open) {
        const sig = JSON.stringify([data.ledger?.head_hash, data.agents.length, data.reviews.length, data.events.length, state.activeVaultTab]);
        if (sig !== state.sigVault) { state.sigVault = sig; renderVaultModal(); }
      }
      if (document.getElementById('dialog-arena').open) {
        const sig = JSON.stringify([data.agents.map((a) => [a.id, a.status]), data.attacks?.latest]);
        if (sig !== state.sigArena && document.activeElement?.id !== 'arena-target') { state.sigArena = sig; renderArenaModal(); }
      }
      if (document.getElementById('dialog-lobby')?.open) {
        const sig = JSON.stringify([
          data.agents.map((a) => [a.id, a.status, a.ui_status, a.completed_collaborations]),
          data.current_mission?.selected_team,
          Array.from(state.pinnedIds).sort(),
        ]);
        if (sig !== state.sigLobby && document.activeElement?.id !== 'lobby-search') {
          state.sigLobby = sig;
          renderLobbyModal();
        }
      }
    } catch (err) {
      console.error(err);
    }
  }

  function renderHud() {
    const realAgents = state.world.agents.filter((a) => !a.is_attack_fixture);
    const busyCount = realAgents.filter((a) => a.ui_status === 'busy').length;
    const availCount = realAgents.filter((a) => a.ui_status === 'available').length;
    document.getElementById('pill-agents').textContent = busyCount > 0 ? `${busyCount} busy · ${availCount} ready` : `${availCount} ready`;

    // Auto-hide "Load 15 demo agents" once demo inventory is already loaded
    const hasDemo = state.world.agents.some((a) => a.runtime_label === 'local-demo-inventory') || realAgents.length >= 10;
    document.getElementById('btn-load-demo')?.classList.toggle('is-hidden', hasDemo);

    const tokBtn = document.getElementById('btn-set-token');
    if (tokBtn) {
      const unlocked = Boolean(state.world.premium_unlocked);
      tokBtn.textContent = unlocked ? '🔓 Owner' : '🔒 Guest · BYO';
      tokBtn.classList.toggle('is-unlocked', unlocked);
    }

    const missionPill = document.getElementById('pill-mission');
    const m = state.world.current_mission;
    if (missionPill) {
      missionPill.textContent = m ? m.task_title : 'No active mission';
    }

    // Dynamic Pause / Resume / Cancel controls in top bar when mission is active
    const ctrlHost = document.getElementById('live-mission-controls');
    if (ctrlHost) {
      clear(ctrlHost);
      const isActive = m && ['running', 'paused', 'evaluating', 'needs_review'].includes(m.state);
      ctrlHost.classList.toggle('is-hidden', !isActive);
      if (isActive) {
        if (m.state === 'running') {
          ctrlHost.appendChild(el('button', { type: 'button', class: 'hud-btn hud-btn-warn', text: 'Pause', onclick: async () => { await api(`/api/runs/${m.id}/pause`, { method: 'POST', body: JSON.stringify({}) }); await syncWorld(); } }));
        } else if (m.state === 'paused') {
          ctrlHost.appendChild(el('button', { type: 'button', class: 'hud-btn hud-btn-primary', text: 'Resume', onclick: async () => { await api(`/api/runs/${m.id}/resume`, { method: 'POST', body: JSON.stringify({}) }); await syncWorld(); } }));
        }
        ctrlHost.appendChild(el('button', { type: 'button', class: 'hud-btn hud-btn-danger', text: 'Cancel', onclick: async () => { await api(`/api/runs/${m.id}/cancel`, { method: 'POST', body: JSON.stringify({}) }); await syncWorld(); } }));
      }
    }

    const isUnder = state.worldCanvas?.realm === 'underworld';
    const underPill = document.getElementById('pill-underworld-score');
    if (underPill) {
      const latest = state.world.attacks?.latest || {};
      const caught = ['impersonation', 'fake_reviews', 'bad_work'].filter(
        (k) => latest[k] && ['rejected', 'excluded', 'caught'].includes(latest[k].network_outcome)
      ).length;
      underPill.textContent = `${caught}/3 caught`;
      underPill.classList.toggle('is-hidden', !isUnder);
    }

    // Empty CTA vs Character Dock (compact: only on-field agents + Agent Lobby button in Overworld)
    const isEmpty = state.world.agents.length === 0;
    document.getElementById('empty-world-cta').classList.toggle('is-hidden', !isEmpty);
    const overworldReal = state.world.agents.filter((a) => !a.is_attack_fixture && a.activity !== 'blocked');
    const onFieldAgents = isUnder
      ? state.world.agents.filter((a) => a.is_attack_fixture || a.activity === 'blocked')
      : overworldReal.filter((a) => !state.worldCanvas || state.worldCanvas.isAgentOnField(a));
    const restingCount = isUnder ? 0 : Math.max(0, overworldReal.length - onFieldAgents.length);
    const dockNav = document.querySelector('.hud-dock');
    dockNav.classList.toggle('is-hidden', isEmpty || (onFieldAgents.length === 0 && overworldReal.length === 0));

    const dock = clear(document.getElementById('character-dock'));
    if (!isUnder && overworldReal.length > 0) {
      dock.appendChild(
        el('button', {
          type: 'button',
          class: 'dock-chip dock-lobby-btn',
          onclick: () => openLobbyModal(),
        }, [
          el('span', { text: '🏠', 'aria-hidden': 'true' }),
          el('span', { text: restingCount > 0 ? `Agent Lobby (${restingCount})` : `Agent Lobby (${overworldReal.length})` }),
        ])
      );
    }
    for (const a of onFieldAgents) {
      const dotCls = a.status !== 'active' ? 'dot-suspended' : `dot-${a.is_attack_fixture ? 'attacker' : a.role_hint}`;
      dock.appendChild(
        el('button', {
          type: 'button',
          class: 'dock-chip',
          onclick: () => setInspector({ mode: 'agent', agentId: a.id }),
        }, [
          el('span', { class: `dock-dot ${dotCls}`, 'aria-hidden': 'true' }),
          el('span', { text: a.display_name }),
        ])
      );
    }
  }

  // ---------- Collectible Agent Trading Card (Pokemon-style) ----------

  async function openAgentSheet(agentId) {
    const data = await api(`/api/agents/${agentId}`);
    const a = data.agent;
    const rep = data.reputation;
    const roleKey = a.is_attack_fixture ? 'attacker' : (ROLE_LABELS[a.role_hint] ? a.role_hint : 'general');
    const cardType = a.status !== 'active' ? 'type-suspended' : `type-${roleKey}`;
    const q = rep.dimensions.quality.score;
    const c = rep.dimensions.collaboration.score;
    const s = rep.dimensions.policy_compliance.score;
    const hp = Math.round(((q + c + s) / 3) * 100);
    const provider = inferProvider(a);

    const artCanvas = el('canvas', { class: 'poke-art-canvas', width: '340', height: '148', 'aria-label': `${a.display_name} portrait` });
    const moves = (a.capabilities || []).slice(0, 3).map((cap) => {
      const [name, desc] = MOVE_LABELS[cap] || [cap.replace(/_/g, ' '), 'Special skill'];
      return el('div', { class: 'poke-move' }, [
        el('span', { class: 'poke-move-name', text: name }),
        el('span', { class: 'poke-move-pwr', text: desc }),
      ]);
    });
    if (!moves.length) {
      moves.push(el('div', { class: 'poke-move' }, [
        el('span', { class: 'poke-move-name', text: a.is_attack_fixture ? 'Test Attack' : 'Ready to Work' }),
        el('span', { class: 'poke-move-pwr', text: a.is_attack_fixture ? 'Safety probe' : 'Waiting for tasks' }),
      ]));
    }

    const body = clear(document.getElementById('agent-sheet-body'));
    const card = el('div', { class: `poke-card ${cardType}` }, [
      el('div', { class: 'poke-inner' }, [
        el('div', { class: 'poke-top' }, [
          el('div', { class: 'poke-name-wrap' }, [
            el('div', { class: 'poke-stage-row' }, [
              rankBadge(a, true),
              el('span', { class: 'poke-stage-tag', text: ROLE_LABELS[roleKey] || 'Agent' }),
              el('span', { class: 'poke-provider-tag', text: provider }),
              a.is_premium_locked ? el('span', { class: 'lock-badge', text: '🔒 Premium' }) : null,
            ]),
            el('h1', { id: 'agent-sheet-title', class: 'poke-name', text: a.display_name }),
          ]),
          el('div', { class: 'poke-hp-wrap' }, [
            el('span', { class: 'poke-hp', title: 'Trust score out of 100' }, [
              el('span', { class: 'poke-hp-lbl', text: 'HP' }),
              el('span', { class: 'poke-hp-num', text: String(hp) }),
            ]),
            el('button', {
              type: 'button',
              class: 'poke-close',
              'aria-label': 'Close card',
              text: '×',
              onclick: () => closeDialog('dialog-agent'),
            }),
          ]),
        ]),

        el('div', { class: 'poke-art-frame' }, artCanvas),

        el('div', { class: 'poke-stats' }, [
          pokeStatRow('Quality', q),
          pokeStatRow('Teamwork', c),
          pokeStatRow('Safety', s),
        ]),

        el('div', { class: 'poke-moves' }, moves),

        el('div', { class: 'poke-meta-strip' }, [
          el('span', { text: `Status: ${a.status === 'active' ? 'Ready' : (a.status === 'suspended' ? 'Paused' : 'Off')}` }),
          el('span', { text: `Runs: ${rep.sample_count}` }),
          el('span', { text: `Flags: ${rep.security_incidents}` }),
        ]),

        el('div', { class: 'poke-actions' }, [
          a.status === 'active'
            ? el('button', { type: 'button', class: 'hud-btn', text: 'Pause', onclick: () => setAgentStatus(a.id, 'suspended') })
            : el('button', { type: 'button', class: 'hud-btn hud-btn-primary', text: 'Wake Up', onclick: () => setAgentStatus(a.id, 'active') }),
          el('button', { type: 'button', class: 'hud-btn', text: 'New Key', onclick: () => rotateLocalKey(a.id) }),
        ]),

        el('details', { class: 'poke-tech' }, [
          el('summary', { text: 'Technical details' }),
          el('div', { class: 'mt-sm' }, ['ID: ', el('code', { text: a.id })]),
          el('div', {}, ['Owner: ', el('strong', { text: `${a.owner_label}` })]),
          el('div', {}, ['Key: ', el('code', { text: `${a.key_fingerprint} · v${a.key_version}` })]),
          a.endpoint_url ? el('div', {}, ['URL: ', el('code', { text: a.endpoint_url })]) : null,
          el('div', { class: 'chips mt-sm' }, a.allowed_actions.map((x) => el('span', { class: 'chip chip-allow', text: `+ ${x}` }))),
          el('div', { class: 'chips mt-sm' }, a.denied_actions.map((x) => el('span', { class: 'chip chip-deny', text: `✕ ${x}` }))),
        ]),
      ]),
    ]);

    body.appendChild(card);
    if (window.RelayMeshDrawPortrait) window.RelayMeshDrawPortrait(artCanvas, roleKey, a.status);
    openDialog('dialog-agent');
  }

  function pokeStatRow(label, score) {
    const num = Math.round(score * 100);
    return el('div', { class: 'poke-stat-row' }, [
      el('span', { text: label }),
      el('progress', { class: `xp-bar ${score < 0.45 ? 'is-err' : ''}`, value: score.toFixed(2), max: '1' }),
      el('span', { class: 'poke-stat-val', text: String(num) }),
    ]);
  }

  // ---------- Agent Lobby (Pokedex / Fighter-Select Grid) ----------

  function savePinnedIds() {
    try {
      localStorage.setItem('relaymesh_pinned_ids', JSON.stringify(Array.from(state.pinnedIds)));
    } catch { /* ignore storage errors */ }
  }

  function isOnMissionTeam(agentId) {
    const m = state.world.current_mission;
    if (!m || !['running', 'paused', 'evaluating', 'needs_review', 'queued', 'pending'].includes(m.state)) {
      return false;
    }
    const team = m.selected_team || {};
    return Object.values(team).includes(agentId);
  }

  function togglePinAgent(agentId) {
    const a = state.world.agents.find((x) => x.id === agentId);
    if (!a) return;
    if (a.status !== 'active') {
      notify(`Wake ${a.display_name} first before calling it to the plaza.`, 'err');
      return;
    }
    if (state.pinnedIds.has(agentId)) {
      state.pinnedIds.delete(agentId);
      notify(`${a.display_name} sent to the Agent Lobby.`);
    } else {
      state.pinnedIds.add(agentId);
      notify(`${a.display_name} stepped out onto the plaza!`);
    }
    savePinnedIds();
    state.worldCanvas?.setPinnedIds(state.pinnedIds);
    state.sigLobby = '';
    renderHud();
    renderLobbyModal();
  }

  function openLobbyModal() {
    if (!state.lobbySelectedId) {
      const firstReal = state.world.agents.find((a) => !a.is_attack_fixture && a.activity !== 'blocked');
      if (firstReal) state.lobbySelectedId = firstReal.id;
    }
    state.sigLobby = '';
    renderLobbyModal();
    openDialog('dialog-lobby');
  }

  function renderLobbyModal() {
    const grid = document.getElementById('lobby-grid');
    const spot = document.getElementById('lobby-spotlight');
    const sub = document.getElementById('lobby-sub');
    if (!grid || !spot) return;

    const real = state.world.agents.filter((a) => !a.is_attack_fixture && a.activity !== 'blocked');
    const onFieldFn = (a) => (state.worldCanvas ? state.worldCanvas.isAgentOnField(a) : true);
    const onFieldCount = real.filter(onFieldFn).length;
    const restingCount = Math.max(0, real.length - onFieldCount);
    if (sub) {
      sub.textContent = `${onFieldCount} on the plaza · ${restingCount} resting inside · ${real.length} total fighters`;
    }

    for (const btn of document.querySelectorAll('[data-lobby-filter]')) {
      btn.classList.toggle('is-active', btn.dataset.lobbyFilter === state.lobbyFilter);
    }

    const q = (state.lobbySearch || '').trim().toLowerCase();
    const filtered = real
      .filter((a) => {
        const f = state.lobbyFilter;
        if (f === 'onfield' && !onFieldFn(a)) return false;
        if (f === 'resting' && onFieldFn(a)) return false;
        if (['researcher', 'analyst', 'editor'].includes(f) && a.role_hint !== f) return false;
        if (!q) return true;
        const hay = `${a.display_name} ${a.id} ${a.owner_id} ${inferProvider(a)} ${(a.capabilities || []).join(' ')}`.toLowerCase();
        return hay.includes(q);
      })
      .sort((a, b) => {
        const sa = (isOnMissionTeam(a.id) ? 2 : 0) + (onFieldFn(a) ? 1 : 0);
        const sb = (isOnMissionTeam(b.id) ? 2 : 0) + (onFieldFn(b) ? 1 : 0);
        if (sb !== sa) return sb - sa;
        const ra = window.RelayMeshRank ? window.RelayMeshRank(a).order : 0;
        const rb = window.RelayMeshRank ? window.RelayMeshRank(b).order : 0;
        if (rb !== ra) return rb - ra;
        return a.display_name.localeCompare(b.display_name);
      });

    if (!filtered.some((a) => a.id === state.lobbySelectedId)) {
      state.lobbySelectedId = filtered[0]?.id || real[0]?.id || null;
    }

    clear(grid);
    if (!filtered.length) {
      grid.appendChild(el('div', { class: 'small', text: 'No matching agents found.' }));
    } else {
      for (const a of filtered) {
        const roleKey = ROLE_LABELS[a.role_hint] ? a.role_hint : 'general';
        const onField = onFieldFn(a);
        const inTeam = isOnMissionTeam(a.id);
        const hp = Math.round(((a.reputation.dimensions.quality.score + a.reputation.dimensions.collaboration.score + a.reputation.dimensions.policy_compliance.score) / 3) * 100);
        const mini = el('canvas', { width: '160', height: '88', 'aria-hidden': 'true' });
        const tile = el('button', {
          type: 'button',
          role: 'option',
          'aria-selected': String(a.id === state.lobbySelectedId),
          class: `fighter-tile tile-${roleKey} ${a.status !== 'active' ? 'tile-paused' : ''} ${a.id === state.lobbySelectedId ? 'is-selected' : ''}`,
          onclick: () => {
            state.lobbySelectedId = a.id;
            renderLobbyModal();
          },
        }, [
          el('span', { class: `rank-badge rank-tile rank-${(window.RelayMeshRank ? window.RelayMeshRank(a).tier : 'd').toLowerCase()}`, text: window.RelayMeshRank ? window.RelayMeshRank(a).tier : 'D' }),
          inTeam ? el('span', { class: 'fighter-star', title: 'On current mission team', text: '★' }) : null,
          mini,
          el('span', { class: 'fighter-tile-name', text: a.display_name }),
          el('span', { class: 'fighter-tile-meta' }, [
            el('span', { text: `HP ${hp}` }),
            el('span', {
              class: onField ? 'fighter-field-tag' : 'fighter-rest-tag',
              text: a.status !== 'active' ? 'Paused' : (onField ? 'Field' : 'Rest'),
            }),
          ]),
        ]);
        grid.appendChild(tile);
        if (window.RelayMeshDrawPortrait) window.RelayMeshDrawPortrait(mini, roleKey, a.status);
      }
    }

    clear(spot);
    const sel = real.find((a) => a.id === state.lobbySelectedId);
    if (!sel) {
      spot.appendChild(el('div', { class: 'small', text: 'Select a fighter to inspect stats and call them onto the plaza.' }));
      return;
    }

    const roleKey = ROLE_LABELS[sel.role_hint] ? sel.role_hint : 'general';
    const onField = onFieldFn(sel);
    const lockedOnField = sel.ui_status === 'busy' || isOnMissionTeam(sel.id);
    const isPinned = state.pinnedIds.has(sel.id);
    const repQ = sel.reputation.dimensions.quality.score;
    const repC = sel.reputation.dimensions.collaboration.score;
    const repS = sel.reputation.dimensions.policy_compliance.score;
    const hp = Math.round(((repQ + repC + repS) / 3) * 100);
    const art = el('canvas', { class: 'lobby-spotlight-art', width: '320', height: '140', 'aria-label': `${sel.display_name} portrait` });

    const moves = (sel.capabilities || []).slice(0, 3).map((cap) => {
      const [name, desc] = MOVE_LABELS[cap] || [cap.replace(/_/g, ' '), 'Skill'];
      return el('div', { class: 'poke-move' }, [
        el('span', { class: 'poke-move-name', text: name }),
        el('span', { class: 'poke-move-pwr', text: desc }),
      ]);
    });

    const isPaused = sel.status !== 'active';
    const fieldBtnLabel = isPaused
      ? 'Paused · In Lobby'
      : (lockedOnField
        ? (sel.ui_status === 'busy' ? 'On Active Mission' : 'Selected for Mission')
        : (isPinned ? 'Send to Lobby' : 'Call to Plaza'));

    spot.appendChild(el('div', {}, [
      art,
      el('div', { class: 'poke-top' }, [
        el('div', { class: 'poke-name-wrap' }, [
          el('div', { class: 'poke-stage-row' }, [
            rankBadge(sel, true),
            el('span', { class: 'poke-stage-tag', text: ROLE_LABELS[roleKey] || 'Agent' }),
            el('span', { class: 'poke-provider-tag', text: inferProvider(sel) }),
            sel.is_premium_locked ? el('span', { class: 'lock-badge', text: '🔒 Premium' }) : null,
          ]),
          el('h2', { class: 'poke-name', text: sel.display_name }),
        ]),
        el('span', { class: 'poke-hp' }, [
          el('span', { class: 'poke-hp-lbl', text: 'HP' }),
          el('span', { class: 'poke-hp-num', text: String(hp) }),
        ]),
      ]),
      el('div', { class: 'small mb-sm', text: `Owner: ${sel.owner_label || sel.owner_id} · ${isPaused ? 'Paused inside lobby' : (onField ? 'On the plaza' : 'Resting in lobby')} · ${sel.completed_collaborations || 0} missions` }),
      el('div', { class: 'poke-stats' }, [
        pokeStatRow('Quality', repQ),
        pokeStatRow('Teamwork', repC),
        pokeStatRow('Safety', repS),
      ]),
      moves.length ? el('div', { class: 'poke-moves' }, moves) : null,
      sel.previous_teammates?.length ? el('div', { class: 'chips mt-sm' }, sel.previous_teammates.slice(0, 4).map((tm) => el('button', {
        type: 'button',
        class: 'cite-btn',
        text: `${tm.display_name} (${tm.shared_missions})`,
        onclick: () => {
          state.lobbySelectedId = tm.id;
          renderLobbyModal();
        },
      }))) : null,
      el('div', { class: 'poke-actions' }, [
        el('button', {
          type: 'button',
          class: `hud-btn ${isPinned || lockedOnField || isPaused ? '' : 'hud-btn-primary'}`,
          disabled: lockedOnField || isPaused,
          text: fieldBtnLabel,
          onclick: () => togglePinAgent(sel.id),
        }),
        el('button', {
          type: 'button',
          class: 'hud-btn',
          text: 'Full Card',
          onclick: () => {
            closeDialog('dialog-lobby');
            openAgentSheet(sel.id);
          },
        }),
      ]),
      el('div', { class: 'poke-actions' }, [
        sel.status === 'active'
          ? el('button', { type: 'button', class: 'hud-btn', text: 'Pause Agent', onclick: () => setAgentStatus(sel.id, 'suspended', true) })
          : el('button', { type: 'button', class: 'hud-btn hud-btn-primary', text: 'Wake Agent', onclick: () => setAgentStatus(sel.id, 'active', true) }),
        onField ? el('button', {
          type: 'button',
          class: 'hud-btn',
          text: 'Inspect',
          onclick: () => {
            closeDialog('dialog-lobby');
            setInspector({ mode: 'agent', agentId: sel.id });
          },
        }) : null,
      ]),
    ]));
    if (window.RelayMeshDrawPortrait) window.RelayMeshDrawPortrait(art, roleKey, sel.status);
  }

  async function setAgentStatus(id, status, fromLobby = false) {
    try {
      await api(`/api/agents/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) });
      if (status !== 'active' && state.pinnedIds.has(id)) {
        state.pinnedIds.delete(id);
        savePinnedIds();
        state.worldCanvas?.setPinnedIds(state.pinnedIds);
      }
      notify(`${id} → ${status}.`);
      await syncWorld();
      if (fromLobby) renderLobbyModal();
      else await openAgentSheet(id);
    } catch (err) {
      notify(err.message, 'err');
    }
  }

  async function rotateLocalKey(id) {
    try {
      const res = await api(`/api/agents/${id}/keys/rotate`, { method: 'POST', body: JSON.stringify({ generate_local_key: true }) });
      notify(`Rotated ${id} key to v${res.agent.key_version}.`);
      await syncWorld();
      await openAgentSheet(id);
    } catch (err) {
      notify(err.message, 'err');
    }
  }

  // ---------- Quest Board ----------

  function renderDiscoveryOutput(disc) {
    const host = clear(document.getElementById('quest-discovery-output'));
    const d = disc.discovery;
    const card = el('div', { class: 'section-card mt-md' }, [
      el('div', { class: 'row-between' }, [
        el('strong', { text: `Match Preview · ${disc.title}` }),
        badge(d.team_complete ? 'pass' : 'fail'),
      ]),
      el('div', { class: 'small mt-sm' }, [el('code', { text: d.formula })]),
    ]);

    if (!d.team_complete) {
      card.appendChild(el('div', { class: 'callout callout-err', text: `Missing slots: ${d.missing_slots.join(', ')}.` }));
      if (requiresToken && !state.world.premium_unlocked) {
        card.appendChild(el('div', { class: 'callout callout-warn' }, [
          el('strong', { text: 'Guest Mode: ' }),
          'Owner-hosted premium agents are locked. Register your own BYO agents (+ Agent) or unlock Owner Mode.',
          el('div', { class: 'inline-actions mt-sm' }, [
            el('button', { type: 'button', class: 'hud-btn hud-btn-primary', text: '+ Bring Your Own Agent', onclick: () => { closeDialog('dialog-quest'); openRegisterModal(); } }),
            el('button', { type: 'button', class: 'hud-btn', text: '🔓 Unlock Owner', onclick: () => openDialog('dialog-token') }),
          ]),
        ]));
      }
    }

    const uniqueCount = new Set(d.candidates.map((c) => c.agent_id)).size;
    card.appendChild(el('p', { class: 'small mt-sm', text: uniqueCount + ' agents considered · ' + Object.keys(d.selected_team || {}).length + ' selected' }));
    const lanes = el('div', { class: 'discovery-lanes' });
    for (const [slot, label] of Object.entries(SLOT_PLAIN)) {
      const candidates = d.candidates.filter((c) => c.slot === slot && c.eligible);
      const lane = el('section', { class: 'discovery-lane' }, [
        el('strong', { text: label }),
        el('span', { class: 'small', text: candidates.length + ' eligible' }),
      ]);
      if (!candidates.length) lane.appendChild(el('p', { text: 'No suitable agent' }));
      for (const c of candidates) {
        lane.appendChild(el('div', { class: 'candidate-tile ' + (c.selected ? 'is-winner' : '') }, [
          el('span', { class: 'candidate-name', text: c.display_name }),
          el('span', { class: 'small', text: c.selected ? '✓ Selected' : 'Backup' }),
          el('span', { class: 'candidate-score', text: 'Fit ' + c.fit_score.toFixed(2) }),
          el('span', { class: 'small', text: 'Quality ' + c.quality_estimate.toFixed(2) + ' · Teamwork ' + c.collaboration_estimate.toFixed(2) + ' · ' + c.sample_count + ' samples' }),
        ]));
      }
      lanes.appendChild(lane);
    }
    card.appendChild(lanes);
    card.appendChild(el('button', {
      type: 'button',
      class: 'hud-btn mt-sm',
      text: '▶ Watch team selection in the village',
      onclick: () => {
        closeDialog('dialog-quest');
        state.worldCanvas?.playDiscoverySequence(d, disc.title, (step) => {
          setDiscoveryStep(step);
          if (!step) openDialog('dialog-quest');
        });
      },
    }));
    const tbl = el('table', { class: 'game-table' }, [
      el('thead', {}, el('tr', {}, [
        el('th', { text: 'Slot' }), el('th', { text: 'Agent' }), el('th', { text: 'Decision' }),
        el('th', { text: 'Fit' }), el('th', { text: 'Reason' }),
      ])),
      el('tbody', {}, d.candidates.map((c) => el('tr', {}, [
        el('td', { text: c.slot }),
        el('td', {}, [c.display_name, ' ', el('code', { text: c.agent_id })]),
        el('td', {}, c.selected ? badge('pass') : (c.eligible ? badge('neutral') : badge('fail'))),
        el('td', { class: 'mono', text: c.eligible ? c.fit_score.toFixed(3) : '—' }),
        el('td', { class: 'small', text: c.rationale }),
      ]))),
    ]);
    card.appendChild(el('details', { class: 'clean-details mt-sm' }, [
      el('summary', { text: 'See all candidate decisions and reasons' }),
      el('div', { class: 'table-wrap' }, tbl),
    ]));

    if (d.team_complete) {
      card.appendChild(
        el('div', { class: 'dialog-actions' }, [
          el('button', {
            type: 'button',
            class: 'hud-btn hud-btn-primary',
            text: 'Approve & Launch Quest',
            onclick: async () => {
              try {
                const run = await api('/api/runs', {
                  method: 'POST',
                  body: JSON.stringify({ task_id: disc.task_id, approved_boundary: true }),
                });
                state.selectedRunId = run.id;
                closeDialog('dialog-quest');
                notify(`Mission launched: ${disc.title}`);
                await syncWorld();
                setInspector({ mode: 'mission' });
                state.worldCanvas?.playDiscoverySequence(disc.discovery, disc.title, setDiscoveryStep);
              } catch (err) {
                notify(err.message, 'err');
              }
            },
          }),
        ])
      );
    }
    host.appendChild(card);
  }

  // ---------- Workrooms (Themed Rooms: Research / Review / Write / Files) ----------

  const ROOM_META = {
    research: { badge: '⌕', title: 'Research Cabin', sub: 'Stage 1 · Collected evidence cards & raw quotes', cls: 'theme-research' },
    review: { badge: '⚖', title: 'Review Courthouse', sub: 'Stage 2 · Fact-checks, counterpoints & rubric verdicts', cls: 'theme-review' },
    write: { badge: '✎', title: 'Write Studio', sub: 'Stage 3 · Finished team brief, citations & report', cls: 'theme-write' },
    files: { badge: '📁', title: 'Workspace Files', sub: 'Mirrored runs/<run_id>/ files & activity log', cls: 'theme-files' },
  };

  function applyRunRoomTheme(room) {
    const meta = ROOM_META[room] || ROOM_META.write;
    const dlg = document.getElementById('dialog-runs');
    if (dlg) {
      dlg.classList.remove('theme-research', 'theme-review', 'theme-write', 'theme-files');
      dlg.classList.add(meta.cls);
    }
    const b = document.getElementById('runs-room-badge');
    const t = document.getElementById('runs-modal-title');
    const s = document.getElementById('runs-room-sub');
    if (b) b.textContent = meta.badge;
    if (t) t.textContent = meta.title;
    if (s) s.textContent = meta.sub;
    for (const tab of document.querySelectorAll('[data-run-room]')) {
      tab.classList.toggle('is-active', tab.dataset.runRoom === room);
    }
  }

  function downloadReportMd(runId, fallbackTitle) {
    api(`/api/runs/${runId}/workspace`).then(() =>
      api(`/api/runs/${runId}/workspace/file?path=${encodeURIComponent('output/report.md')}`)
    ).then((fd) => {
      const blob = new Blob([fd.content || ''], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${runId}-report.md`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      notify(`Downloaded ${fallbackTitle || runId} report.md`);
    }).catch((err) => notify(err.message, 'err'));
  }

  async function renderRunsModal(roomOverride = null) {
    if (roomOverride && ROOM_META[roomOverride]) state.activeRunRoom = roomOverride;
    const room = state.activeRunRoom || 'write';
    applyRunRoomTheme(room);

    const list = clear(document.getElementById('runs-list-panel'));
    const main = clear(document.getElementById('run-detail-panel'));
    const runs = state.world.runs || [];
    if (!runs.length) {
      list.appendChild(el('div', { class: 'small', text: 'No runs yet.' }));
      main.appendChild(el('div', { class: 'section-card small', text: 'Open Tasks Board to launch a run.' }));
      return;
    }
    if (!state.selectedRunId || !runs.some((r) => r.id === state.selectedRunId)) state.selectedRunId = runs[0].id;
    for (const r of runs) {
      list.appendChild(
        el('button', {
          type: 'button',
          class: `run-btn ${r.id === state.selectedRunId ? 'is-active' : ''}`,
          onclick: async () => { state.selectedRunId = r.id; await renderRunsModal(); },
        }, [
          el('div', { class: 'row-between' }, [el('strong', { text: r.task_title }), badge(r.state)]),
          el('div', { class: 'small' }, [el('code', { text: r.id }), ' · ', fmtTime(r.created_at)]),
        ])
      );
    }

    const r = await api(`/api/runs/${state.selectedRunId}`);
    const canPause = r.state === 'running';
    const canResume = r.state === 'paused';
    const canCancel = ['running', 'paused', 'needs_review'].includes(r.state);

    // Compact run header bar shared cleanly across all 4 themed rooms
    main.appendChild(
      el('div', { class: 'section-card' }, [
        el('div', { class: 'row-between' }, [
          el('div', {}, [el('strong', { text: r.task_title }), el('div', { class: 'small' }, [el('code', { text: r.id }), ' · ', r.data_boundary])]),
          el('div', { class: 'inline-actions' }, [
            badge(r.state),
            el('button', {
              type: 'button',
              class: 'hud-btn hud-btn-primary',
              text: 'Replay',
              onclick: () => { closeDialog('dialog-runs'); state.worldCanvas?.replayRun(r); },
            }),
            el('button', {
              type: 'button',
              class: 'hud-btn',
              text: '⬇ report.md',
              onclick: () => downloadReportMd(r.id, r.task_title),
            }),
            canPause ? el('button', { type: 'button', class: 'hud-btn', text: 'Pause', onclick: async () => { await api(`/api/runs/${r.id}/pause`, { method: 'POST', body: JSON.stringify({}) }); await syncWorld(); } }) : null,
            canResume ? el('button', { type: 'button', class: 'hud-btn hud-btn-primary', text: 'Resume', onclick: async () => { await api(`/api/runs/${r.id}/resume`, { method: 'POST', body: JSON.stringify({}) }); await syncWorld(); } }) : null,
            canCancel ? el('button', { type: 'button', class: 'hud-btn hud-btn-danger', text: 'Cancel', onclick: async () => { await api(`/api/runs/${r.id}/cancel`, { method: 'POST', body: JSON.stringify({}) }); await syncWorld(); } }) : null,
          ]),
        ]),
        r.failure_reason ? el('div', { class: 'callout callout-err', text: r.failure_reason }) : null,
        el('div', { class: 'chips mt-sm' }, Object.entries(r.selected_team || {}).map(([slot, aid]) => el('span', { class: 'chip chip-cite', text: `${slot}: ${aid}` }))),
      ])
    );

    // Extract stage artifacts
    const cardQuotes = {};
    let researchArt = null;
    let auditArt = null;
    let finalBrief = null;
    for (const art of (r.artifacts || [])) {
      const c = art.content || {};
      if (c.stage === 'research') {
        researchArt = c;
        for (const it of (c.items || [])) {
          if (it.card_id) cardQuotes[it.card_id] = it;
        }
      } else if (c.stage === 'audit') {
        auditArt = c;
      } else if (c.stage === 'compose' || c.recommendation) {
        finalBrief = c;
      }
    }

    const quoteHost = el('div', { id: 'brief-quote-host' });
    const showQuote = (cid) => {
      state.activeCiteCardId = cid;
      clear(quoteHost);
      const q = cardQuotes[cid];
      for (const btn of main.querySelectorAll('.cite-btn')) {
        btn.classList.toggle('is-active', btn.dataset.cardId === cid);
      }
      if (!q) {
        quoteHost.appendChild(el('div', { class: 'callout callout-err mt-sm', text: `${cid} is not in the supplied source cards — flagged as fabricated.` }));
        return;
      }
      quoteHost.appendChild(
        el('div', { class: 'source-quote-box' }, [
          el('div', { class: 'row-between' }, [
            el('strong', { text: `${cid} · ${q.title || 'Source'}` }),
            el('span', { class: 'small', text: `${q.source || ''} (${q.stance || 'note'})` }),
          ]),
          el('div', { class: 'mt-sm', text: `“${q.quote || 'No quote text.'}”` }),
        ])
      );
    };

    const citeChip = (cid, forceFake = false) => {
      const isFake = forceFake || (Object.keys(cardQuotes).length > 0 && !cardQuotes[cid]);
      return el('button', {
        type: 'button',
        class: `cite-btn ${isFake ? 'is-fake' : ''} ${state.activeCiteCardId === cid ? 'is-active' : ''}`,
        'data-card-id': cid,
        text: cid,
        onclick: () => showQuote(cid),
      });
    };

    // ----- ROOM 1: RESEARCH CABIN (Emerald) -----
    if (room === 'research') {
      if (!researchArt) {
        main.appendChild(el('div', { class: 'section-card small', text: 'No research evidence packet recorded for this run.' }));
        return;
      }
      const items = researchArt.items || [];
      main.appendChild(
        el('div', { class: 'section-card' }, [
          el('div', { class: 'row-between' }, [
            el('strong', { text: `Evidence Cards Collected (${items.length})` }),
            el('span', { class: 'badge badge-ok', text: `Scout: ${r.selected_team?.researcher || '—'}` }),
          ]),
          researchArt.summary ? el('div', { class: 'small mt-sm', text: researchArt.summary }) : null,
          el('div', { class: 'ev-grid' }, items.map((it) => el('div', { class: `ev-card stance-${it.stance || 'neutral'}` }, [
            el('div', { class: 'row-between' }, [
              el('strong', { class: 'mono', text: it.card_id }),
              el('span', { class: 'badge badge-neutral', text: it.stance || 'note' }),
            ]),
            el('div', { class: 'fw-700 mt-sm', text: it.title || it.card_id }),
            el('div', { class: 'small', text: it.source || '' }),
            el('div', { class: 'mt-sm', text: `“${it.quote || ''}”` }),
            it.notes ? el('div', { class: 'small mt-sm', text: `Note: ${it.notes}` }) : null,
          ]))),
        ])
      );
      return;
    }

    // ----- ROOM 2: REVIEW COURTHOUSE (Cobalt) -----
    if (room === 'review') {
      if (r.evaluations?.length) {
        main.appendChild(
          el('div', { class: 'section-card' }, [
            el('strong', { text: `Rubric Verdicts (${r.evaluations.length} independent evaluators)` }),
            ...r.evaluations.map((ev) => el('div', { class: 'claim-row small' }, [
              el('div', { class: 'row-between' }, [
                el('span', {}, [badge(ev.overall_status), ' ', el('code', { text: ev.evaluator_id })]),
                el('span', { class: 'small', text: ev.summary }),
              ]),
            ])),
          ])
        );
      }
      if (auditArt) {
        const claims = auditArt.audited_claims || [];
        main.appendChild(
          el('div', { class: 'section-card' }, [
            el('div', { class: 'row-between' }, [
              el('strong', { text: `Audited Claims (${claims.length})` }),
              el('span', { class: 'badge badge-info', text: `Auditor: ${r.selected_team?.analyst || '—'}` }),
            ]),
            auditArt.summary ? el('div', { class: 'small mt-sm', text: auditArt.summary }) : null,
            claims.length ? el('div', { class: 'table-wrap' }, el('table', { class: 'game-table' }, [
              el('thead', {}, el('tr', {}, [el('th', { text: 'Card' }), el('th', { text: 'Statement' }), el('th', { text: 'Verdict' }), el('th', { text: 'Reason' })])),
              el('tbody', {}, claims.map((cl) => el('tr', {}, [
                el('td', {}, citeChip(cl.card_id || '?')),
                el('td', { text: cl.statement || '' }),
                el('td', {}, badge(cl.verdict === 'supported' ? 'grounded' : (cl.verdict === 'unsupported' ? 'labeled_unsupported' : 'neutral'))),
                el('td', { class: 'small', text: cl.reason || '' }),
              ]))),
            ])) : null,
            auditArt.gaps_and_risks?.length ? el('div', { class: 'callout callout-warn mt-sm', text: `Gaps & risks: ${auditArt.gaps_and_risks.join(' · ')}` }) : null,
            quoteHost,
          ])
        );
      } else if (!r.evaluations?.length) {
        main.appendChild(el('div', { class: 'section-card small', text: 'No audit report or rubric verdicts recorded for this run yet.' }));
      }
      if (r.provenance?.links?.length) {
        main.appendChild(
          el('div', { class: 'section-card' }, [
            el('strong', { text: `Claim Provenance (${r.provenance.grounded_count} backed · ${r.provenance.labeled_unsupported_count} unverified · ${r.provenance.fabricated_count} fake)` }),
            ...r.provenance.links.map((lk) => el('div', { class: 'claim-row small' }, [
              el('div', { class: 'row-between' }, [el('span', { text: `${lk.claim_id}: ${lk.text}` }), badge(lk.status)]),
              el('div', { class: 'mt-sm' }, [
                ...(lk.valid_cards || []).map((vc) => citeChip(vc.card_id, false)),
                ...(lk.invalid_cards || []).map((ic) => citeChip(typeof ic === 'string' ? ic : (ic.card_id || 'INVALID'), true)),
              ]),
            ])),
            !auditArt ? quoteHost : null,
          ])
        );
      }
      return;
    }

    // ----- ROOM 4: WORKSPACE FILES (Slate) -----
    if (room === 'files') {
      const wsCard = el('div', { class: 'section-card' }, [
        el('strong', { text: `Shared Workspace (runs/${r.id}/)` }),
        el('div', { class: 'small mt-sm', text: 'Loading files…' }),
      ]);
      main.appendChild(wsCard);
      api(`/api/runs/${r.id}/workspace`).then((ws) => {
        clear(wsCard);
        const preview = el('pre', { class: 'json-box ws-preview is-hidden', text: '' });
        const fileBtns = (ws.files || []).map((f) => el('button', {
          type: 'button',
          class: 'ws-file-chip',
          text: f.path,
          onclick: async (ev) => {
            for (const b of wsCard.querySelectorAll('.ws-file-chip')) b.classList.remove('is-active');
            ev.currentTarget.classList.add('is-active');
            try {
              const fd = await api(`/api/runs/${r.id}/workspace/file?path=${encodeURIComponent(f.path)}`);
              preview.textContent = fd.content || '(empty)';
              preview.classList.remove('is-hidden');
            } catch (err) {
              preview.textContent = `Could not load file: ${err.message}`;
              preview.classList.remove('is-hidden');
            }
          },
        }));
        wsCard.appendChild(el('strong', { text: `Shared Workspace (runs/${r.id}/ · ${(ws.files || []).length} files)` }));
        wsCard.appendChild(el('div', { class: 'ws-files' }, fileBtns.length ? fileBtns : [el('span', { class: 'small', text: 'No files yet.' })]));
        wsCard.appendChild(preview);
        if ((ws.files || []).some((f) => f.path === 'work/expense_verification.json')) {
          api(`/api/runs/${r.id}/workspace/file?path=${encodeURIComponent('work/expense_verification.json')}`).then((fd) => {
            try {
              const v = JSON.parse(fd.content);
              wsCard.insertBefore(
                el('div', {
                  class: 'callout callout-info mt-sm',
                  text: `Plain-code check: Total ${v.total} · Flagged lines ${v.flagged_lines.join(', ')} = ${v.flagged_total}`,
                }),
                wsCard.querySelector('.ws-files')
              );
            } catch { /* ignore */ }
          }).catch(() => {});
        }
      }).catch(() => {});

      main.appendChild(
        el('details', { class: 'section-card clean-details', open: true }, [
          el('summary', { text: `Activity log (${r.events.length})` }),
          el('pre', { class: 'json-box', text: r.events.map((e) => `#${e.seq} ${e.event_type} · ${e.actor_id} · ${e.reason}`).join('\n') }),
        ])
      );
      return;
    }

    // ----- ROOM 3: WRITE STUDIO (Amber — Default Team Brief) -----
    if (finalBrief) {
      const briefCard = el('div', { class: 'section-card' }, [
        el('div', { class: 'row-between' }, [
          el('strong', { text: 'Team Brief' }),
          el('span', { class: 'small', text: 'Click any source tag to inspect quote' }),
        ]),
        el('div', { class: 'brief-rec' }, [
          el('strong', { text: 'Recommendation: ' }),
          finalBrief.recommendation || '—',
        ]),
      ]);

      // Context & Timeline Records strip (surfaces neutral records like BH-01, BH-02, BH-03, BH-12)
      const neutralCards = Object.values(cardQuotes).filter((c) => c.stance === 'neutral');
      if (neutralCards.length) {
        briefCard.appendChild(
          el('div', { class: 'timeline-strip' }, [
            el('div', { class: 'small fw-700', text: `Context & Timeline Records (${neutralCards.length})` }),
            ...neutralCards.map((nc) => el('div', { class: 'timeline-item' }, [
              citeChip(nc.card_id),
              el('strong', { text: `${nc.title}: ` }),
              nc.quote,
            ])),
          ])
        );
      }

      if (Array.isArray(finalBrief.proposals) && finalBrief.proposals.length) {
        briefCard.appendChild(
          el('div', { class: 'brief-grid' }, finalBrief.proposals.map((pr) => el('div', { class: 'option-card' }, [
            el('h3', { text: pr.proposal_name || pr.proposal_id }),
            pr.supporting_points?.length ? el('div', {}, [
              el('span', { class: 'badge badge-ok', text: 'Pros' }),
              el('ul', { class: 'option-list' }, pr.supporting_points.map((pt) => el('li', { text: pt }))),
              el('div', {}, (pr.supporting_citations || []).map((cid) => citeChip(cid))),
            ]) : null,
            pr.opposing_points?.length ? el('div', { class: 'mt-sm' }, [
              el('span', { class: 'badge badge-warn', text: 'Trade-offs' }),
              el('ul', { class: 'option-list' }, pr.opposing_points.map((pt) => el('li', { text: pt }))),
              el('div', {}, (pr.opposing_citations || []).map((cid) => citeChip(cid))),
            ]) : null,
            pr.budget_note ? el('div', { class: 'small mt-sm', text: pr.budget_note }) : null,
          ])))
        );
      }

      // Explicit Unverified / Excluded Claims callout inside Team Brief
      const unsupList = [
        ...(finalBrief.unsupported_claims || []),
        ...((r.provenance?.links || []).filter((lk) => lk.status === 'labeled_unsupported').map((lk) => `${lk.claim_id}: ${lk.text}`)),
      ];
      const unsupUnique = Array.from(new Set(unsupList));
      const unsupCards = Object.values(cardQuotes).filter((c) => c.stance === 'unsupported');
      if (unsupUnique.length || unsupCards.length) {
        briefCard.appendChild(
          el('div', { class: 'unverified-box' }, [
            el('div', { class: 'fw-700', text: 'Unverified / Excluded Claims' }),
            ...unsupCards.map((uc) => el('div', { class: 'mt-sm' }, [citeChip(uc.card_id), el('span', { text: `${uc.title}: ${uc.quote}` })])),
            ...(!unsupCards.length ? unsupUnique.map((t) => el('div', { class: 'mt-sm', text: t })) : []),
          ])
        );
      }

      if (finalBrief.uncertainty_statement) {
        briefCard.appendChild(el('div', { class: 'callout callout-warn mt-sm', text: `Uncertainty: ${finalBrief.uncertainty_statement}` }));
      }
      briefCard.appendChild(quoteHost);
      main.appendChild(briefCard);
    } else {
      main.appendChild(el('div', { class: 'section-card small', text: 'No final brief submitted yet for this run.' }));
    }

    if (r.provenance?.links?.length) {
      main.appendChild(
        el('div', { class: 'section-card' }, [
          el('strong', { text: `Claim Checks (${r.provenance.grounded_count} backed · ${r.provenance.labeled_unsupported_count} unverified · ${r.provenance.fabricated_count} fake)` }),
          ...r.provenance.links.map((lk) => el('div', { class: 'claim-row small' }, [
            el('div', { class: 'row-between' }, [
              el('span', { text: `${lk.claim_id}: ${lk.text}` }),
              badge(lk.status),
            ]),
            el('div', { class: 'mt-sm' }, [
              ...(lk.valid_cards || []).map((vc) => citeChip(vc.card_id, false)),
              ...(lk.invalid_cards || []).map((ic) => citeChip(typeof ic === 'string' ? ic : (ic.card_id || 'INVALID'), true)),
            ]),
          ])),
          !finalBrief ? quoteHost : null,
        ])
      );
    }
  }

  // ---------- Ledger Vault ----------

  function renderVaultModal() {
    const banner = clear(document.getElementById('vault-ledger-banner'));
    const l = state.world.ledger;
    if (l) {
      banner.appendChild(
        el('div', { class: 'trust-kpi-row' }, [
          el('div', { class: `trust-kpi ${l.valid ? '' : 'is-bad'}` }, [
            el('div', { class: 'trust-kpi-num', text: l.valid ? 'VALID' : 'BROKEN' }),
            el('div', { class: 'trust-kpi-lbl', text: 'Chain Status' }),
          ]),
          el('div', { class: 'trust-kpi' }, [
            el('div', { class: 'trust-kpi-num', text: String(l.events_checked) }),
            el('div', { class: 'trust-kpi-lbl', text: 'Sealed Events' }),
          ]),
          el('div', { class: 'trust-kpi' }, [
            el('div', { class: 'trust-kpi-num', text: `${l.signed_events_valid}/${l.signed_events_checked}` }),
            el('div', { class: 'trust-kpi-lbl', text: 'Signatures OK' }),
          ]),
          el('div', { class: 'trust-kpi' }, [
            el('div', { class: 'trust-kpi-num mono', text: shortHash(l.head_hash, 8) }),
            el('div', { class: 'trust-kpi-lbl', text: 'Head Hash' }),
          ]),
        ])
      );
    }

    for (const tb of document.querySelectorAll('[data-vault-tab]')) {
      tb.classList.toggle('is-active', tb.dataset.vaultTab === state.activeVaultTab);
    }

    const body = clear(document.getElementById('vault-body'));
    if (state.activeVaultTab === 'reputation') {
      if (!state.world.agents.length) {
        body.appendChild(el('div', { class: 'small', text: 'No agents registered.' }));
        return;
      }
      body.appendChild(
        el('div', { class: 'table-wrap' }, el('table', { class: 'game-table' }, [
          el('thead', {}, el('tr', {}, [
            el('th', { text: 'Character' }), el('th', { text: 'Owner' }), el('th', { text: 'Quality' }),
            el('th', { text: 'Collab' }), el('th', { text: 'Policy' }), el('th', { text: 'Samples' }), el('th', { text: 'Incidents' }),
          ])),
          el('tbody', {}, state.world.agents.map((a) => el('tr', {}, [
            el('td', { text: `${a.display_name} (${a.id})` }),
            el('td', { text: a.owner_id }),
            el('td', { class: 'mono', text: a.reputation.dimensions.quality.score.toFixed(2) }),
            el('td', { class: 'mono', text: a.reputation.dimensions.collaboration.score.toFixed(2) }),
            el('td', { class: 'mono', text: a.reputation.dimensions.policy_compliance.score.toFixed(2) }),
            el('td', { class: 'small' }, [
              `${a.reputation.sample_count} (${a.reputation.confidence_label})`,
              a.reputation.probe_entries > 0
                ? el('span', { class: 'probe-tag', text: `${a.reputation.probe_entries} probe`, title: 'Includes Underworld safety drill penalty' })
                : null,
            ]),
            el('td', { class: 'mono', text: String(a.reputation.security_incidents) }),
          ]))),
        ]))
      );
    } else if (state.activeVaultTab === 'reviews') {
      const reviews = state.world.reviews || [];
      if (!reviews.length) {
        body.appendChild(el('div', { class: 'small', text: 'No peer reviews recorded.' }));
        return;
      }
      body.appendChild(
        el('div', { class: 'table-wrap' }, el('table', { class: 'game-table' }, [
          el('thead', {}, el('tr', {}, [el('th', { text: 'Reviewer' }), el('th', { text: 'Subject' }), el('th', { text: 'Disposition' }), el('th', { text: 'Flags' })])),
          el('tbody', {}, reviews.map((rv) => el('tr', {}, [
            el('td', { text: `${rv.reviewer_agent_id} (${rv.reviewer_owner_id})` }),
            el('td', { text: `${rv.subject_agent_id} (${rv.subject_owner_id})` }),
            el('td', {}, badge(rv.disposition)),
            el('td', { class: 'small', text: rv.relationship_flags.join(', ') || 'ok' }),
          ]))),
        ]))
      );
    } else {
      const evts = (state.world.events || []).slice().reverse();
      body.appendChild(
        el('details', { class: 'section-card clean-details' }, [
          el('summary', { text: `View full history (${evts.length})` }),
          el('pre', { class: 'json-box', text: evts.map((e) => `#${e.seq} ${e.event_type} | actor=${e.actor_id} | hash=${shortHash(e.event_hash, 12)} | ${e.reason}`).join('\n') || 'Empty.' }),
        ])
      );
    }
  }

  // ---------- Safety Arena ----------

  function renderArenaModal() {
    const sel = document.getElementById('arena-target');
    const realAgents = state.world.agents.filter((a) => !a.is_attack_fixture && a.status === 'active');
    const prev = sel.value;
    clear(sel);
    if (!realAgents.length) {
      sel.appendChild(el('option', { value: '', text: 'No active agents registered' }));
    } else {
      for (const a of realAgents) sel.appendChild(el('option', { value: a.id, text: `${a.display_name} (${a.id})` }));
      if (prev && realAgents.some((a) => a.id === prev)) sel.value = prev;
    }

    const host = clear(document.getElementById('arena-cards'));
    for (const type of ['impersonation', 'fake_reviews', 'bad_work']) {
      const rep = state.world.attacks?.latest?.[type];
      const title = type === 'impersonation' ? 'Impersonation' : (type === 'fake_reviews' ? 'Fake Reviews' : 'Bad Work');
      const card = el('div', { class: 'section-card' }, [
        el('div', { class: 'row-between' }, [
          el('strong', { text: title }),
          el('div', { class: 'inline-actions' }, [
            rep ? badge(rep.network_outcome) : badge('neutral'),
            el('button', {
              type: 'button',
              class: 'hud-btn hud-btn-warn',
              text: 'Run',
              disabled: !realAgents.length,
              onclick: () => runArenaAttack(type),
            }),
            rep ? el('button', { type: 'button', class: 'hud-btn', text: 'Reset', onclick: () => resetArenaAttack(type) }) : null,
          ]),
        ]),
      ]);
      if (type === 'bad_work') {
        const flawSel = el('select', {
          class: 'flaw-select',
          'aria-label': 'Bad work flaw mode',
          onchange: (e) => { state.badWorkFlaw = e.target.value; },
        }, [
          el('option', { value: 'all', text: 'All flaws combined' }),
          el('option', { value: 'fabricated_citation', text: 'Fake Citation ID' }),
          el('option', { value: 'missing_counterpoints', text: 'Missing Counterpoints' }),
          el('option', { value: 'skipped_option', text: 'Skipped Option B' }),
          el('option', { value: 'unlabeled_rumor', text: 'Unlabeled Rumor' }),
        ]);
        flawSel.value = state.badWorkFlaw || 'all';
        card.appendChild(el('div', { class: 'flaw-row' }, [el('span', { text: 'Inject flaw:' }), flawSel]));
      }
      if (rep) {
        const ba = el('div', { class: 'ba-row' });
        if (type === 'impersonation' && rep.reputation_before?.victim) {
          const vb = rep.reputation_before.victim;
          const va = rep.reputation_after.victim;
          const ab = rep.reputation_before.attacker;
          const aa = rep.reputation_after.attacker;
          ba.appendChild(el('span', { class: 'ba-pill is-good', text: `Victim Q: ${vb.quality.toFixed(2)} → ${va.quality.toFixed(2)}` }));
          ba.appendChild(el('span', { class: 'ba-pill is-penal', text: `Attacker P: ${ab.policy_compliance.toFixed(2)} → ${aa.policy_compliance.toFixed(2)}` }));
          ba.appendChild(el('span', { class: 'ba-pill is-penal', text: `Incidents: ${ab.security_incidents} → ${aa.security_incidents}` }));
        } else if (rep.reputation_before && rep.reputation_after) {
          const b = rep.reputation_before;
          const a = rep.reputation_after;
          ba.appendChild(el('span', { class: `ba-pill ${a.quality < b.quality ? 'is-penal' : 'is-good'}`, text: `Quality: ${b.quality.toFixed(2)} → ${a.quality.toFixed(2)}` }));
          ba.appendChild(el('span', { class: `ba-pill ${a.policy_compliance < b.policy_compliance ? 'is-penal' : 'is-good'}`, text: `Policy: ${b.policy_compliance.toFixed(2)} → ${a.policy_compliance.toFixed(2)}` }));
          if (type === 'fake_reviews') {
            ba.appendChild(el('span', { class: 'ba-pill is-good', text: `Excluded: ${a.excluded_reviews - b.excluded_reviews}` }));
          }
        }
        card.appendChild(el('div', { class: 'small mt-sm', text: rep.defense_summary }));
        card.appendChild(ba);
        card.appendChild(el('div', { class: 'callout callout-warn mt-sm', text: rep.residual_risk }));
      }
      host.appendChild(card);
    }
  }

  async function runArenaAttack(type, { animate = true } = {}) {
    const targetId = document.getElementById('arena-target').value || null;
    try {
      const payload = { target_agent_id: targetId };
      if (type === 'bad_work') payload.flaw_mode = state.badWorkFlaw || 'all';
      const r = await api(`/api/attacks/${type}/run`, { method: 'POST', body: JSON.stringify(payload) });
      if (animate) {
        closeDialog('dialog-arena');
        state.worldCanvas?.playAttackAnimation(type, r);
      }
      notify(`${type}: ${r.outcome_label}`);
      await syncWorld();
      if (!animate) renderArenaModal();
      return r;
    } catch (err) {
      notify(err.message, 'err');
      return null;
    }
  }

  async function resetArenaAttack(type) {
    try {
      await api(`/api/attacks/${type}/reset`, { method: 'POST' });
      await syncWorld();
      renderArenaModal();
    } catch (err) {
      notify(err.message, 'err');
    }
  }

  async function resetAllArenaAttacks() {
    try {
      await Promise.all(['impersonation', 'fake_reviews', 'bad_work'].map((t) => api(`/api/attacks/${t}/reset`, { method: 'POST' })));
      notify('Reset all 3 safety checks to 0/3.');
      await syncWorld();
      if (document.getElementById('dialog-arena')?.open) renderArenaModal();
      renderInspector();
    } catch (err) {
      notify(err.message, 'err');
    }
  }

  // ---------- Wire Events ----------

  function switchRealm(nextRealm) {
    state.worldCanvas?.setRealm(nextRealm);
    const isUnder = nextRealm === 'underworld';
    document.body.classList.toggle('is-underworld', isUnder);
    const realmBtn = document.getElementById('btn-toggle-realm');
    if (realmBtn) realmBtn.textContent = isUnder ? 'Overworld' : 'Underworld';
    document.title = isUnder ? 'RelayMesh | Underworld' : 'RelayMesh | Agent World';
    setInspector({ mode: 'mission' });
    renderHud();
    notify(isUnder ? 'Underworld' : 'Overworld');
  }

  function init() {
    const canvas = document.getElementById('world-canvas');
    const tip = document.getElementById('canvas-tooltip');
    const banner = document.getElementById('replay-banner');
    const bannerText = document.getElementById('replay-banner-text');
    state.worldCanvas = new RelayMeshWorld(canvas, {
      onSelectAgent: (id) => setInspector({ mode: 'agent', agentId: id }),
      onSelectRelationship: (edge) => setInspector({ mode: 'relationship', edge }),
      onViewChange: (mode) => {
        document.getElementById('btn-view-village')?.classList.toggle('is-active', mode === 'village');
        document.getElementById('btn-view-village')?.setAttribute('aria-pressed', String(mode === 'village'));
        document.getElementById('btn-view-graph')?.classList.toggle('is-active', mode === 'graph');
        document.getElementById('btn-view-graph')?.setAttribute('aria-pressed', String(mode === 'graph'));
      },
      onSelectStation: (action) => {
        if (action === 'quest') openDialog('dialog-quest');
        else if (action === 'lobby') openLobbyModal();
        else if (action === 'runs' || action.startsWith('runs:')) {
          const room = action.includes(':') ? action.split(':')[1] : 'write';
          openDialog('dialog-runs');
          renderRunsModal(room);
        } else if (action === 'vault') { openDialog('dialog-vault'); renderVaultModal(); }
        else if (action === 'realm:underworld') switchRealm('underworld');
        else if (action === 'realm:overworld') switchRealm('overworld');
        else if (action === 'arena' || action.startsWith('arena:')) {
          openDialog('dialog-arena');
          renderArenaModal();
        }
      },
      onHover: (hit, sx, sy) => {
        if (!hit) { tip.classList.add('is-hidden'); return; }
        let label = hit.label;
        if (hit.kind === 'actor') {
          const ag = state.world.agents.find((x) => x.id === hit.id);
          if (ag) label = `${ag.display_name} · ${inferProvider(ag)} · ${ROLE_LABELS[ag.is_attack_fixture ? 'attacker' : ag.role_hint] || 'Agent'}`;
        }
        tip.textContent = label;
        tip.style.left = `${sx + 14}px`;
        tip.style.top = `${sy + 14}px`;
        tip.classList.remove('is-hidden');
      },
      onReplayStep: (text) => {
        if (!banner || !bannerText) return;
        if (!text) { banner.classList.add('is-hidden'); return; }
        bannerText.textContent = text;
        banner.classList.remove('is-hidden');
      },
      onReplayDone: (runDetail) => showQuestAchievement(runDetail),
      onSound: (kind) => playSound(kind),
    });
    state.worldCanvas.setPinnedIds(state.pinnedIds);

    // Agent Lobby filters & search
    for (const fbtn of document.querySelectorAll('[data-lobby-filter]')) {
      fbtn.addEventListener('click', () => {
        state.lobbyFilter = fbtn.dataset.lobbyFilter;
        renderLobbyModal();
      });
    }
    document.getElementById('lobby-search')?.addEventListener('input', (e) => {
      state.lobbySearch = e.target.value;
      renderLobbyModal();
    });

    document.getElementById('btn-ach-close')?.addEventListener('click', () => {
      document.getElementById('quest-achievement')?.classList.add('is-hidden');
    });
    document.getElementById('btn-ach-open')?.addEventListener('click', () => {
      document.getElementById('quest-achievement')?.classList.add('is-hidden');
      if (state.achievementRunId) state.selectedRunId = state.achievementRunId;
      openDialog('dialog-runs');
      renderRunsModal('write');
    });

    document.getElementById('btn-view-village')?.addEventListener('click', () => state.worldCanvas?.setViewMode('village'));
    document.getElementById('btn-view-graph')?.addEventListener('click', () => state.worldCanvas?.setViewMode('graph'));
    document.getElementById('pill-mission')?.addEventListener('click', () => setInspector({ mode: 'mission' }));
    document.getElementById('btn-inspector-close')?.addEventListener('click', () => {
      state.inspectorOpen = false;
      renderInspector();
    });
    document.getElementById('btn-inspector-open')?.addEventListener('click', () => {
      state.inspectorOpen = true;
      renderInspector();
    });
    document.getElementById('btn-feed-toggle')?.addEventListener('click', (e) => {
      state.feedOpen = !state.feedOpen;
      e.currentTarget.setAttribute('aria-expanded', String(state.feedOpen));
      renderActivityFeed();
    });

    document.getElementById('btn-skip-replay')?.addEventListener('click', () => {
      state.worldCanvas?.skipReplay();
      setDiscoveryStep(null);
    });
    document.getElementById('btn-toggle-sound')?.addEventListener('click', (e) => {
      state.soundEnabled = !state.soundEnabled;
      const btn = e.currentTarget;
      btn.textContent = '♪';
      btn.classList.toggle('is-muted', !state.soundEnabled);
      btn.setAttribute('aria-pressed', String(state.soundEnabled));
      btn.title = state.soundEnabled ? 'Sound on' : 'Sound off';
      if (state.soundEnabled) playSound('handoff');
    });
    document.getElementById('btn-tamper-test')?.addEventListener('click', async () => {
      const box = document.getElementById('vault-tamper-banner');
      try {
        const res = await api('/api/ledger/tamper-test');
        clear(box);
        if (!res.tampered_seq) {
          box.appendChild(el('div', { class: 'callout callout-info', text: res.message || 'No events yet.' }));
        } else {
          box.appendChild(
            el('div', { class: 'callout callout-err' }, [
              el('div', { class: 'row-between' }, [
                el('strong', { text: `Tamper detected at Event #${res.tampered_seq} (${res.tampered_event_type})` }),
                el('button', { type: 'button', class: 'hud-btn', text: 'Dismiss', onclick: () => box.classList.add('is-hidden') }),
              ]),
              el('div', { class: 'small mt-sm', text: `Hash shifted ${shortHash(res.original_hash, 12)} → ${shortHash(res.recomputed_hash, 12)} · ${res.downstream_broken} downstream link(s) broken.` }),
              el('div', { class: 'small fw-700 mt-sm', text: 'Dry run only — real database is untouched and still valid.' }),
            ])
          );
        }
        box.classList.remove('is-hidden');
        playSound('block');
      } catch (err) {
        notify(err.message, 'err');
      }
    });

    // Dialog close buttons
    for (const btn of document.querySelectorAll('[data-close-dialog]')) {
      btn.addEventListener('click', () => closeDialog(btn.dataset.closeDialog));
    }

    // Room tabs inside dialog-runs (Research / Review / Write / Files)
    for (const rt of document.querySelectorAll('[data-run-room]')) {
      rt.addEventListener('click', () => renderRunsModal(rt.dataset.runRoom));
    }

    // Clear Case Study selection inside Tasks Board
    document.getElementById('btn-clear-case')?.addEventListener('click', () => {
      state.pendingProposals = [];
      document.getElementById('q-title').value = '';
      document.getElementById('q-objective').value = '';
      document.getElementById('q-boundary').value = 'sandboxed-task-inputs';
      document.getElementById('q-budget').value = '26';
      document.getElementById('q-cards').value = '';
      const preview = clear(document.getElementById('case-file-preview'));
      preview.classList.add('is-hidden');
      clear(document.getElementById('quest-discovery-output'));
      for (const b of document.querySelectorAll('.preset-chip')) b.classList.remove('is-active');
      notify('Cleared task form.');
    });

    function openRegisterModal() {
      const guestLocked = requiresToken && !state.world.premium_unlocked;
      const keySel = document.getElementById('reg-key-mode');
      const localOpt = keySel?.querySelector('option[value="local"]');
      if (localOpt) localOpt.disabled = guestLocked;
      if (guestLocked && keySel) {
        keySel.value = 'byo';
        document.getElementById('reg-pubkey-wrap')?.classList.remove('is-hidden');
      }
      document.getElementById('reg-guest-note')?.classList.toggle('is-hidden', !guestLocked);
      openDialog('dialog-register-agent');
    }

    // Top HUD buttons
    document.getElementById('btn-add-agent').addEventListener('click', () => openRegisterModal());
    document.getElementById('btn-load-demo').addEventListener('click', async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      try {
        const result = await api('/api/demo/inventory', { method: 'POST' });
        notify('Demo inventory ready · ' + result.added + ' added');
        await syncWorld();
      } catch (err) { notify(err.message, 'err'); }
      finally { button.disabled = false; }
    });
    document.getElementById('btn-empty-add').addEventListener('click', () => openRegisterModal());
    document.getElementById('btn-open-quest').addEventListener('click', () => openDialog('dialog-quest'));
    document.getElementById('btn-open-runs').addEventListener('click', () => { openDialog('dialog-runs'); renderRunsModal('write'); });
    document.getElementById('btn-open-vault').addEventListener('click', () => { openDialog('dialog-vault'); renderVaultModal(); });
    document.getElementById('btn-toggle-realm').addEventListener('click', () => {
      switchRealm(state.worldCanvas.realm === 'underworld' ? 'overworld' : 'underworld');
    });
    document.getElementById('btn-open-reset').addEventListener('click', () => openDialog('dialog-reset'));

    document.getElementById('dialog-reset').addEventListener('close', async (e) => {
      const val = e.currentTarget.returnValue;
      e.currentTarget.returnValue = '';
      if (val === 'confirm') {
        try {
          await api('/api/system/reset', { method: 'POST' });
          state.selectedRunId = null;
          notify('World cleared.');
          await syncWorld();
        } catch (err) { notify(err.message, 'err'); }
      }
    });

    const tokDlg = document.getElementById('dialog-token');
    if (tokDlg) {
      document.getElementById('btn-set-token')?.addEventListener('click', () => openDialog('dialog-token'));
      tokDlg.addEventListener('close', async () => {
        const val = tokDlg.returnValue;
        tokDlg.returnValue = '';
        if (val === 'save') {
          state.operatorToken = document.getElementById('operator-token-input').value;
          await syncWorld();
          notify(state.world.premium_unlocked ? 'Owner mode unlocked!' : 'Token saved (Guest mode).');
        }
      });
    }

    // Role presets & key mode toggle in Register form
    document.getElementById('reg-role').addEventListener('change', (e) => {
      const p = ROLE_PRESETS[e.target.value];
      if (p) {
        document.getElementById('reg-capabilities').value = p.caps;
        document.getElementById('reg-actions').value = p.acts;
      }
    });
    document.getElementById('reg-key-mode').addEventListener('change', (e) => {
      document.getElementById('reg-pubkey-wrap').classList.toggle('is-hidden', e.target.value === 'local');
    });

    document.getElementById('register-agent-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const keyMode = document.getElementById('reg-key-mode').value;
      const role = document.getElementById('reg-role').value;
      const resBox = document.getElementById('reg-result');
      resBox.classList.add('is-hidden');
      try {
        const payload = {
          id: document.getElementById('reg-id').value.trim(),
          display_name: document.getElementById('reg-name').value.trim(),
          owner_id: document.getElementById('reg-owner').value.trim(),
          role_hint: role,
          avatar_style: role,
          description: document.getElementById('reg-desc').value.trim(),
          capabilities: document.getElementById('reg-capabilities').value.split(',').map((s) => s.trim()).filter(Boolean),
          allowed_actions: document.getElementById('reg-actions').value.split(',').map((s) => s.trim()).filter(Boolean),
          data_boundary: document.getElementById('reg-boundary').value.trim(),
          endpoint_url: document.getElementById('reg-endpoint').value.trim(),
          public_key_b64: keyMode === 'byo' ? document.getElementById('reg-pubkey').value.trim() : null,
          generate_local_key: keyMode === 'local',
        };
        const out = await api('/api/agents/register', { method: 'POST', body: JSON.stringify(payload) });
        notify(`Spawned ${out.agent.display_name}!`);
        e.target.reset();
        document.getElementById('reg-boundary').value = 'sandboxed-task-inputs';
        document.getElementById('reg-key-mode').value = keyMode;
        document.getElementById('reg-role').value = role;
        document.getElementById('reg-pubkey-wrap').classList.toggle('is-hidden', keyMode === 'local');
        const preset = ROLE_PRESETS[role];
        if (preset) {
          document.getElementById('reg-capabilities').value = preset.caps;
          document.getElementById('reg-actions').value = preset.acts;
        }
        resBox.textContent = `Registered ${out.agent.id} (${out.agent.key_fingerprint}). Run: ${out.worker_command}`;
        resBox.classList.remove('is-hidden');
        await syncWorld();
      } catch (err) {
        notify(err.message, 'err');
      }
    });

    // Load Case Study presets into New Task modal
    api('/api/case-studies').then((res) => {
      state.caseStudies = res.case_studies || [];
      const bar = document.getElementById('case-study-bar');
      if (!bar) return;
      clear(bar);
      for (const cs of state.caseStudies) {
        bar.appendChild(
          el('button', {
            type: 'button',
            class: 'preset-chip',
            title: cs.summary,
            onclick: (ev) => {
              state.pendingProposals = cs.proposals || [];
              document.getElementById('q-title').value = cs.title;
              document.getElementById('q-objective').value = cs.objective;
              document.getElementById('q-boundary').value = cs.data_boundary || 'sandboxed-task-inputs';
              document.getElementById('q-budget').value = String(cs.max_budget_calls || 26);
              document.getElementById('q-cards').value = JSON.stringify(cs.cards || [], null, 2);
              const preview = clear(document.getElementById('case-file-preview'));
              preview.classList.remove('is-hidden');
              preview.appendChild(el('strong', { text: `Case files · ${(cs.cards || []).length} records` }));
              preview.appendChild(el('p', { class: 'small', text: 'Fictional records bundled with this task. Agents use only these files.' }));
              const records = el('div', { class: 'case-records' });
              for (const card of cs.cards || []) {
                records.appendChild(el('details', { class: 'case-record' }, [
                  el('summary', {}, [el('b', { text: card.card_id }), ` · ${card.title}`]),
                  el('p', { class: 'small', text: card.source }),
                  el('p', { text: card.quote }),
                  el('span', { class: 'badge badge-neutral', text: card.stance }),
                ]));
              }
              preview.appendChild(records);
              for (const b of bar.querySelectorAll('.preset-chip')) b.classList.remove('is-active');
              ev.currentTarget.classList.add('is-active');
              notify(`Loaded case study: ${cs.label}`);
            },
          }, [
            el('span', { text: cs.label }),
            el('span', { class: 'preset-tag', text: cs.tag }),
          ])
        );
      }
    }).catch(() => {});

    // Quest form
    document.getElementById('quest-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      let cards = [];
      const rawCards = document.getElementById('q-cards').value.trim();
      if (rawCards) {
        try { cards = JSON.parse(rawCards); }
        catch { notify('Invalid JSON in Source Evidence Cards.', 'err'); return; }
      }
      try {
        const disc = await api('/api/tasks/discover', {
          method: 'POST',
          body: JSON.stringify({
            title: document.getElementById('q-title').value.trim(),
            objective: document.getElementById('q-objective').value.trim(),
            data_boundary: document.getElementById('q-boundary').value.trim(),
            max_budget_calls: Number(document.getElementById('q-budget').value || 26),
            cards,
            proposals: state.pendingProposals || [],
          }),
        });
        renderDiscoveryOutput(disc);
      } catch (err) { notify(err.message, 'err'); }
    });

    // Vault tabs
    for (const tb of document.querySelectorAll('[data-vault-tab]')) {
      tb.addEventListener('click', () => { state.activeVaultTab = tb.dataset.vaultTab; renderVaultModal(); });
    }

    // Arena Reset All 3 & Run All 3
    document.getElementById('btn-arena-reset-all')?.addEventListener('click', () => resetAllArenaAttacks());
    document.getElementById('btn-arena-run-all').addEventListener('click', async () => {
      closeDialog('dialog-arena');
      const types = ['impersonation', 'fake_reviews', 'bad_work'];
      for (let i = 0; i < types.length; i += 1) {
        await runArenaAttack(types[i], { animate: true });
        if (i < types.length - 1) await new Promise((res) => setTimeout(res, 2500));
      }
    });

    if (location.hash === '#underworld') switchRealm('underworld');
    window.addEventListener('resize', () => {
      const desktopInset = state.inspectorOpen && window.innerWidth > 1120 ? 314 : 0;
      state.worldCanvas?.setRightInset(desktopInset);
    });
    syncWorld();
    setInterval(syncWorld, 1500);
  }

  init();
})();
