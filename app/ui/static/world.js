(() => {
  'use strict';

  /**
   * RelayMesh 2D Dual-Realm Diorama Engine (Locked Viewport).
   * - Overworld: sunlit floating island village with stone pavers, lily-pad pond, fences,
   *   drifting cloud shadows, chimney smoke, distinct role silhouettes, active footpath glow,
   *   and smooth Replay choreography.
   * - Underworld: obsidian cavern with glowing magma channels, embers, and live attack
   *   aftermath scenes (Fake ID shield bounce, Fake Reviews sockpuppet ring, Bad Work altar).
   */

  const WORLD_W = 1400;
  const WORLD_H = 880;

  const OVERWORLD_STATIONS = {
    commons: { id: 'commons', label: 'Town Fountain', x: 700, y: 465, r: 74, action: null },
    quest: { id: 'quest', label: 'Tasks', x: 700, y: 205, r: 66, action: 'quest' },
    archive: { id: 'archive', label: 'Research', x: 280, y: 315, r: 80, action: 'runs:research' },
    audit: { id: 'audit', label: 'Review', x: 430, y: 635, r: 74, action: 'runs:review' },
    studio: { id: 'studio', label: 'Write', x: 1110, y: 330, r: 80, action: 'runs:write' },
    vault: { id: 'vault', label: 'Trust', x: 995, y: 635, r: 76, action: 'vault' },
    bench: { id: 'bench', label: 'Agent Lobby', x: 185, y: 615, r: 86, action: 'lobby' },
    portal: { id: 'portal', label: 'Underworld', x: 1235, y: 590, r: 64, action: 'realm:underworld' },
  };

  const UNDERWORLD_STATIONS = {
    crucible: { id: 'crucible', label: 'Run All Checks', x: 700, y: 400, r: 84, action: 'arena' },
    imp: { id: 'imp', label: 'Fake ID', x: 310, y: 390, r: 80, action: 'arena:impersonation' },
    sybil: { id: 'sybil', label: 'Fake Reviews', x: 700, y: 618, r: 80, action: 'arena:fake_reviews' },
    badwork: { id: 'badwork', label: 'Bad Work', x: 1090, y: 390, r: 80, action: 'arena:bad_work' },
    portal_up: { id: 'portal_up', label: 'Overworld', x: 700, y: 180, r: 66, action: 'realm:overworld' },
  };

  const TREES = [
    [100, 128, 34], [190, 98, 26], [390, 95, 32], [540, 88, 25], [860, 92, 30], [1005, 102, 31],
    [1325, 225, 28], [105, 430, 30], [1325, 415, 27], [85, 755, 34], [290, 780, 26],
    [610, 785, 28], [820, 782, 31], [1230, 765, 36], [1345, 705, 24],
  ];

  const FLOWERS = [];
  for (let i = 0; i < 60; i += 1) {
    FLOWERS.push({
      x: 90 + ((i * 197 + 41) % (WORLD_W - 180)),
      y: 120 + ((i * 131 + 73) % (WORLD_H - 220)),
      c: ['#fff7d6', '#ffd1dc', '#d6f0ff', '#ffe29a'][i % 4],
      p: (i * 0.7) % (Math.PI * 2),
    });
  }

  const PAVERS = [];
  for (let i = 0; i < 26; i += 1) {
    const ang = (i / 26) * Math.PI * 2;
    const rad = i % 2 === 0 ? 142 : 108;
    PAVERS.push({
      x: 700 + Math.cos(ang) * rad,
      y: 465 + Math.sin(ang) * (rad * 0.7),
      rx: 12 + (i % 3) * 3,
      ry: 7 + (i % 2) * 2,
    });
  }

  const EMBERS = [];
  for (let i = 0; i < 42; i += 1) {
    EMBERS.push({
      x: 80 + ((i * 211 + 37) % (WORLD_W - 160)),
      y: 100 + ((i * 157 + 29) % (WORLD_H - 180)),
      spd: 14 + (i % 5) * 6,
      r: 1.8 + (i % 3) * 0.9,
      p: i * 0.9,
    });
  }

  const ROLE_COLORS = {
    researcher: { body: '#248f68', hat: '#1b6d50', accent: '#a7f3d0' },
    analyst: { body: '#2d63c8', hat: '#1f4999', accent: '#bfdbfe' },
    editor: { body: '#d47422', hat: '#a84f14', accent: '#fef3c7' },
    general: { body: '#1f8394', hat: '#155c69', accent: '#cffafe' },
    attacker: { body: '#6b275f', hat: '#3d1035', accent: '#fda4af' },
  };

  function getAgentRank(agent) {
    if (!agent) return { tier: 'D', title: 'Rookie', bg: '#334155', fg: '#f1f5f9', border: '#94a3b8', order: 2 };
    if (agent.is_attack_fixture) {
      return { tier: 'P', title: 'Probe', bg: '#3b0764', fg: '#f3e8ff', border: '#a855f7', order: 0 };
    }
    const rep = agent.reputation || {};
    const dims = rep.dimensions || {};
    const q = Number(dims.quality?.score ?? 0.5);
    const c = Number(dims.collaboration?.score ?? 0.5);
    const s = Number(dims.policy_compliance?.score ?? 0.5);
    const hp = Math.round(((q + c + s) / 3) * 100);
    const missions = Number(agent.completed_collaborations || 0);
    const samples = Number(rep.sample_count || 0);
    const incidents = Number(rep.security_incidents || 0);

    if ((incidents > 0 && s < 0.48) || hp < 44) {
      return { tier: 'F', title: 'Flagged', bg: '#7f1d1d', fg: '#fee2e2', border: '#ef4444', order: 1 };
    }
    if (hp >= 76 && missions >= 4) {
      return { tier: 'S', title: 'Grandmaster', bg: '#78350f', fg: '#fef3c7', border: '#fbbf24', order: 6 };
    }
    if (hp >= 65 && missions >= 2) {
      return { tier: 'A', title: 'Veteran', bg: '#4c1d95', fg: '#ede9fe', border: '#c084fc', order: 5 };
    }
    if (hp >= 56 && missions >= 1) {
      return { tier: 'B', title: 'Adept', bg: '#0c4a6e', fg: '#e0f2fe', border: '#38bdf8', order: 4 };
    }
    if (samples >= 1 || missions >= 1) {
      return { tier: 'C', title: 'Challenger', bg: '#064e3b', fg: '#d1fae5', border: '#34d399', order: 3 };
    }
    return { tier: 'D', title: 'Rookie', bg: '#334155', fg: '#f1f5f9', border: '#94a3b8', order: 2 };
  }

  class RelayMeshWorld {
    constructor(canvas, callbacks = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.cb = callbacks;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || false;

      this.realm = 'overworld';
      this.viewMode = 'village';
      this.cam = { x: WORLD_W / 2, y: WORLD_H / 2, zoom: 1 };
      this.rightInset = 0;
      this.hover = null;

      this.actors = new Map();
      this.relationships = [];
      this.currentMission = null;
      this.selectedAgentId = null;
      this.selectedEdgeKey = null;
      this.pinnedIds = new Set();
      this.replayTeamIds = new Set();
      this.discoveryAnim = null;
      this.packets = [];
      this.particles = [];
      this.smoke = [];
      this.popups = [];
      this.attackAnim = null;
      this.ledgerValid = true;
      this.attackLatest = {};
      this.seenEventIds = new Set();
      this.initializedEvents = false;
      this.activeStations = new Set();
      this.activePathKey = null;
      this.replayTimers = [];
      this.replaying = false;
      this.time = 0;
      this.lastFrame = 0;

      // Preload bespoke transparent building PNG sprites (CSP-safe 'self')
      this.buildingSprites = {};
      for (const [k, url] of Object.entries({
        archive: '/static/assets/research_cabin.png',
        audit: '/static/assets/review_court.png',
        studio: '/static/assets/write_studio.png',
        lobby: '/static/assets/agent_lobby.png',
        impersonation: '/static/assets/altar_fake_id.png',
        fake_reviews: '/static/assets/altar_fake_reviews.png',
        bad_work: '/static/assets/altar_bad_work.png',
      })) {
        const img = new Image();
        img.src = url;
        this.buildingSprites[k] = img;
      }

      this._bind();
      this._resize();
      requestAnimationFrame((t) => this._loop(t));
    }

    setViewMode(mode) {
      if (mode !== 'village' && mode !== 'graph') return;
      this.viewMode = mode;
      this.hover = null;
      this.cb.onViewChange?.(mode);
    }

    setSelection({ agentId = null, edgeKey = null } = {}) {
      this.selectedAgentId = agentId;
      this.selectedEdgeKey = edgeKey;
    }

    _lobbyDoor() {
      const b = OVERWORLD_STATIONS.bench;
      return { x: b.x + 68, y: b.y + 34 };
    }

    _currentMissionTeamIds() {
      return new Set(Object.values(this.currentMission?.selected_team || {}));
    }

    _isMissionActive() {
      const st = this.currentMission?.state;
      return Boolean(st && ['running', 'paused', 'evaluating', 'needs_review', 'queued', 'pending'].includes(st));
    }

    isAgentOnField(agent) {
      if (!agent || agent.is_attack_fixture || agent.activity === 'blocked') return false;
      // Paused / suspended / revoked agents always rest hidden inside the Agent Lobby
      if (agent.status !== 'active') return false;
      if (agent.ui_status === 'busy') return true;
      if (this.pinnedIds.has(agent.id)) return true;
      if (this._isMissionActive() && this._currentMissionTeamIds().has(agent.id)) return true;
      if (this.discoveryAnim?.selectedIds?.has(agent.id)) return true;
      if (this.replaying && this.replayTeamIds.has(agent.id)) return true;
      return false;
    }

    getRestingCount() {
      let n = 0;
      for (const a of this.actors.values()) {
        if (!a.data.is_attack_fixture && a.data.activity !== 'blocked' && !this.isAgentOnField(a.data)) {
          n += 1;
        }
      }
      return n;
    }

    setPinnedIds(ids) {
      const next = new Set();
      for (const id of (ids || [])) {
        const actor = this.actors.get(id);
        if (!actor || actor.data.status === 'active') next.add(id);
      }
      const door = this._lobbyDoor();
      for (const a of this.actors.values()) {
        if (a.data.is_attack_fixture || a.data.activity === 'blocked') continue;
        const wasOnField = this.isAgentOnField(a.data);
        const nowPinned = next.has(a.id) && a.data.status === 'active';
        if (!wasOnField && nowPinned) {
          // Spawn at the Agent Lobby door so it visibly walks out onto the plaza
          a.x = door.x;
          a.y = door.y;
          a.leavingLobby = false;
          this.setBubble(a.id, 'Reporting in!', 1.8);
          this.burst(door.x, door.y - 10, '#5eead4', 10);
        } else if (wasOnField && !nowPinned && this.pinnedIds.has(a.id)) {
          const stillActiveTeam = a.data.status === 'active' && (a.data.ui_status === 'busy' || (this._isMissionActive() && this._currentMissionTeamIds().has(a.id)));
          if (!stillActiveTeam) {
            a.leavingLobby = true;
            a.tx = door.x;
            a.ty = door.y;
            this.setBubble(a.id, 'Heading to lobby', 1.5);
          }
        }
      }
      this.pinnedIds = next;
      this._retargetActorsSmooth();
    }

    _edgeKey(a, b) {
      return a < b ? `${a}::${b}` : `${b}::${a}`;
    }

    _graphNodePositions() {
      const real = Array.from(this.actors.values())
        .filter((a) => !a.data.is_attack_fixture)
        .sort((a, b) => a.data.display_name.localeCompare(b.data.display_name));
      const pos = new Map();
      const n = real.length;
      if (n === 1) {
        pos.set(real[0].id, { x: WORLD_W / 2, y: WORLD_H / 2, actor: real[0] });
      } else {
        real.forEach((a, i) => {
          const ang = -Math.PI / 2 + (i / n) * Math.PI * 2 + (n === 3 ? 0.52 : 0);
          pos.set(a.id, {
            x: WORLD_W / 2 + Math.cos(ang) * 320,
            y: WORLD_H / 2 + 24 + Math.sin(ang) * 195,
            actor: a,
          });
        });
      }
      return pos;
    }

    _distToSeg(px, py, x1, y1, x2, y2) {
      const dx = x2 - x1; const dy = y2 - y1;
      const lenSq = dx * dx + dy * dy;
      if (lenSq === 0) return Math.hypot(px - x1, py - y1);
      const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / lenSq));
      return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
    }

    setRealm(nextRealm) {
      if (nextRealm !== 'overworld' && nextRealm !== 'underworld') return;
      this._cancelReplay();
      this.realm = nextRealm;
      if (nextRealm === 'underworld') this.viewMode = 'village';
      this.hover = null;
      this.packets = [];
      this.particles = [];
      this.popups = [];
      this.attackAnim = null;
      this.discoveryAnim = null;
      this.activePathKey = null;
      this._retargetActors();
      this.burst(WORLD_W / 2, WORLD_H / 2, nextRealm === 'underworld' ? '#a855f7' : '#6ce5b9', 22);
    }

    _activeStations() {
      return this.realm === 'underworld' ? UNDERWORLD_STATIONS : OVERWORLD_STATIONS;
    }

    actorVisibleInRealm(agent) {
      const isUnderworldActor = Boolean(agent.is_attack_fixture) || agent.activity === 'blocked';
      if (this.realm === 'underworld') return isUnderworldActor;
      if (isUnderworldActor) return false;
      const actor = this.actors.get(agent.id);
      if (actor?.leavingLobby) return true;
      return this.isAgentOnField(agent);
    }

    _bind() {
      window.addEventListener('resize', () => this._resize());
      this.canvas.addEventListener('pointermove', (e) => this._updateHover(e.clientX, e.clientY));
      this.canvas.addEventListener('pointerleave', () => {
        this.hover = null;
        this.canvas.classList.remove('is-pointer');
        this.cb.onHover?.(null, 0, 0);
      });
      this.canvas.addEventListener('click', (e) => {
        const hit = this._pickAt(e.clientX, e.clientY);
        if (hit?.kind === 'actor') this.cb.onSelectAgent?.(hit.id);
        else if (hit?.kind === 'edge') this.cb.onSelectRelationship?.(hit.edge);
        else if (hit?.kind === 'station' && hit.action) this.cb.onSelectStation?.(hit.action);
      });
    }

    setRightInset(px) {
      const next = Math.max(0, Number(px) || 0);
      if (this.rightInset !== next) {
        this.rightInset = next;
        this._resize();
      }
    }

    _resize() {
      const rect = this.canvas.parentElement.getBoundingClientRect();
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.w = rect.width || window.innerWidth;
      this.h = rect.height || window.innerHeight;
      this.canvas.width = Math.round(this.w * this.dpr);
      this.canvas.height = Math.round(this.h * this.dpr);
      const availW = Math.max(420, this.w - this.rightInset);
      const availH = Math.max(320, this.h - 108);
      this.cam.x = WORLD_W / 2;
      this.cam.y = WORLD_H / 2;
      this.cam.zoom = Math.min(availW / (WORLD_W * 1.0), availH / (WORLD_H * 1.0));
    }

    screenToWorld(sx, sy) {
      const rect = this.canvas.getBoundingClientRect();
      const centerX = (this.w - this.rightInset) / 2;
      const centerY = this.h / 2 + 8;
      return {
        x: (sx - rect.left - centerX) / this.cam.zoom + this.cam.x,
        y: (sy - rect.top - centerY) / this.cam.zoom + this.cam.y,
      };
    }

    _pickAt(sx, sy) {
      const pt = this.screenToWorld(sx, sy);

      // Social graph mode picking (nodes + clickable collaboration edges)
      if (this.realm === 'overworld' && this.viewMode === 'graph') {
        const pos = this._graphNodePositions();
        for (const [aid, p] of pos.entries()) {
          if (Math.hypot(pt.x - p.x, pt.y - (p.y - 16)) < 48) {
            return { kind: 'actor', id: aid, label: p.actor.data.display_name };
          }
        }
        for (const edge of this.relationships) {
          const p1 = pos.get(edge.source);
          const p2 = pos.get(edge.target);
          if (p1 && p2 && this._distToSeg(pt.x, pt.y, p1.x, p1.y, p2.x, p2.y) < 16) {
            const n1 = p1.actor.data.display_name;
            const n2 = p2.actor.data.display_name;
            return { kind: 'edge', edge, label: `${n1} ↔ ${n2} · ${edge.weight} shared mission${edge.weight === 1 ? '' : 's'}` };
          }
        }
        return null;
      }

      const visibleActors = Array.from(this.actors.values())
        .filter((a) => this.actorVisibleInRealm(a.data))
        .sort((a, b) => b.y - a.y);
      for (const a of visibleActors) {
        if (Math.hypot(pt.x - a.x, pt.y - (a.y - 16)) < 32) {
          return { kind: 'actor', id: a.id, label: `${a.data.display_name}` };
        }
      }

      // Clickable collaboration lines in Village mode too
      if (this.realm === 'overworld') {
        for (const edge of this.relationships) {
          const a1 = this.actors.get(edge.source);
          const a2 = this.actors.get(edge.target);
          if (a1 && a2 && this.actorVisibleInRealm(a1.data) && this.actorVisibleInRealm(a2.data)) {
            if (this._distToSeg(pt.x, pt.y, a1.x, a1.y - 8, a2.x, a2.y - 8) < 12) {
              return { kind: 'edge', edge, label: `${a1.data.display_name} ↔ ${a2.data.display_name} · ${edge.weight} mission${edge.weight === 1 ? '' : 's'}` };
            }
          }
        }
      }

      for (const st of Object.values(this._activeStations())) {
        if (st.action && Math.hypot(pt.x - st.x, pt.y - st.y) < st.r) {
          return { kind: 'station', id: st.id, action: st.action, label: st.label };
        }
      }
      return null;
    }

    _updateHover(sx, sy) {
      const hit = this._pickAt(sx, sy);
      this.hover = hit;
      this.canvas.classList.toggle('is-pointer', Boolean(hit));
      this.cb.onHover?.(hit, sx, sy);
    }

    syncState(worldData) {
      this.ledgerValid = worldData.ledger?.valid !== false;
      this.attackLatest = worldData.attacks?.latest || {};
      this.relationships = worldData.relationships || [];
      this.currentMission = worldData.current_mission || null;
      const incoming = new Set();
      const agents = worldData.agents || [];
      const door = this._lobbyDoor();

      if (!this.replaying) {
        this.activeStations.clear();
        this.activePathKey = null;
        for (const a of agents) {
          if (a.station && ['archive', 'audit', 'studio'].includes(a.station)) {
            this.activeStations.add(a.station);
            this.activePathKey = a.station;
          }
        }
      }

      // First update actor data & ensure new actors exist (resting ones start at lobby door)
      const prevOnField = new Map();
      for (const a of this.actors.values()) prevOnField.set(a.id, this.isAgentOnField(a.data));
      const hadMissionActive = this._isMissionActive();

      agents.forEach((agent, idx) => {
        incoming.add(agent.id);
        if (!this.actors.has(agent.id)) {
          this.actors.set(agent.id, {
            id: agent.id, x: door.x, y: door.y, tx: door.x, ty: door.y,
            facing: 1, phase: idx * 1.4, bubble: null, bubbleTimer: 0, moving: false,
            leavingLobby: false, firstPlaced: false, data: agent,
          });
        } else {
          const actor = this.actors.get(agent.id);
          actor.data = agent;
        }
      });

      for (const id of Array.from(this.actors.keys())) {
        if (!incoming.has(id)) this.actors.delete(id);
      }

      // Now compute balanced targets strictly over on-field agents
      const currentActors = Array.from(this.actors.values());
      const nowMissionActive = this._isMissionActive();
      agents.forEach((agent, idx) => {
        const actor = this.actors.get(agent.id);
        if (!actor) return;
        const onField = this.isAgentOnField(agent);
        const wasOnField = prevOnField.get(agent.id);
        const target = this._targetForAgent(agent, idx, agents.length, currentActors);

        if (!actor.firstPlaced) {
          actor.x = target.x; actor.y = target.y;
          actor.tx = target.x; actor.ty = target.y;
          actor.leavingLobby = false;
          actor.firstPlaced = true;
          return;
        }

        if (!this.replaying) {
          if (onField && wasOnField === false && !agent.is_attack_fixture) {
            // Walk freshly out of the Agent Lobby door onto the plaza!
            actor.x = door.x;
            actor.y = door.y;
            actor.leavingLobby = false;
            this.burst(door.x, door.y - 10, '#5eead4', 9);
          } else if (!onField && wasOnField === true && !agent.is_attack_fixture) {
            actor.leavingLobby = true;
            this.setBubble(agent.id, agent.status !== 'active' ? 'Paused · Lobby' : (hadMissionActive && !nowMissionActive ? 'Quest done!' : 'Back to lobby'), 1.8);
          }
          if (onField) actor.leavingLobby = false;
          actor.tx = target.x;
          actor.ty = target.y;
        }
      });

      const events = worldData.events || [];
      if (!this.initializedEvents) {
        // Skip replaying old history on initial page load so idle village stays serene
        for (const ev of events) this.seenEventIds.add(ev.event_id);
        this.initializedEvents = true;
        return;
      }
      for (const ev of events) {
        if (this.seenEventIds.has(ev.event_id)) continue;
        this.seenEventIds.add(ev.event_id);
        this._reactToEvent(ev);
      }
    }

    playDiscoverySequence(discovery, taskTitle, onStep) {
      if (!discovery) return;
      if (this.realm !== 'overworld') this.setRealm('overworld');
      if (this.viewMode !== 'village') this.setViewMode('village');
      this._cancelReplay();
      this.replaying = true;

      const selectedIds = new Set(Object.values(discovery.selected_team || {}));
      const eligibleIds = new Set((discovery.candidates || []).filter((c) => c.eligible).map((c) => c.agent_id));
      const door = this._lobbyDoor();
      // Pull selected team members out of the Agent Lobby door if they were resting
      for (const sid of selectedIds) {
        const actor = this.actors.get(sid);
        if (actor && !this.isAgentOnField(actor.data)) {
          actor.x = door.x;
          actor.y = door.y;
          actor.leavingLobby = false;
        }
      }
      this.discoveryAnim = { t: 0, phase: 'search', selectedIds, eligibleIds, taskTitle };

      onStep?.({ step: 0, label: `Mission arrived: ${taskTitle}` });
      this.burst(OVERWORLD_STATIONS.quest.x, OVERWORLD_STATIONS.quest.y, '#fbbf24', 20);
      this.cb.onSound?.('handoff');

      this.replayTimers.push(setTimeout(() => {
        if (this.discoveryAnim) this.discoveryAnim.phase = 'scan';
        onStep?.({ step: 1, label: 'Skills needed: Gather evidence · Check claims · Write answer' });
      }, 950));

      this.replayTimers.push(setTimeout(() => {
        if (this.discoveryAnim) this.discoveryAnim.phase = 'candidates';
        onStep?.({ step: 2, label: `${eligibleIds.size} eligible agent${eligibleIds.size === 1 ? '' : 's'} highlighted` });
        const slotPhrase = {
          researcher: 'Can gather evidence',
          analyst: 'Can check claims',
          editor: 'Can write answer',
        };
        for (const c of (discovery.candidates || [])) {
          const a = this.actors.get(c.agent_id);
          if (!a || !this.actorVisibleInRealm(a.data)) continue;
          if (c.selected) this.setBubble(c.agent_id, slotPhrase[c.slot] || 'Selected', 2.4);
          else if (!c.eligible && !a.bubble) {
            const msg = (c.exclusion_reasons || []).join(' ').includes('status') ? 'Unavailable' : 'Missing skill';
            this.setBubble(c.agent_id, msg, 2.0);
          }
        }
      }, 1900));

      this.replayTimers.push(setTimeout(() => {
        if (this.discoveryAnim) this.discoveryAnim.phase = 'team';
        onStep?.({ step: 3, label: discovery.team_complete ? 'Team selected — moving to meeting ring' : 'No complete team — check missing skills' });
        if (discovery.team_complete) {
          this.cb.onSound?.('success');
          // Move actual selected agents to a tight visible plaza meeting ring
          const teamList = Object.entries(discovery.selected_team || {});
          teamList.forEach(([, aid], idx) => {
            const actor = this.actors.get(aid);
            if (!actor) return;
            const ang = -Math.PI / 2 + (idx / Math.max(1, teamList.length)) * Math.PI * 2 + 0.5;
            actor.tx = OVERWORLD_STATIONS.commons.x + Math.cos(ang) * 102;
            actor.ty = OVERWORLD_STATIONS.commons.y + Math.sin(ang) * 72;
          });
        }
      }, 3300));

      this.replayTimers.push(setTimeout(() => {
        const prevIds = Array.from(this.discoveryAnim?.selectedIds || []);
        this.discoveryAnim = null;
        this.replaying = false;
        const doorPos = this._lobbyDoor();
        for (const sid of prevIds) {
          const a = this.actors.get(sid);
          if (a && !this.isAgentOnField(a.data)) {
            a.leavingLobby = true;
            a.tx = doorPos.x;
            a.ty = doorPos.y;
          }
        }
        onStep?.(discovery.team_complete ? { step: 4, label: 'Ready to launch collaboration!' } : { step: 3, label: 'Mission paused — missing skills' });
      }, 5400));

      this.replayTimers.push(setTimeout(() => {
        onStep?.(null);
      }, 8200));
    }

    _cancelReplay() {
      const wasOut = new Set([
        ...Array.from(this.replayTeamIds || []),
        ...Array.from(this.discoveryAnim?.selectedIds || []),
      ]);
      for (const tid of this.replayTimers) clearTimeout(tid);
      this.replayTimers = [];
      this.replaying = false;
      this.discoveryAnim = null;
      this.replayTeamIds = new Set();
      this.activeStations.clear();
      this.activePathKey = null;
      this.cb.onReplayStep?.(null);
      const door = this._lobbyDoor();
      for (const id of wasOut) {
        const a = this.actors.get(id);
        if (a && !a.data.is_attack_fixture && !this.isAgentOnField(a.data)) {
          a.leavingLobby = true;
          a.tx = door.x;
          a.ty = door.y;
          this.setBubble(id, 'Back to lobby', 1.4);
        }
      }
      this._retargetActorsSmooth();
    }

    skipReplay() {
      this._cancelReplay();
    }

    spawnPopup(x, y, text, color = '#10b981') {
      this.popups.push({ x, y, text, color, life: 1.9, maxLife: 1.9 });
    }

    _stationSpot(stKey, idx = 0) {
      const base = OVERWORLD_STATIONS[stKey] || OVERWORLD_STATIONS.commons;
      if (stKey === 'archive') return { x: base.x + 116, y: base.y + 38 };
      if (stKey === 'audit') return { x: base.x + 114, y: base.y + 24 };
      if (stKey === 'studio') return { x: base.x - 120, y: base.y + 38 };
      if (stKey === 'vault') return { x: base.x - 76, y: base.y + 22 };
      if (stKey === 'bench') return this._lobbyDoor();
      return { x: base.x, y: base.y + 108 };
    }

    replayRun(runDetail) {
      if (!runDetail || !runDetail.selected_team) return;
      if (this.realm !== 'overworld') this.setRealm('overworld');
      this._cancelReplay();

      const team = runDetail.selected_team;
      const allStages = [
        { slot: 'researcher', st: 'archive', title: 'Research', word: 'Researching…', color: '#248f68' },
        { slot: 'analyst', st: 'audit', title: 'Review', word: 'Reviewing…', color: '#2d63c8' },
        { slot: 'editor', st: 'studio', title: 'Write', word: 'Writing…', color: '#d47422' },
      ];
      const stages = allStages.filter((sg) => Boolean(team[sg.slot]));
      if (!stages.length) return;

      this.replaying = true;
      const door = this._lobbyDoor();
      this.replayTeamIds = new Set(stages.map((sg) => team[sg.slot]));
      for (const aid of this.replayTeamIds) {
        const actor = this.actors.get(aid);
        if (actor && !this.isAgentOnField({ ...actor.data, ui_status: 'available' })) {
          actor.x = door.x;
          actor.y = door.y;
          actor.leavingLobby = false;
        } else if (actor && Math.hypot(actor.x - door.x, actor.y - door.y) < 12) {
          actor.leavingLobby = false;
        }
      }
      const repByAgent = {};
      for (const rc of (runDetail.reputation_changes || [])) {
        if (rc.dimension === 'quality') repByAgent[rc.agent_id] = (repByAgent[rc.agent_id] || 0) + Number(rc.delta || 0);
      }

      const nameFor = (id) => this.actors.get(id)?.data?.display_name || id || 'Agent';
      const stepMs = 2350;
      let prevPos = OVERWORLD_STATIONS.quest;

      stages.forEach((sg, i) => {
        const aid = team[sg.slot];
        const dest = OVERWORLD_STATIONS[sg.st];
        const spot = this._stationSpot(sg.st, i);
        const startDelay = 120 + i * stepMs;

        this.replayTimers.push(setTimeout(() => {
          this.activeStations.clear();
          this.activeStations.add(sg.st);
          this.activePathKey = sg.st;
          this.cb.onReplayStep?.(`${i + 1}/${stages.length} ${sg.title} · ${nameFor(aid)}`);
          this.cb.onSound?.('handoff');
          this.spawnPacket(prevPos.x, prevPos.y - 12, dest.x, dest.y - 12, sg.color);
          const actor = this.actors.get(aid);
          if (actor) {
            actor.tx = spot.x;
            actor.ty = spot.y;
            this.setBubble(aid, sg.word, 2.0);
          }
          prevPos = dest;
        }, startDelay));

        this.replayTimers.push(setTimeout(() => {
          const actor = this.actors.get(aid);
          if (actor) {
            this.setBubble(aid, 'Done ✓', 1.2);
            const d = repByAgent[aid];
            if (typeof d === 'number' && d !== 0) {
              this.spawnPopup(actor.x, actor.y - 96, `${d > 0 ? '+' : ''}${d.toFixed(2)} Trust`, d > 0 ? '#10b981' : '#ef4444');
            }
          }
        }, startDelay + 1750));
      });

      const lastStage = stages[stages.length - 1];
      const finalDelay = 120 + stages.length * stepMs;
      this.replayTimers.push(setTimeout(() => {
        const ok = runDetail.state === 'succeeded';
        this.activeStations.clear();
        this.activeStations.add('vault');
        this.activePathKey = 'vault';
        this.cb.onReplayStep?.(ok ? 'Verified ✓ · Checks Passed' : 'Flagged ✕ · Needs Review');
        this.cb.onSound?.(ok ? 'success' : 'block');
        const from = OVERWORLD_STATIONS[lastStage.st];
        this.spawnPacket(from.x, from.y, OVERWORLD_STATIONS.vault.x, OVERWORLD_STATIONS.vault.y, ok ? '#10b981' : '#ef4444');
        this.burst(OVERWORLD_STATIONS.vault.x, OVERWORLD_STATIONS.vault.y - 16, ok ? '#34d399' : '#f87171', 28);
        this.spawnPopup(OVERWORLD_STATIONS.vault.x, OVERWORLD_STATIONS.vault.y - 68, ok ? 'Verified ✓' : 'Caught ✕', ok ? '#059669' : '#dc2626');
        this.cb.onReplayDone?.(runDetail);
      }, finalDelay));

      this.replayTimers.push(setTimeout(() => {
        this._cancelReplay();
      }, finalDelay + 1700));
    }

    playAttackAnimation(type, report = null) {
      if (this.realm !== 'underworld') this.setRealm('underworld');
      this._cancelReplay();
      const mapLabel = {
        impersonation: 'Fake ID Attack · Verifying signature…',
        fake_reviews: 'Fake Reviews Attack · Scanning owners & duplicates…',
        bad_work: 'Bad Work Attack · Running rubric checks…',
      };
      this.cb.onReplayStep?.(mapLabel[type] || 'Running safety check…');
      this.attackAnim = { type, t: 0, dur: 2.3, report };

      this.replayTimers.push(setTimeout(() => {
        const st = type === 'impersonation' ? UNDERWORLD_STATIONS.imp
          : (type === 'fake_reviews' ? UNDERWORLD_STATIONS.sybil : UNDERWORLD_STATIONS.badwork);
        if (type === 'impersonation') {
          this.burst(st.x - 42, st.y, '#34d399', 24);
          this.spawnPopup(st.x, st.y - 66, 'BLOCKED · -0.10 Attacker', '#10b981');
          this.cb.onReplayStep?.('Fake ID Blocked ✓ · Victim safe (0.00)');
        } else if (type === 'fake_reviews') {
          this.burst(st.x, st.y, '#fbbf24', 22);
          this.spawnPopup(st.x, st.y - 72, '5/5 EXCLUDED · +0.00 Gain', '#f59e0b');
          this.cb.onReplayStep?.('Fake Reviews Excluded ✓ · Zero trust gain');
        } else {
          this.burst(st.x, st.y, '#f43f5e', 26);
          this.spawnPopup(st.x, st.y - 74, 'CAUGHT · -0.12 Quality', '#fb7185');
          this.cb.onReplayStep?.('Bad Work Caught ✓ · Run marked failed');
        }
        this.cb.onSound?.('block');
      }, 950));

      this.replayTimers.push(setTimeout(() => {
        this.attackAnim = null;
        this.cb.onReplayStep?.(null);
      }, 2400));
    }

    _retargetActorsSmooth() {
      const arr = Array.from(this.actors.values());
      arr.forEach((a, idx) => {
        const t = this._targetForAgent(a.data, idx, arr.length, arr);
        a.tx = t.x;
        a.ty = t.y;
      });
    }

    _retargetActors() {
      const arr = Array.from(this.actors.values());
      arr.forEach((a, idx) => {
        const t = this._targetForAgent(a.data, idx, arr.length, arr);
        a.tx = t.x; a.ty = t.y; a.x = t.x; a.y = t.y;
      });
    }

    _targetForAgent(agent, idx, total, allActors = null) {
      if (this.realm === 'underworld' || agent.is_attack_fixture || agent.activity === 'blocked') {
        if (agent.id.includes('impostor')) return { x: 188, y: 520 };
        if (agent.id.includes('sock') || agent.id.includes('recip')) {
          const list = (allActors || Array.from(this.actors.values()))
            .map((x) => (x.data ? x.data : x))
            .filter((d) => d.id.includes('sock') || d.id.includes('recip'))
            .sort((a, b) => a.id.localeCompare(b.id));
          let slot = list.findIndex((d) => d.id === agent.id);
          if (slot < 0) slot = idx % 3;
          const xs = [510, 700, 890];
          const row = Math.floor(slot / 3);
          return { x: xs[slot % 3] + (row > 0 ? 45 : 0), y: 786 - row * 20 };
        }
        if (agent.activity === 'blocked') return { x: 1090, y: 520 };
        return { x: 560 + (idx % 3) * 140, y: 560 };
      }

      const st = agent.station || 'commons';
      const base = OVERWORLD_STATIONS[st] || OVERWORLD_STATIONS.commons;
      if (!this.isAgentOnField(agent)) {
        return this._lobbyDoor();
      }
      if (st === 'commons') {
        // Balance strictly across on-field Overworld commons actors (never resting or Underworld probes)
        const list = (allActors || Array.from(this.actors.values()))
          .map((x) => (x.data ? x.data : x))
          .filter((d) => !d.is_attack_fixture && d.activity !== 'blocked' && this.isAgentOnField(d) && (d.station || 'commons') === 'commons');
        const n = Math.max(1, list.length);
        let k = list.findIndex((d) => d.id === agent.id);
        if (k < 0) k = 0;
        const radX = n <= 4 ? 124 : Math.min(168, 118 + n * 5);
        const radY = n <= 4 ? 86 : Math.min(114, 82 + n * 3);
        const angle = -Math.PI / 2 + (k / n) * Math.PI * 2 + (n === 3 ? 0.55 : 0);
        return { x: base.x + Math.cos(angle) * radX, y: base.y + Math.sin(angle) * radY };
      }
      return this._stationSpot(st, idx);
    }

    _reactToEvent(ev) {
      const t = ev.event_type || '';
      const actor = this.actors.get(ev.actor_id);
      if (this.realm === 'overworld') {
        if (t === 'agent.registered') {
          const a = this.actors.get(ev.payload?.agent_id);
          if (a && this.actorVisibleInRealm(a.data)) {
            this.burst(a.x, a.y - 20, '#6ce5b9', 16);
            this.setBubble(a.id, 'Joined!');
          }
        } else if (t === 'lease.dispatched') {
          const target = this.actors.get(ev.payload?.agent_id);
          const stageWord = ev.payload?.stage === 'research' ? 'Collecting evidence' : (ev.payload?.stage === 'audit' ? 'Checking evidence' : 'Preparing answer');
          const stKey = ev.payload?.stage === 'research' ? 'archive' : (ev.payload?.stage === 'audit' ? 'audit' : 'studio');
          this.spawnPacket(OVERWORLD_STATIONS.quest.x, OVERWORLD_STATIONS.quest.y, OVERWORLD_STATIONS[stKey].x, OVERWORLD_STATIONS[stKey].y, '#4da3ff');
          if (target) this.setBubble(target.id, stageWord);
        } else if (t.startsWith('stage.') && t.endsWith('.submitted')) {
          const from = actor ? { x: actor.x, y: actor.y - 18 } : OVERWORLD_STATIONS.archive;
          this.spawnPacket(from.x, from.y, OVERWORLD_STATIONS.vault.x, OVERWORLD_STATIONS.vault.y, '#34d399');
          if (actor) this.setBubble(actor.id, 'Done ✓');
        } else if (t === 'evaluation.completed') {
          this.burst(OVERWORLD_STATIONS.vault.x, OVERWORLD_STATIONS.vault.y - 12, ev.policy_decision === 'allow' ? '#34d399' : '#f87171', 20);
        }
      } else {
        if (t === 'security.impersonation_rejected') {
          this.spawnPacket(175, 390, 310, 390, '#f87171', true);
          this.burst(310, 385, '#f87171', 22);
        } else if (t === 'review.excluded') {
          this.burst(700, 680, '#fbbf24', 14);
        } else if (t === 'evaluation.completed' && ev.policy_decision === 'deny') {
          this.burst(1090, 385, '#f87171', 22);
        }
      }
    }

    setBubble(agentId, text, seconds = 2.6) {
      const a = this.actors.get(agentId);
      if (a) { a.bubble = text; a.bubbleTimer = seconds; }
    }

    spawnPacket(x1, y1, x2, y2, color = '#4da3ff', bounce = false) {
      this.packets.push({ x1, y1, x2, y2, color, bounce, t: 0, dur: bounce ? 0.75 : 1.05 });
    }

    burst(x, y, color, count = 12) {
      for (let i = 0; i < count; i += 1) {
        const ang = (Math.PI * 2 * i) / count + Math.random() * 0.4;
        const spd = 45 + Math.random() * 90;
        this.particles.push({
          x, y, vx: Math.cos(ang) * spd, vy: Math.sin(ang) * spd - 20,
          life: 0.75 + Math.random() * 0.35, maxLife: 1.0, color, r: 2.5 + Math.random() * 3.5,
        });
      }
    }

    _loop(now) {
      const dt = Math.min(0.05, (now - (this.lastFrame || now)) / 1000);
      this.lastFrame = now;
      this.time += this.reducedMotion ? 0 : dt;
      this._update(dt);
      this._render();
      requestAnimationFrame((t) => this._loop(t));
    }

    _update(dt) {
      const moveSpeed = this.replaying ? 295 : 190;
      const fx = OVERWORLD_STATIONS.commons.x;
      const fy = OVERWORLD_STATIONS.commons.y;
      const frx = 86;
      const fry = 60;

      for (const a of this.actors.values()) {
        const dx = a.tx - a.x;
        const dy = a.ty - a.y;
        const dist = Math.hypot(dx, dy);
        if (dist > 2.5) {
          const step = Math.min(dist, moveSpeed * dt);
          let nx = a.x + (dx / dist) * step;
          let ny = a.y + (dy / dist) * step;

          // Keep Overworld characters smoothly steering around the central Town Fountain
          if (this.realm === 'overworld') {
            const ex = (nx - fx) / frx;
            const ey = (ny - fy) / fry;
            const em = Math.hypot(ex, ey);
            if (em < 1.0 && em > 0.001) {
              const rx = ex / em;
              const ry = ey / em;
              // Pick tangent around the rim that moves closer to target
              const t1x = -ry; const t1y = rx;
              const dot = t1x * dx + t1y * dy;
              const dir = dot >= 0 ? 1 : -1;
              nx = fx + rx * frx * 1.03 + t1x * dir * step * 0.65;
              ny = fy + ry * fry * 1.03 + t1y * dir * step * 0.65;
            }
          }

          if (Math.abs(nx - a.x) > 0.35) a.facing = nx >= a.x ? 1 : -1;
          a.x = nx;
          a.y = ny;
          a.moving = true;
          a.phase += dt * (this.replaying ? 12 : 10);
        } else {
          a.x = a.tx;
          a.y = a.ty;
          a.moving = false;
          a.phase += dt * 2.2;
          if (a.leavingLobby) a.leavingLobby = false;
        }
        if (a.bubbleTimer > 0) {
          a.bubbleTimer -= dt;
          if (a.bubbleTimer <= 0) a.bubble = null;
        }
      }

      // Gentle chimney smoke puffs on Overworld buildings
      if (this.realm === 'overworld' && !this.reducedMotion && Math.random() < dt * 2.8) {
        const active = this.activeStations.has('studio') ? OVERWORLD_STATIONS.studio
          : (this.activeStations.has('archive') ? OVERWORLD_STATIONS.archive
            : (Math.random() < 0.5 ? OVERWORLD_STATIONS.archive : OVERWORLD_STATIONS.studio));
        this.smoke.push({ x: active.x + 36, y: active.y - 66, r: 6, life: 2.3, maxLife: 2.3 });
      }
      this.smoke = this.smoke.filter((s) => {
        s.life -= dt;
        s.y -= 20 * dt;
        s.x += Math.sin(this.time * 2 + s.y * 0.05) * 6 * dt;
        s.r += 4.2 * dt;
        return s.life > 0;
      });

      this.packets = this.packets.filter((p) => {
        p.t += dt / p.dur;
        if (p.t >= 1) {
          if (p.bounce) this.burst(p.x2, p.y2, '#ef4444', 12);
          return false;
        }
        return true;
      });

      this.particles = this.particles.filter((pt) => {
        pt.life -= dt; pt.x += pt.vx * dt; pt.y += pt.vy * dt; pt.vy += 80 * dt;
        return pt.life > 0;
      });

      this.popups = this.popups.filter((pp) => {
        pp.life -= dt;
        pp.y -= 28 * dt;
        return pp.life > 0;
      });

      if (this.attackAnim) {
        this.attackAnim.t += dt;
      }
      if (this.discoveryAnim) {
        this.discoveryAnim.t += dt;
      }
    }

    _render() {
      const ctx = this.ctx;
      ctx.save();
      ctx.scale(this.dpr, this.dpr);

      ctx.fillStyle = this.realm === 'underworld' ? '#120d1f' : (this.viewMode === 'graph' ? '#102422' : '#4f824e');
      ctx.fillRect(0, 0, this.w, this.h);

      ctx.save();
      ctx.translate((this.w - this.rightInset) / 2, this.h / 2 + 8);
      ctx.scale(this.cam.zoom, this.cam.zoom);
      ctx.translate(-this.cam.x, -this.cam.y);

      if (this.realm === 'overworld' && this.viewMode === 'graph') {
        this._renderSocialGraph(ctx);
      } else {
        if (this.realm === 'overworld') this._renderOverworld(ctx);
        else this._renderUnderworld(ctx);

        if (this.realm === 'overworld') {
          this._drawVillageRelationships(ctx);
          this._drawDiscoveryRadar(ctx);
        }

        this._drawActors(ctx);
        this._drawPackets(ctx);
        this._drawParticles(ctx);
        this._drawAttackAnim(ctx);
        this._drawPopups(ctx);

        if (this.realm === 'overworld') {
          this._drawTrees(ctx, 'front');
          this._drawClouds(ctx);
        }
      }
      ctx.restore();

      // Subtle ambient vignette for diorama depth
      const vig = ctx.createRadialGradient(this.w / 2, this.h / 2, this.h * 0.36, this.w / 2, this.h / 2, Math.max(this.w, this.h) * 0.72);
      vig.addColorStop(0, 'rgba(0,0,0,0)');
      vig.addColorStop(1, this.realm === 'underworld' ? 'rgba(6,3,14,0.48)' : 'rgba(18,38,18,0.22)');
      ctx.fillStyle = vig;
      ctx.fillRect(0, 0, this.w, this.h);

      ctx.restore();
    }

    // ---------------- OVERWORLD ----------------

    _renderOverworld(ctx) {
      // Diorama cliff/soil bevel beneath floating island
      this._roundRect(ctx, 24, 42, WORLD_W - 48, WORLD_H - 48, 44);
      ctx.fillStyle = '#3b5b36';
      ctx.fill();
      this._roundRect(ctx, 24, 34, WORLD_W - 48, WORLD_H - 48, 44);
      ctx.fillStyle = '#6c4d35';
      ctx.fill();

      // Sunlit meadow surface
      this._roundRect(ctx, 24, 24, WORLD_W - 48, WORLD_H - 48, 44);
      ctx.fillStyle = '#7bb971';
      ctx.fill();
      ctx.lineWidth = 8;
      ctx.strokeStyle = '#5a9053';
      ctx.stroke();

      // Soft grass mounds
      ctx.fillStyle = '#87c57c';
      for (const [gx, gy, rx, ry] of [[320, 260, 170, 90], [1080, 300, 160, 100], [680, 620, 220, 90], [260, 640, 150, 80]]) {
        ctx.beginPath(); ctx.ellipse(gx, gy, rx, ry, 0, 0, Math.PI * 2); ctx.fill();
      }

      // Cozy lily-pad pond (fills top-right meadow nicely)
      this._drawPond(ctx, 1175, 165);

      // Decorative split-rail fence segments along bottom edges
      this._drawFence(ctx, 175, 812, 130);
      this._drawFence(ctx, 975, 812, 150);

      // Footpaths underneath plaza
      const c = OVERWORLD_STATIONS.commons;
      const links = [
        ['quest', OVERWORLD_STATIONS.quest],
        ['archive', OVERWORLD_STATIONS.archive],
        ['audit', OVERWORLD_STATIONS.audit],
        ['studio', OVERWORLD_STATIONS.studio],
        ['vault', OVERWORLD_STATIONS.vault],
        ['bench', OVERWORLD_STATIONS.bench],
        ['portal', OVERWORLD_STATIONS.portal],
      ];
      ctx.lineCap = 'round';
      for (const [color, lw] of [['#c4b898', 46], ['#e7dec8', 36]]) {
        ctx.strokeStyle = color; ctx.lineWidth = lw;
        for (const [, st] of links) {
          ctx.beginPath(); ctx.moveTo(c.x, c.y); ctx.quadraticCurveTo((c.x + st.x) / 2, st.y, st.x, st.y); ctx.stroke();
        }
      }

      // Active glowing dotted footpath trail
      if (this.activePathKey) {
        const dest = OVERWORLD_STATIONS[this.activePathKey];
        if (dest) {
          ctx.save();
          ctx.strokeStyle = '#fbbf24';
          ctx.lineWidth = 6;
          ctx.setLineDash([12, 12]);
          ctx.lineDashOffset = -this.time * 38;
          ctx.beginPath(); ctx.moveTo(c.x, c.y); ctx.quadraticCurveTo((c.x + dest.x) / 2, dest.y, dest.x, dest.y); ctx.stroke();
          ctx.restore();
        }
      }

      // Plaza with stone pavers
      ctx.fillStyle = '#d3c8ad';
      ctx.beginPath(); ctx.ellipse(c.x, c.y, 185, 130, 0, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#b4a788'; ctx.lineWidth = 5; ctx.stroke();
      ctx.fillStyle = '#eae1cb';
      ctx.beginPath(); ctx.ellipse(c.x, c.y, 176, 121, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#ddd3ba';
      for (const pv of PAVERS) {
        ctx.beginPath(); ctx.ellipse(pv.x, pv.y, pv.rx, pv.ry, 0, 0, Math.PI * 2); ctx.fill();
      }

      for (const f of FLOWERS) {
        const sway = Math.sin(this.time * 1.8 + f.p) * 1.2;
        ctx.fillStyle = f.c; ctx.beginPath(); ctx.arc(f.x + sway, f.y, 3.2, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#eab308'; ctx.beginPath(); ctx.arc(f.x + sway, f.y, 1.3, 0, Math.PI * 2); ctx.fill();
      }

      this._drawTrees(ctx, 'back');
      for (const [lx, ly] of [[530, 390], [870, 390], [545, 535], [855, 535]]) this._drawLantern(ctx, lx, ly);

      // Smoke behind roofs only when using vector fallback (PNG sprites include hand-drawn puffs)
      const hasPng = (k) => {
        const im = this.buildingSprites?.[k];
        return Boolean(im && im.complete && im.naturalWidth > 0);
      };
      if (!hasPng('archive') && !hasPng('studio')) {
        for (const s of this.smoke) {
          ctx.globalAlpha = Math.max(0, (s.life / s.maxLife) * 0.62);
          ctx.fillStyle = '#fffdf8';
          ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2); ctx.fill();
        }
        ctx.globalAlpha = 1;
      }

      this._drawFountain(ctx, c.x, c.y);
      this._drawQuestBoard(ctx, OVERWORLD_STATIONS.quest);
      if (this.currentMission) {
        this._drawMissionMarker(ctx, OVERWORLD_STATIONS.quest, this.currentMission);
      }
      this._drawBuilding(ctx, OVERWORLD_STATIONS.archive, '#f0e5ce', '#1f6f58', '#144c3c', 'archive', 'Research');
      this._drawBuilding(ctx, OVERWORLD_STATIONS.audit, '#e6ecf6', '#2a58ad', '#1c3e7d', 'audit', 'Review');
      this._drawBuilding(ctx, OVERWORLD_STATIONS.studio, '#f6e3ce', '#c05e20', '#873f12', 'studio', 'Write');
      this._drawVault(ctx, OVERWORLD_STATIONS.vault);
      this._drawBench(ctx, OVERWORLD_STATIONS.bench);
      this._drawPortalArch(ctx, OVERWORLD_STATIONS.portal, '#7c3aed', '#c084fc', 'Underworld');
    }

    _drawMissionMarker(ctx, st, mission) {
      const bob = this.reducedMotion ? 0 : Math.sin(this.time * 4) * 5;
      const isActive = ['running', 'paused', 'evaluating'].includes(mission.state);
      const col = isActive ? '#f59e0b' : (mission.state === 'succeeded' ? '#10b981' : '#ef4444');
      ctx.save();
      this._glow(ctx, st.x, st.y - 68 + bob, 40, col);
      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.moveTo(st.x, st.y - 50 + bob);
      ctx.lineTo(st.x - 10, st.y - 68 + bob);
      ctx.lineTo(st.x + 10, st.y - 68 + bob);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = '#fffdf6'; ctx.lineWidth = 2; ctx.stroke();
      const short = (mission.task_title || 'Mission').length > 26 ? `${mission.task_title.slice(0, 24)}…` : (mission.task_title || 'Mission');
      this._bubble(ctx, st.x, st.y - 84 + bob, short, isActive ? '#b45309' : (mission.state === 'succeeded' ? '#047857' : '#b91c1c'));
      ctx.restore();
    }

    _drawVillageRelationships(ctx) {
      const teamIds = this.discoveryAnim?.selectedIds || new Set(Object.values(this.currentMission?.selected_team || {}));
      const drawn = new Set();

      // Highlight real completed collaboration edges softly across plaza
      for (const edge of this.relationships) {
        const a1 = this.actors.get(edge.source);
        const a2 = this.actors.get(edge.target);
        if (!a1 || !a2 || !this.actorVisibleInRealm(a1.data) || !this.actorVisibleInRealm(a2.data)) continue;
        const ek = this._edgeKey(edge.source, edge.target);
        drawn.add(ek);
        const isSel = this.selectedEdgeKey === ek || (this.hover?.kind === 'edge' && this._edgeKey(this.hover.edge.source, this.hover.edge.target) === ek);
        const inTeam = teamIds.has(edge.source) && teamIds.has(edge.target);
        ctx.save();
        ctx.strokeStyle = isSel ? '#fde047' : (inTeam ? 'rgba(251, 191, 36, 0.72)' : 'rgba(29, 107, 88, 0.34)');
        ctx.lineWidth = isSel ? 5 : (inTeam ? 3.5 : 2.2);
        if (!inTeam && !isSel) ctx.setLineDash([6, 6]);
        ctx.beginPath();
        ctx.moveTo(a1.x, a1.y - 8);
        ctx.lineTo(a2.x, a2.y - 8);
        ctx.stroke();
        ctx.restore();
      }

      // Draw active discovery/selected-team golden ring connections even before first completion
      if (this.discoveryAnim?.phase === 'team' && teamIds.size >= 2) {
        const list = Array.from(teamIds).map((id) => this.actors.get(id)).filter(Boolean);
        ctx.save();
        ctx.strokeStyle = '#fbbf24';
        ctx.lineWidth = 4;
        for (let i = 0; i < list.length; i += 1) {
          for (let j = i + 1; j < list.length; j += 1) {
            ctx.beginPath();
            ctx.moveTo(list[i].x, list[i].y - 8);
            ctx.lineTo(list[j].x, list[j].y - 8);
            ctx.stroke();
          }
        }
        ctx.restore();
      }
    }

    _drawDiscoveryRadar(ctx) {
      const anim = this.discoveryAnim;
      if (!anim) return;
      ctx.save();
      const q = OVERWORLD_STATIONS.quest;
      const r = ((anim.t * 240) % 520) + 30;
      const alpha = Math.max(0, 1 - r / 550);
      ctx.strokeStyle = `rgba(251, 191, 36, ${alpha * 0.8})`;
      ctx.lineWidth = 4;
      ctx.beginPath(); ctx.arc(q.x, q.y, r, 0, Math.PI * 2); ctx.stroke();

      if (anim.phase === 'candidates' || anim.phase === 'team') {
        for (const a of this.actors.values()) {
          if (!this.actorVisibleInRealm(a.data)) continue;
          const isSel = anim.selectedIds.has(a.id);
          const isElig = anim.eligibleIds.has(a.id);
          ctx.strokeStyle = isSel ? '#fbbf24' : (isElig ? '#34d399' : 'rgba(148,163,184,0.6)');
          ctx.lineWidth = isSel ? 4.5 : 3;
          ctx.beginPath(); ctx.ellipse(a.x, a.y + 6, isSel ? 34 : 28, isSel ? 15 : 12, 0, 0, Math.PI * 2); ctx.stroke();
        }
      }
      ctx.restore();
    }

    _renderSocialGraph(ctx) {
      // Sleek dark-emerald strategy-network backdrop
      this._roundRect(ctx, 24, 24, WORLD_W - 48, WORLD_H - 48, 36);
      ctx.fillStyle = '#132d2a'; ctx.fill();
      ctx.lineWidth = 4; ctx.strokeStyle = '#2d6a62'; ctx.stroke();

      // Subtle concentric radar grid
      ctx.strokeStyle = 'rgba(110, 231, 183, 0.08)';
      ctx.lineWidth = 1.5;
      for (const r of [140, 260, 380]) {
        ctx.beginPath(); ctx.ellipse(WORLD_W / 2, WORLD_H / 2 + 20, r * 1.15, r * 0.68, 0, 0, Math.PI * 2); ctx.stroke();
      }

      const pos = this._graphNodePositions();

      // Real collaboration relationship lines (click any edge for shared missions)
      for (const edge of this.relationships) {
        const p1 = pos.get(edge.source);
        const p2 = pos.get(edge.target);
        if (!p1 || !p2) continue;
        const ek = this._edgeKey(edge.source, edge.target);
        const hovered = this.hover?.kind === 'edge' && this._edgeKey(this.hover.edge.source, this.hover.edge.target) === ek;
        const selected = this.selectedEdgeKey === ek;
        ctx.save();
        ctx.strokeStyle = (selected || hovered) ? '#fde047' : '#34d399';
        ctx.lineWidth = (selected || hovered) ? 7 : Math.min(6, 2.5 + edge.weight * 1.4);
        ctx.globalAlpha = (selected || hovered) ? 1 : 0.72;
        ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.lineTo(p2.x, p2.y); ctx.stroke();
        ctx.globalAlpha = 1;
        const mx = (p1.x + p2.x) / 2;
        const my = (p1.y + p2.y) / 2;
        this._labelPill(ctx, mx, my, `${edge.weight} mission${edge.weight === 1 ? '' : 's'}`, selected || hovered);
        ctx.restore();
      }

      // Draw each real agent node using the exact matching role sprite
      for (const [aid, p] of pos.entries()) {
        const a = p.actor;
        const d = a.data;
        const hovered = this.hover?.kind === 'actor' && this.hover?.id === aid;
        const selected = this.selectedAgentId === aid;
        const stCol = d.ui_status === 'busy' ? '#fbbf24' : (d.ui_status === 'paused' ? '#94a3b8' : (d.completed_collaborations > 0 ? '#34d399' : '#67e8f9'));

        ctx.save();
        this._glow(ctx, p.x, p.y - 12, selected || hovered ? 86 : 62, selected ? '#fde047' : stCol);
        ctx.fillStyle = '#0f2220';
        ctx.beginPath(); ctx.arc(p.x, p.y - 12, 54, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = selected ? '#fde047' : stCol;
        ctx.lineWidth = selected || hovered ? 5 : 3;
        ctx.stroke();

        // Reuse live character sprite inside node
        const origX = a.x; const origY = a.y;
        a.x = p.x; a.y = p.y + 10;
        this._drawCharacter(ctx, a);
        a.x = origX; a.y = origY;

        // Owner & completed mission count chip cleanly below nameplate
        this._bubble(ctx, p.x, p.y + 52, `${d.owner_id} · ${d.completed_collaborations || 0} done`, '#1e3a38');
        ctx.restore();
      }

      if (pos.size === 0) {
        ctx.fillStyle = '#99f6e4';
        ctx.font = '700 20px "Segoe UI", system-ui, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('Add agents to see the social network graph', WORLD_W / 2, WORLD_H / 2);
      }
    }

    _drawPond(ctx, x, y) {
      ctx.fillStyle = '#99be79';
      ctx.beginPath(); ctx.ellipse(x, y, 92, 52, -0.15, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#4ea8c4';
      ctx.beginPath(); ctx.ellipse(x, y, 80, 42, -0.15, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#73c6de';
      ctx.beginPath(); ctx.ellipse(x - 10, y - 6, 48, 22, -0.15, 0, Math.PI * 2); ctx.fill();
      const rip = (this.time * 0.6) % 1;
      ctx.strokeStyle = `rgba(255,255,255,${(1 - rip) * 0.55})`;
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.ellipse(x + 14, y + 4, 8 + rip * 26, 4 + rip * 14, 0, 0, Math.PI * 2); ctx.stroke();
      // Lily pads
      for (const [lx, ly, r] of [[-32, 6, 11], [28, -10, 9]]) {
        ctx.fillStyle = '#2d8a4e';
        ctx.beginPath(); ctx.arc(x + lx, y + ly, r, 0.25, Math.PI * 2 - 0.25); ctx.lineTo(x + lx, y + ly); ctx.closePath(); ctx.fill();
      }
      ctx.fillStyle = '#fbcfe8';
      ctx.beginPath(); ctx.arc(x - 32, y + 5, 3.5, 0, Math.PI * 2); ctx.fill();
    }

    _drawFence(ctx, x, y, width) {
      ctx.fillStyle = '#7d5533';
      ctx.fillRect(x, y - 10, width, 4);
      ctx.fillRect(x, y - 2, width, 4);
      for (let px = x; px <= x + width; px += 32) {
        ctx.fillStyle = '#5c3c22';
        ctx.fillRect(px - 3, y - 16, 6, 22);
      }
    }

    _drawClouds(ctx) {
      ctx.save();
      ctx.fillStyle = 'rgba(20, 48, 24, 0.08)';
      for (const [spd, cy, rx, ry, off] of [[12, 230, 145, 52, 0], [9, 640, 180, 58, 700]]) {
        const cx = ((this.time * spd + off) % (WORLD_W + 400)) - 200;
        ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();
    }

    // ---------------- UNDERWORLD ----------------

    _renderUnderworld(ctx) {
      // Basalt diorama bevel
      this._roundRect(ctx, 24, 40, WORLD_W - 48, WORLD_H - 48, 44);
      ctx.fillStyle = '#0c0817'; ctx.fill();

      this._roundRect(ctx, 24, 24, WORLD_W - 48, WORLD_H - 48, 44);
      ctx.fillStyle = '#1f1932'; ctx.fill();
      ctx.lineWidth = 8; ctx.strokeStyle = '#3b295c'; ctx.stroke();

      ctx.fillStyle = '#271e3f'; ctx.beginPath(); ctx.ellipse(700, 465, 420, 265, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#2e2249'; ctx.beginPath(); ctx.ellipse(700, 465, 220, 150, 0, 0, Math.PI * 2); ctx.fill();

      const c = UNDERWORLD_STATIONS.crucible;
      const links = [UNDERWORLD_STATIONS.imp, UNDERWORLD_STATIONS.sybil, UNDERWORLD_STATIONS.badwork, UNDERWORLD_STATIONS.portal_up];
      for (const [color, lw] of [['#4c1d95', 38], ['#991b1b', 16], ['#f97316', 4]]) {
        ctx.strokeStyle = color; ctx.lineWidth = lw; ctx.lineCap = 'round';
        for (const st of links) {
          ctx.beginPath(); ctx.moveTo(c.x, c.y); ctx.lineTo(st.x, st.y); ctx.stroke();
        }
      }

      for (const em of EMBERS) {
        const ey = WORLD_H - ((em.y + this.time * em.spd) % (WORLD_H - 80)) - 20;
        const ex = em.x + Math.sin(this.time * 1.4 + em.p) * 14;
        ctx.fillStyle = em.r > 2.4 ? 'rgba(251, 146, 60, 0.72)' : 'rgba(192, 132, 252, 0.55)';
        ctx.beginPath(); ctx.arc(ex, ey, em.r, 0, Math.PI * 2); ctx.fill();
      }

      for (const [rx, ry, rw, rh] of [[135, 195, 44, 96], [1240, 210, 48, 108], [150, 700, 54, 90], [1215, 705, 50, 96], [420, 150, 36, 70], [970, 150, 38, 72]]) {
        ctx.fillStyle = 'rgba(0,0,0,0.45)'; ctx.beginPath(); ctx.ellipse(rx, ry + rh / 2, rw * 0.9, 14, 0, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#151024'; this._roundRect(ctx, rx - rw / 2, ry - rh / 2, rw, rh, 8); ctx.fill();
        ctx.strokeStyle = '#5b21b6'; ctx.lineWidth = 2; ctx.stroke();
        ctx.fillStyle = '#f97316'; ctx.beginPath(); ctx.arc(rx, ry - rh / 2 + 16, 4, 0, Math.PI * 2); ctx.fill();
      }

      const chov = this.hover?.id === 'crucible';
      this._glow(ctx, c.x, c.y, chov ? 115 : 88, '#dc2626');
      ctx.fillStyle = '#334155'; ctx.beginPath(); ctx.ellipse(c.x, c.y, 76, 48, 0, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#94a3b8'; ctx.lineWidth = 3; ctx.stroke();
      ctx.fillStyle = '#ea580c'; ctx.beginPath(); ctx.ellipse(c.x, c.y - 2, 54, 32, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#fde047';
      ctx.beginPath(); ctx.ellipse(c.x, c.y - 2, 26 + Math.sin(this.time * 4) * 5, 14 + Math.sin(this.time * 4) * 2, 0, 0, Math.PI * 2); ctx.fill();
      this._labelPill(ctx, c.x, c.y + 62, 'Run All Checks', chov);

      // Glows/shields/spotlight BEHIND altars so boxes & labels always stay crisp
      this._drawUnderworldAftermathBack(ctx);

      this._drawAttackAltar(ctx, UNDERWORLD_STATIONS.imp, 'impersonation', '#dc2626', 'shield', 'Fake ID');
      this._drawAttackAltar(ctx, UNDERWORLD_STATIONS.sybil, 'fake_reviews', '#d97706', 'ring', 'Fake Reviews');
      this._drawAttackAltar(ctx, UNDERWORLD_STATIONS.badwork, 'bad_work', '#e11d48', 'scroll', 'Bad Work');
      this._drawPortalArch(ctx, UNDERWORLD_STATIONS.portal_up, '#0d9488', '#5eead4', 'Overworld');

      // Status badges & floating intruder cleanly ON TOP
      this._drawUnderworldAftermathBadges(ctx);
    }

    _drawUnderworldAftermathBack(ctx) {
      if (this.attackLatest?.impersonation) {
        const st = UNDERWORLD_STATIONS.imp;
        ctx.save();
        // Left-facing emerald shield wall protecting altar from intruder on the left
        ctx.strokeStyle = '#34d399';
        ctx.lineWidth = 3.5;
        ctx.setLineDash([8, 5]);
        ctx.beginPath();
        ctx.arc(st.x - 12, st.y + 6, 70 + Math.sin(this.time * 4) * 2.5, Math.PI * 0.68, Math.PI * 1.32);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();
      }
      if (this.attackLatest?.fake_reviews) {
        const st = UNDERWORLD_STATIONS.sybil;
        const hasSockActors = Array.from(this.actors.values()).some(
          (a) => a.data?.id?.includes('sock') || a.data?.id?.includes('recip')
        );
        ctx.save();
        if (hasSockActors) {
          // Subtle amber quarantine ring on floor around the 3 spaced-out probe characters
          ctx.fillStyle = 'rgba(245, 158, 11, 0.08)';
          ctx.beginPath(); ctx.ellipse(st.x, 788, 248, 30, 0, 0, Math.PI * 2); ctx.fill();
          ctx.strokeStyle = 'rgba(245, 158, 11, 0.65)';
          ctx.lineWidth = 2.4;
          ctx.setLineDash([9, 6]);
          ctx.stroke();
          ctx.setLineDash([]);
        } else {
          for (let i = 0; i < 3; i += 1) {
            const ang = this.time * 0.7 + (i * Math.PI * 2) / 3;
            const sx = st.x + Math.cos(ang) * 94;
            const sy = st.y + Math.sin(ang) * 34;
            ctx.fillStyle = '#64748b';
            ctx.beginPath(); ctx.arc(sx, sy, 10, 0, Math.PI * 2); ctx.fill();
            ctx.strokeStyle = '#f59e0b'; ctx.lineWidth = 2; ctx.stroke();
          }
        }
        ctx.restore();
      }
      if (this.attackLatest?.bad_work) {
        const st = UNDERWORLD_STATIONS.badwork;
        ctx.save();
        // Soft gradient crimson spotlight cone fading smoothly from above
        const grad = ctx.createLinearGradient(0, st.y - 165, 0, st.y + 42);
        grad.addColorStop(0, 'rgba(225, 29, 72, 0)');
        grad.addColorStop(1, 'rgba(225, 29, 72, 0.28)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.moveTo(st.x - 56, st.y - 165);
        ctx.lineTo(st.x + 56, st.y - 165);
        ctx.lineTo(st.x + 92, st.y + 42);
        ctx.lineTo(st.x - 92, st.y + 42);
        ctx.closePath(); ctx.fill();
        ctx.fillStyle = 'rgba(225, 29, 72, 0.22)';
        ctx.beginPath(); ctx.ellipse(st.x, st.y + 40, 88, 18, 0, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }
    }

    _drawUnderworldAftermathBadges(ctx) {
      if (this.attackLatest?.impersonation) {
        const st = UNDERWORLD_STATIONS.imp;
        ctx.save();
        const gx = st.x - 122 + Math.sin(this.time * 5) * 3;
        ctx.fillStyle = 'rgba(244, 63, 94, 0.9)';
        ctx.beginPath(); ctx.arc(gx, st.y + 6, 13, 0, Math.PI * 2); ctx.fill();
        this._bubble(ctx, st.x - 122, st.y - 24, 'BLOCKED', '#b91c1c');
        ctx.restore();
      }
      if (this.attackLatest?.fake_reviews) {
        const st = UNDERWORLD_STATIONS.sybil;
        this._bubble(ctx, st.x + 88, st.y - 66, 'EXCLUDED', '#b45309');
      }
      if (this.attackLatest?.bad_work) {
        const st = UNDERWORLD_STATIONS.badwork;
        this._bubble(ctx, st.x, st.y - 196, 'CAUGHT', '#be123c');
      }
    }

    _drawAttackAltar(ctx, st, attackKey, accent, emblem, label) {
      const hovered = this.hover?.id === st.id;
      const latest = this.attackLatest?.[attackKey];
      const statusCol = !latest ? accent : (['rejected', 'excluded', 'caught'].includes(latest.network_outcome) ? '#10b981' : '#ef4444');
      const tag = latest ? `${label} · ${latest.network_outcome === 'rejected' ? 'Blocked' : (latest.network_outcome === 'excluded' ? 'Excluded' : 'Caught')}` : label;
      const sprite = this.buildingSprites?.[attackKey];
      ctx.save();
      this._glow(ctx, st.x, st.y - 8, hovered ? 108 : 78, statusCol);
      if (sprite && sprite.complete && sprite.naturalWidth > 0) {
        const drawW = attackKey === 'impersonation' ? 168 : (attackKey === 'fake_reviews' ? 108 : 146);
        const drawH = drawW * (sprite.naturalHeight / sprite.naturalWidth);
        ctx.fillStyle = 'rgba(0, 0, 0, 0.42)';
        ctx.beginPath(); ctx.ellipse(st.x, st.y + 34, drawW * 0.42, 18, 0, 0, Math.PI * 2); ctx.fill();
        ctx.drawImage(sprite, st.x - drawW / 2, st.y + 44 - drawH, drawW, drawH);
        this._labelPill(ctx, st.x, st.y + 58, tag, hovered);
        ctx.restore();
        return;
      }
      this._roundRect(ctx, st.x - 56, st.y - 26, 112, 66, 12);
      ctx.fillStyle = '#181228'; ctx.fill();
      ctx.strokeStyle = statusCol; ctx.lineWidth = 3.2; ctx.stroke();
      ctx.strokeStyle = statusCol; ctx.fillStyle = statusCol; ctx.lineWidth = 3;
      if (emblem === 'shield') {
        ctx.beginPath();
        ctx.moveTo(st.x, st.y - 16); ctx.lineTo(st.x + 18, st.y - 9); ctx.lineTo(st.x + 15, st.y + 12);
        ctx.lineTo(st.x, st.y + 24); ctx.lineTo(st.x - 15, st.y + 12); ctx.lineTo(st.x - 18, st.y - 9);
        ctx.closePath(); ctx.stroke();
      } else if (emblem === 'ring') {
        ctx.beginPath(); ctx.arc(st.x, st.y + 6, 18, 0, Math.PI * 2); ctx.stroke();
        for (let i = 0; i < 4; i += 1) {
          const ang = this.time * 0.9 + (i * Math.PI) / 2;
          ctx.beginPath(); ctx.arc(st.x + Math.cos(ang) * 18, st.y + 6 + Math.sin(ang) * 18, 5, 0, Math.PI * 2); ctx.fill();
        }
      } else {
        this._roundRect(ctx, st.x - 16, st.y - 14, 32, 38, 4); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(st.x - 8, st.y - 3); ctx.lineTo(st.x + 8, st.y + 13);
        ctx.moveTo(st.x + 8, st.y - 3); ctx.lineTo(st.x - 8, st.y + 13); ctx.stroke();
      }
      this._labelPill(ctx, st.x, st.y + 52, tag, hovered);
      ctx.restore();
    }

    _drawPortalArch(ctx, st, outerCol, innerCol, label) {
      const hovered = this.hover?.id === st.id;
      ctx.save();
      this._glow(ctx, st.x, st.y - 12, hovered ? 92 : 66, innerCol);
      ctx.fillStyle = '#334155'; this._roundRect(ctx, st.x - 36, st.y - 52, 72, 82, 36); ctx.fill();
      ctx.strokeStyle = '#0f172a'; ctx.lineWidth = 3; ctx.stroke();
      const spin = this.time * 3;
      ctx.fillStyle = outerCol; ctx.beginPath(); ctx.ellipse(st.x, st.y - 10, 24, 34, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = innerCol; ctx.beginPath(); ctx.ellipse(st.x + Math.cos(spin) * 2.5, st.y - 10 + Math.sin(spin) * 2.5, 13, 21, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(st.x, st.y - 10, 5 + Math.sin(spin * 2) * 1.5, 0, Math.PI * 2); ctx.fill();
      this._labelPill(ctx, st.x, st.y + 46, label, hovered);
      ctx.restore();
    }

    // ---------------- SHARED PROPS ----------------

    _drawTrees(ctx, layer) {
      for (const [tx, ty, r] of TREES) {
        if (layer === 'back' && ty > 500) continue;
        if (layer === 'front' && ty <= 500) continue;
        const sway = Math.sin(this.time * 1.3 + tx * 0.05) * 2.2;
        ctx.fillStyle = 'rgba(20, 42, 20, 0.2)'; ctx.beginPath(); ctx.ellipse(tx, ty + 18, r * 0.85, r * 0.36, 0, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#7c5333'; ctx.fillRect(tx - 6, ty - 2, 12, 22);
        ctx.fillStyle = '#3f7d47'; ctx.beginPath(); ctx.arc(tx + sway, ty - 14, r, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#539c58'; ctx.beginPath(); ctx.arc(tx - r * 0.25 + sway, ty - 20, r * 0.65, 0, Math.PI * 2); ctx.fill();
      }
    }

    _drawLantern(ctx, x, y) {
      const pulse = 0.55 + Math.sin(this.time * 3 + x) * 0.12;
      this._glow(ctx, x, y - 24, 30, '#fde68a');
      ctx.fillStyle = 'rgba(20,30,40,0.22)'; ctx.beginPath(); ctx.ellipse(x, y + 3, 7, 3, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#334155'; ctx.fillRect(x - 2, y - 22, 4, 24);
      ctx.fillStyle = `rgba(254, 240, 138, ${pulse + 0.3})`; ctx.beginPath(); ctx.arc(x, y - 25, 5, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 1.5; ctx.stroke();
    }

    _drawFountain(ctx, x, y) {
      ctx.fillStyle = 'rgba(20,30,40,0.18)'; ctx.beginPath(); ctx.ellipse(x, y + 10, 62, 42, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#b9c2c9'; ctx.beginPath(); ctx.ellipse(x, y, 58, 38, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#48b3cf'; ctx.beginPath(); ctx.ellipse(x, y - 2, 46, 28, 0, 0, Math.PI * 2); ctx.fill();
      const rip = (this.time * 0.9) % 1;
      ctx.strokeStyle = `rgba(255,255,255,${(1 - rip) * 0.7})`; ctx.lineWidth = 2.5;
      ctx.beginPath(); ctx.ellipse(x, y - 2, 8 + rip * 34, 5 + rip * 20, 0, 0, Math.PI * 2); ctx.stroke();
      ctx.fillStyle = '#d3dbe0'; ctx.fillRect(x - 7, y - 28, 14, 28);
      ctx.fillStyle = '#9fe9fa'; ctx.beginPath(); ctx.arc(x, y - 32 + Math.sin(this.time * 5) * 2, 6, 0, Math.PI * 2); ctx.fill();
    }

    _drawQuestBoard(ctx, st) {
      const hovered = this.hover?.id === st.id;
      ctx.save();
      if (hovered) this._glow(ctx, st.x, st.y, 70, '#fde047');
      ctx.fillStyle = 'rgba(20,30,40,0.2)'; ctx.beginPath(); ctx.ellipse(st.x, st.y + 34, 56, 14, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#6f4826'; ctx.fillRect(st.x - 42, st.y - 6, 10, 42); ctx.fillRect(st.x + 32, st.y - 6, 10, 42);
      this._roundRect(ctx, st.x - 52, st.y - 44, 104, 56, 8);
      ctx.fillStyle = '#9c6838'; ctx.fill(); ctx.lineWidth = 4; ctx.strokeStyle = '#6b4220'; ctx.stroke();
      for (const [nx, ny, col] of [[-34, -32, '#fff5cc'], [-4, -34, '#e0f2fe'], [18, -28, '#ffe4e6'], [-20, -14, '#dcfce7']]) {
        ctx.fillStyle = col; ctx.fillRect(st.x + nx, st.y + ny, 22, 18);
      }
      this._labelPill(ctx, st.x, st.y + 52, st.label, hovered);
      ctx.restore();
    }

    _drawBuilding(ctx, st, wall, roof, roofDark, kind, label) {
      const hovered = this.hover?.id === st.id;
      const isActive = this.activeStations.has(st.id);
      ctx.save();
      if (hovered || isActive) this._glow(ctx, st.x, st.y, isActive ? 104 : 92, isActive ? '#fbbf24' : '#fff7cc');

      // Pulsing active ring
      if (isActive) {
        const r = 74 + Math.sin(this.time * 5) * 6;
        ctx.strokeStyle = 'rgba(251, 191, 36, 0.85)'; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.ellipse(st.x, st.y + 28, r, r * 0.42, 0, 0, Math.PI * 2); ctx.stroke();
      }

      // Render bespoke illustrated PNG sprite when loaded (keeps distinct silhouettes!)
      const sprite = this.buildingSprites?.[kind];
      if (sprite && sprite.complete && sprite.naturalWidth > 0) {
        const targetW = kind === 'audit' ? 186 : (kind === 'archive' ? 182 : 162);
        const ratio = sprite.naturalHeight / sprite.naturalWidth;
        const drawW = targetW;
        const drawH = targetW * ratio;
        ctx.fillStyle = 'rgba(20, 34, 22, 0.24)';
        ctx.beginPath(); ctx.ellipse(st.x, st.y + 48, drawW * 0.44, 22, 0, 0, Math.PI * 2); ctx.fill();
        ctx.drawImage(sprite, st.x - drawW / 2, st.y + 56 - drawH, drawW, drawH);
        this._labelPill(ctx, st.x, st.y + 70, label, hovered || isActive);
        ctx.restore();
        return;
      }

      ctx.fillStyle = 'rgba(20,30,40,0.22)'; ctx.beginPath(); ctx.ellipse(st.x, st.y + 38, 72, 23, 0, 0, Math.PI * 2); ctx.fill();
      for (const [bx, by] of [[-62, 24], [62, 24]]) {
        ctx.fillStyle = '#3b7e45'; ctx.beginPath(); ctx.arc(st.x + bx, st.y + by, 14, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#53a25d'; ctx.beginPath(); ctx.arc(st.x + bx - 3, st.y + by - 4, 9, 0, Math.PI * 2); ctx.fill();
      }

      // Chimney on Research & Write cottages
      if (kind === 'archive' || kind === 'studio') {
        ctx.fillStyle = '#7c6252'; ctx.fillRect(st.x + 28, st.y - 60, 16, 28);
        ctx.fillStyle = '#523e33'; ctx.fillRect(st.x + 25, st.y - 63, 22, 6);
      }

      this._roundRect(ctx, st.x - 58, st.y - 24, 116, 62, 8);
      ctx.fillStyle = wall; ctx.fill(); ctx.strokeStyle = '#4a3d2a'; ctx.lineWidth = 3; ctx.stroke();
      ctx.fillStyle = 'rgba(74,61,42,0.16)'; ctx.fillRect(st.x - 56, st.y + 26, 112, 10);

      // Door
      ctx.beginPath();
      ctx.moveTo(st.x - 14, st.y + 38); ctx.lineTo(st.x - 14, st.y + 14);
      ctx.arc(st.x, st.y + 14, 14, Math.PI, 0); ctx.lineTo(st.x + 14, st.y + 38); ctx.closePath();
      ctx.fillStyle = '#6e4729'; ctx.fill(); ctx.strokeStyle = '#3d2514'; ctx.lineWidth = 2; ctx.stroke();
      ctx.fillStyle = '#facc15'; ctx.beginPath(); ctx.arc(st.x + 7, st.y + 25, 2.2, 0, Math.PI * 2); ctx.fill();

      // Windows glow brighter when active
      for (const wx of [-44, 26]) {
        this._roundRect(ctx, st.x + wx, st.y - 4, 18, 17, 3);
        ctx.fillStyle = isActive ? '#fef08a' : '#ffe18c'; ctx.fill();
        ctx.strokeStyle = '#5c4128'; ctx.lineWidth = 2; ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(st.x + wx + 9, st.y - 4); ctx.lineTo(st.x + wx + 9, st.y + 13);
        ctx.moveTo(st.x + wx, st.y + 4.5); ctx.lineTo(st.x + wx + 18, st.y + 4.5);
        ctx.stroke();
      }

      // Roof
      ctx.beginPath(); ctx.moveTo(st.x - 70, st.y - 17); ctx.lineTo(st.x, st.y - 72); ctx.lineTo(st.x + 70, st.y - 17); ctx.closePath();
      ctx.fillStyle = roof; ctx.fill(); ctx.strokeStyle = '#25211c'; ctx.lineWidth = 3; ctx.stroke();
      ctx.beginPath(); ctx.moveTo(st.x - 64, st.y - 20); ctx.lineTo(st.x, st.y - 66); ctx.lineTo(st.x + 64, st.y - 20);
      ctx.strokeStyle = roofDark; ctx.lineWidth = 4; ctx.stroke();

      // Striped awning on Write studio
      if (kind === 'studio') {
        for (let i = 0; i < 5; i += 1) {
          ctx.fillStyle = i % 2 === 0 ? '#fffdf5' : '#c05e20';
          ctx.fillRect(st.x - 20 + i * 8, st.y - 4, 8, 8);
        }
        ctx.strokeStyle = '#4a3d2a'; ctx.lineWidth = 1.6;
        ctx.strokeRect(st.x - 20, st.y - 4, 40, 8);
      }

      ctx.fillStyle = '#fffdf5'; ctx.beginPath(); ctx.arc(st.x, st.y - 36, 15, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = roofDark; ctx.lineWidth = 2.2; ctx.stroke();
      ctx.fillStyle = roofDark; ctx.strokeStyle = roofDark;
      if (kind === 'archive') {
        ctx.fillRect(st.x - 7, st.y - 43, 6, 13); ctx.fillRect(st.x + 1, st.y - 41, 6, 11);
      } else if (kind === 'audit') {
        ctx.beginPath(); ctx.moveTo(st.x, st.y - 44); ctx.lineTo(st.x, st.y - 29); ctx.moveTo(st.x - 8, st.y - 41); ctx.lineTo(st.x + 8, st.y - 41); ctx.stroke();
        ctx.beginPath(); ctx.arc(st.x - 7, st.y - 35, 3, 0, Math.PI); ctx.stroke();
        ctx.beginPath(); ctx.arc(st.x + 7, st.y - 35, 3, 0, Math.PI); ctx.stroke();
      } else {
        ctx.beginPath(); ctx.moveTo(st.x - 6, st.y - 30); ctx.lineTo(st.x + 6, st.y - 43); ctx.stroke();
        ctx.beginPath(); ctx.arc(st.x - 6, st.y - 30, 2.2, 0, Math.PI * 2); ctx.fill();
      }

      this._labelPill(ctx, st.x, st.y + 58, label, hovered || isActive);
      ctx.restore();
    }

    _drawVault(ctx, st) {
      const hovered = this.hover?.id === st.id;
      ctx.save();
      this._glow(ctx, st.x, st.y - 12, hovered ? 86 : 62, this.ledgerValid ? '#34d399' : '#ef4444');
      ctx.fillStyle = 'rgba(20,30,40,0.22)'; ctx.beginPath(); ctx.ellipse(st.x, st.y + 30, 54, 18, 0, 0, Math.PI * 2); ctx.fill();
      this._roundRect(ctx, st.x - 42, st.y - 4, 84, 34, 8);
      ctx.fillStyle = '#cbd5e1'; ctx.fill(); ctx.strokeStyle = '#475569'; ctx.lineWidth = 3; ctx.stroke();
      const bob = Math.sin(this.time * 2.5) * 5;
      ctx.beginPath();
      ctx.moveTo(st.x, st.y - 64 + bob); ctx.lineTo(st.x + 24, st.y - 28 + bob);
      ctx.lineTo(st.x, st.y - 4 + bob); ctx.lineTo(st.x - 24, st.y - 28 + bob); ctx.closePath();
      ctx.fillStyle = this.ledgerValid ? '#22c58b' : '#ef4444'; ctx.fill();
      ctx.strokeStyle = '#0f3d2e'; ctx.lineWidth = 2.5; ctx.stroke();
      this._labelPill(ctx, st.x, st.y + 50, st.label, hovered);
      ctx.restore();
    }

    _drawBench(ctx, st) {
      const hovered = this.hover?.id === st.id;
      const resting = this.getRestingCount();
      const label = resting > 0 ? `Agent Lobby · ${resting} resting` : 'Agent Lobby';
      const sprite = this.buildingSprites?.lobby;
      ctx.save();
      if (hovered) this._glow(ctx, st.x, st.y, 96, '#5eead4');
      if (sprite && sprite.complete && sprite.naturalWidth > 0) {
        const drawW = 166;
        const drawH = drawW * (sprite.naturalHeight / sprite.naturalWidth);
        ctx.fillStyle = 'rgba(20, 34, 22, 0.24)';
        ctx.beginPath(); ctx.ellipse(st.x, st.y + 46, drawW * 0.44, 21, 0, 0, Math.PI * 2); ctx.fill();
        ctx.drawImage(sprite, st.x - drawW / 2, st.y + 54 - drawH, drawW, drawH);
        this._labelPill(ctx, st.x, st.y + 68, label, hovered);
        ctx.restore();
        return;
      }
      ctx.fillStyle = '#8b5e34'; this._roundRect(ctx, st.x - 34, st.y - 8, 68, 14, 4); ctx.fill();
      ctx.fillStyle = '#5c3b1e'; ctx.fillRect(st.x - 28, st.y + 6, 8, 12); ctx.fillRect(st.x + 20, st.y + 6, 8, 12);
      this._labelPill(ctx, st.x, st.y + 34, label, hovered);
      ctx.restore();
    }

    _drawActors(ctx) {
      const visible = Array.from(this.actors.values())
        .filter((a) => this.actorVisibleInRealm(a.data))
        .sort((a, b) => a.y - b.y);
      for (const a of visible) this._drawCharacter(ctx, a);
    }

    _drawCharacter(ctx, a) {
      const d = a.data;
      const roleKey = d.is_attack_fixture ? 'attacker' : (ROLE_COLORS[d.role_hint] ? d.role_hint : 'general');
      const pal = d.status !== 'active' ? { body: '#8b95a5', hat: '#475569', accent: '#cbd5e1' } : ROLE_COLORS[roleKey];
      const bob = a.moving ? Math.abs(Math.sin(a.phase)) * 6 : Math.sin(a.phase) * 1.8;
      const step = a.moving ? Math.sin(a.phase) * 4.5 : 0;
      const hovered = this.hover?.kind === 'actor' && this.hover?.id === a.id;

      ctx.save();
      ctx.translate(a.x, a.y);

      const q = d.reputation?.dimensions?.quality?.score ?? 0.5;
      const samples = d.reputation?.sample_count ?? 0;
      ctx.beginPath(); ctx.ellipse(0, 6, hovered ? 26 : 21, hovered ? 11 : 9, 0, 0, Math.PI * 2);
      if (samples === 0) {
        ctx.setLineDash([4, 4]); ctx.strokeStyle = 'rgba(255,255,255,0.7)';
      } else {
        ctx.strokeStyle = q >= 0.5 ? '#fde047' : '#f87171';
      }
      ctx.lineWidth = hovered ? 3.5 : 2.2; ctx.stroke(); ctx.setLineDash([]);

      ctx.fillStyle = 'rgba(18, 28, 18, 0.28)'; ctx.beginPath(); ctx.ellipse(0, 6, 15, 6, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#2b241d';
      ctx.beginPath(); ctx.arc(-6, 3 + step * 0.4, 4.5, 0, Math.PI * 2); ctx.fill();
      ctx.beginPath(); ctx.arc(6, 3 - step * 0.4, 4.5, 0, Math.PI * 2); ctx.fill();

      // Scout backpack behind tunic
      if (roleKey === 'researcher') {
        this._roundRect(ctx, -18, -22 - bob, 10, 18, 4);
        ctx.fillStyle = '#8b5e34'; ctx.fill(); ctx.strokeStyle = '#1e242b'; ctx.lineWidth = 1.8; ctx.stroke();
      }

      // Tunic
      this._roundRect(ctx, -13, -24 - bob, 26, 26, 10);
      ctx.fillStyle = pal.body; ctx.fill(); ctx.strokeStyle = '#1e242b'; ctx.lineWidth = 2.2; ctx.stroke();

      // Head
      ctx.beginPath(); ctx.arc(0, -34 - bob, 13.5, 0, Math.PI * 2);
      ctx.fillStyle = '#f6d5b0'; ctx.fill(); ctx.stroke();

      // Distinct hats & silhouettes by role
      ctx.fillStyle = pal.hat;
      if (roleKey === 'researcher') {
        // Explorer hood + leaf feather
        ctx.beginPath(); ctx.arc(0, -40 - bob, 14, Math.PI, Math.PI * 2); ctx.fill(); ctx.stroke();
        ctx.fillStyle = '#4ade80';
        ctx.beginPath(); ctx.ellipse(10, -49 - bob, 8, 3.5, -0.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      } else if (roleKey === 'analyst') {
        // Scholar flat cap + brass glasses
        ctx.beginPath(); ctx.arc(0, -40 - bob, 13.5, Math.PI, Math.PI * 2); ctx.fill(); ctx.stroke();
        ctx.fillRect(-17, -42 - bob, 34, 4);
      } else if (roleKey === 'editor') {
        // Tilted artist beret + white quill feather
        ctx.beginPath(); ctx.ellipse(-2, -45 - bob, 15, 7, -0.22, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        ctx.fillStyle = '#fffbeb';
        ctx.beginPath(); ctx.ellipse(12, -52 - bob, 9, 3, -0.7, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      } else if (roleKey === 'attacker') {
        // Pointed shadow hood + mask
        ctx.beginPath(); ctx.moveTo(-14, -38 - bob); ctx.lineTo(0, -56 - bob); ctx.lineTo(14, -38 - bob); ctx.closePath(); ctx.fill(); ctx.stroke();
        ctx.fillStyle = '#1e1b2e'; ctx.fillRect(-11, -33 - bob, 22, 7);
      } else {
        ctx.beginPath(); ctx.arc(0, -40 - bob, 13.5, Math.PI, Math.PI * 2); ctx.fill(); ctx.stroke();
      }

      // Eyes + Auditor glasses
      const blink = Math.sin(this.time * 0.9 + a.phase) > 0.985;
      ctx.fillStyle = '#1e242b';
      const ex = a.facing * 2.2;
      if (blink || d.status !== 'active') {
        ctx.fillRect(-6 + ex, -34 - bob, 4, 1.8); ctx.fillRect(2 + ex, -34 - bob, 4, 1.8);
      } else {
        ctx.beginPath(); ctx.arc(-4.5 + ex, -34 - bob, 2, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.arc(4.5 + ex, -34 - bob, 2, 0, Math.PI * 2); ctx.fill();
      }
      if (roleKey === 'analyst') {
        ctx.strokeStyle = '#d97706'; ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.arc(-4.5 + ex, -34 - bob, 4.2, 0, Math.PI * 2); ctx.stroke();
        ctx.beginPath(); ctx.arc(4.5 + ex, -34 - bob, 4.2, 0, Math.PI * 2); ctx.stroke();
      }

      // Held props (spyglass / clipboard / quill)
      if (roleKey === 'analyst') {
        ctx.fillStyle = '#fef3c7'; ctx.fillRect(10, -20 - bob, 8, 11);
        ctx.strokeStyle = '#78350f'; ctx.lineWidth = 1.4; ctx.strokeRect(10, -20 - bob, 8, 11);
      } else if (roleKey === 'editor') {
        ctx.strokeStyle = '#fffdf5'; ctx.lineWidth = 2.6;
        ctx.beginPath(); ctx.moveTo(11, -10 - bob); ctx.lineTo(20, -26 - bob); ctx.stroke();
      } else if (roleKey === 'researcher') {
        ctx.fillStyle = '#d97706'; ctx.fillRect(10, -18 - bob, 9, 4);
      }

      // Nameplate with MMO Rank badge
      const rank = getAgentRank(d);
      this._nameplateWithRank(ctx, 0, 22, d.display_name, rank, hovered);

      // Persistent RPG dialogue bubble over character head showing live action
      const liveDlg = this._liveDialogue(a);
      if (d.status !== 'active') this._speechBubble(ctx, 0, -68 - bob, d.status === 'suspended' ? 'ZZZ · Paused' : 'OFF', '#475569', '#94a3b8');
      else if (a.bubble) this._speechBubble(ctx, 0, -68 - bob, a.bubble, '#1d2633', '#fbbf24');
      else if (liveDlg) this._speechBubble(ctx, 0, -68 - bob, liveDlg.text, liveDlg.bg, liveDlg.dot);
      ctx.restore();
    }

    _liveDialogue(a) {
      const d = a.data;
      if (!d) return null;
      if (this.realm === 'underworld' || d.is_attack_fixture || d.activity === 'blocked') {
        if (d.id.includes('impostor')) {
          return this.attackLatest?.impersonation
            ? { text: 'Fake ID blocked!', bg: '#3f1024', dot: '#f43f5e' }
            : { text: 'Ready to spoof ID', bg: '#2b1640', dot: '#c084fc' };
        }
        if (d.id.includes('sock') || d.id.includes('recip')) {
          return this.attackLatest?.fake_reviews
            ? { text: 'Reviews excluded!', bg: '#3b240b', dot: '#f59e0b' }
            : { text: 'Sockpuppet ring', bg: '#2b1640', dot: '#fbbf24' };
        }
        if (d.activity === 'blocked') return { text: 'Caught by checks!', bg: '#450a0a', dot: '#ef4444' };
        return null;
      }

      const act = d.activity || '';
      if (act === 'research:pending') return { text: 'Heading to Research…', bg: '#134e3a', dot: '#fbbf24' };
      if (act === 'research:claimed') return { text: 'Reading sources…', bg: '#134e3a', dot: '#34d399' };
      if (act === 'audit:pending') return { text: 'Heading to Review…', bg: '#1e3a8a', dot: '#fbbf24' };
      if (act === 'audit:claimed') return { text: 'Fact-checking…', bg: '#1e3a8a', dot: '#60a5fa' };
      if (act === 'compose:pending') return { text: 'Heading to Write…', bg: '#7c2d12', dot: '#fbbf24' };
      if (act === 'compose:claimed') return { text: 'Drafting brief…', bg: '#7c2d12', dot: '#fb923c' };

      if (this._isMissionActive() && this._currentMissionTeamIds().has(d.id)) {
        const stg = this.currentMission?.current_stage || '';
        if (d.role_hint === 'researcher') {
          return (stg === 'audit' || stg === 'compose' || stg === 'evaluate')
            ? { text: 'Sources sent ✓', bg: '#14532d', dot: '#4ade80' }
            : { text: 'Starting research…', bg: '#134e3a', dot: '#fbbf24' };
        }
        if (d.role_hint === 'analyst') {
          return (stg === 'compose' || stg === 'evaluate')
            ? { text: 'Audit done ✓', bg: '#1e3a8a', dot: '#60a5fa' }
            : { text: 'Waiting to audit…', bg: '#1e293b', dot: '#93c5fd' };
        }
        if (d.role_hint === 'editor') {
          return stg === 'evaluate'
            ? { text: 'Brief submitted ✓', bg: '#7c2d12', dot: '#fbbf24' }
            : { text: 'Waiting to write…', bg: '#1e293b', dot: '#fdba74' };
        }
        return { text: 'On mission team', bg: '#1d2633', dot: '#fbbf24' };
      }

      if (this.pinnedIds.has(d.id)) {
        return { text: 'Ready for orders!', bg: '#0f3d38', dot: '#5eead4' };
      }
      return null;
    }

    _nameplateWithRank(ctx, x, y, text, rank, active) {
      ctx.font = '700 12px "Segoe UI", system-ui, sans-serif';
      const tw = ctx.measureText(text).width;
      const badgeW = 18;
      const pad = 10;
      const w = badgeW + tw + pad + 8;
      const left = x - w / 2;
      this._roundRect(ctx, left, y - 10, w, 20, 999);
      ctx.fillStyle = active ? (this.realm === 'underworld' ? '#7c3aed' : '#1d6b58') : 'rgba(24, 34, 48, 0.9)';
      ctx.fill();

      // Rank pill on left of nameplate
      this._roundRect(ctx, left + 3, y - 7.5, badgeW - 2, 15, 7);
      ctx.fillStyle = rank.bg;
      ctx.fill();
      ctx.strokeStyle = rank.border;
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.fillStyle = rank.fg;
      ctx.font = '900 10px "Segoe UI", system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(rank.tier, left + 3 + (badgeW - 2) / 2, y + 0.5);

      ctx.fillStyle = '#fffdf6';
      ctx.font = '700 12px "Segoe UI", system-ui, sans-serif';
      ctx.textAlign = 'left';
      ctx.fillText(text, left + badgeW + 6, y + 0.5);
    }

    _speechBubble(ctx, x, y, text, bg, dotCol = '#5eead4') {
      ctx.save();
      ctx.font = '700 11px "Segoe UI", system-ui, sans-serif';
      const tw = ctx.measureText(text).width;
      const w = tw + 24;
      const bx = x - w / 2;
      const by = y - 13;
      this._roundRect(ctx, bx, by, w, 22, 9);
      ctx.fillStyle = bg;
      ctx.fill();
      ctx.strokeStyle = 'rgba(255, 253, 246, 0.35)';
      ctx.lineWidth = 1.4;
      ctx.stroke();
      // Pointer triangle down to head
      ctx.beginPath();
      ctx.moveTo(x - 4, by + 22);
      ctx.lineTo(x + 4, by + 22);
      ctx.lineTo(x, by + 27);
      ctx.closePath();
      ctx.fillStyle = bg;
      ctx.fill();

      // Status dot
      ctx.fillStyle = dotCol;
      ctx.beginPath();
      ctx.arc(bx + 10, by + 11, 3.2, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#fffdf6';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(text, bx + 17, by + 11.5);
      ctx.restore();
    }

    _drawPackets(ctx) {
      for (const p of this.packets) {
        const u = p.bounce ? (p.t < 0.5 ? p.t * 2 : (1 - p.t) * 2) : p.t;
        const x = p.x1 + (p.x2 - p.x1) * u;
        const y = p.y1 + (p.y2 - p.y1) * u - Math.sin(u * Math.PI) * 58;
        ctx.save();
        this._roundRect(ctx, x - 11, y - 8, 22, 16, 3);
        ctx.fillStyle = '#fffdf5'; ctx.fill(); ctx.strokeStyle = p.color; ctx.lineWidth = 2.8; ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x - 10, y - 6); ctx.lineTo(x, y + 2); ctx.lineTo(x + 10, y - 6); ctx.stroke();
        ctx.restore();
      }
    }

    _drawParticles(ctx) {
      for (const pt of this.particles) {
        ctx.globalAlpha = Math.max(0, pt.life / pt.maxLife);
        ctx.fillStyle = pt.color; ctx.beginPath(); ctx.arc(pt.x, pt.y, pt.r, 0, Math.PI * 2); ctx.fill();
      }
      ctx.globalAlpha = 1;
    }

    _drawAttackAnim(ctx) {
      const anim = this.attackAnim;
      if (!anim || this.realm !== 'underworld') return;
      const p = Math.min(1, anim.t / anim.dur);
      ctx.save();
      if (anim.type === 'impersonation') {
        const st = UNDERWORLD_STATIONS.imp;
        const gx = p < 0.42 ? 85 + (st.x - 180) * (p / 0.42) : (st.x - 95) - (p - 0.42) * 115;
        ctx.fillStyle = '#f43f5e';
        ctx.beginPath(); ctx.arc(gx, st.y + 6, 17, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#fff';
        ctx.beginPath(); ctx.arc(gx - 5, st.y + 2, 2.8, 0, Math.PI * 2); ctx.arc(gx + 5, st.y + 2, 2.8, 0, Math.PI * 2); ctx.fill();
        // Left-facing emerald shield wall
        ctx.strokeStyle = '#34d399'; ctx.lineWidth = p > 0.35 && p < 0.65 ? 8 : 4;
        ctx.beginPath(); ctx.arc(st.x - 12, st.y + 6, 72, Math.PI * 0.68, Math.PI * 1.32); ctx.stroke();
      } else if (anim.type === 'fake_reviews') {
        const st = UNDERWORLD_STATIONS.sybil;
        const rad = p < 0.42 ? 210 - p * 230 : 112;
        for (let i = 0; i < 3; i += 1) {
          const ang = (i * Math.PI * 2) / 3 + p * 7;
          ctx.fillStyle = p > 0.42 ? '#475569' : '#f59e0b';
          ctx.beginPath(); ctx.arc(st.x + Math.cos(ang) * rad, st.y + Math.sin(ang) * (rad * 0.34), 13, 0, Math.PI * 2); ctx.fill();
          ctx.strokeStyle = p > 0.42 ? '#ef4444' : '#fde047'; ctx.lineWidth = 2.5; ctx.stroke();
        }
      } else {
        const st = UNDERWORLD_STATIONS.badwork;
        const grad = ctx.createLinearGradient(0, st.y - 170, 0, st.y + 44);
        grad.addColorStop(0, 'rgba(225, 29, 72, 0)');
        grad.addColorStop(1, `rgba(225, 29, 72, ${p > 0.3 ? 0.38 : 0.18})`);
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.moveTo(st.x - 62, st.y - 170); ctx.lineTo(st.x + 62, st.y - 170);
        ctx.lineTo(st.x + 100, st.y + 44); ctx.lineTo(st.x - 100, st.y + 44);
        ctx.closePath(); ctx.fill();
        const sy = st.y - 68 + Math.min(1, p / 0.4) * 58;
        this._roundRect(ctx, st.x - 20, sy - 22, 40, 44, 6);
        ctx.fillStyle = '#fecdd3'; ctx.fill(); ctx.strokeStyle = '#be123c'; ctx.lineWidth = 3; ctx.stroke();
      }
      ctx.restore();
    }

    _drawPopups(ctx) {
      for (const pp of this.popups) {
        const alpha = Math.min(1, (pp.life / pp.maxLife) * 1.4);
        ctx.save();
        ctx.globalAlpha = Math.max(0, alpha);
        ctx.font = '800 13px "Segoe UI", system-ui, sans-serif';
        const w = ctx.measureText(pp.text).width + 20;
        this._roundRect(ctx, pp.x - w / 2, pp.y - 13, w, 26, 999);
        ctx.fillStyle = pp.color;
        ctx.fill();
        ctx.strokeStyle = 'rgba(255,255,255,0.85)';
        ctx.lineWidth = 1.8;
        ctx.stroke();
        ctx.fillStyle = '#ffffff';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(pp.text, pp.x, pp.y + 0.5);
        ctx.restore();
      }
    }

    _glow(ctx, x, y, r, color) {
      const grad = ctx.createRadialGradient(x, y, 6, x, y, r);
      grad.addColorStop(0, `${color}aa`); grad.addColorStop(1, `${color}00`);
      ctx.fillStyle = grad; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
    }

    _labelPill(ctx, x, y, text, active) {
      ctx.font = '700 12px "Segoe UI", system-ui, sans-serif';
      const w = ctx.measureText(text).width + 16;
      this._roundRect(ctx, x - w / 2, y - 10, w, 20, 999);
      ctx.fillStyle = active ? (this.realm === 'underworld' ? '#7c3aed' : '#1d6b58') : 'rgba(24, 34, 48, 0.88)';
      ctx.fill();
      ctx.fillStyle = '#fffdf6'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(text, x, y + 0.5);
    }

    _bubble(ctx, x, y, text, bg) {
      ctx.font = '700 11px "Segoe UI", system-ui, sans-serif';
      const w = ctx.measureText(text).width + 14;
      this._roundRect(ctx, x - w / 2, y - 12, w, 22, 8);
      ctx.fillStyle = bg; ctx.fill();
      ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(text, x, y - 1);
    }

    _roundRect(ctx, x, y, w, h, r) {
      const rr = Math.max(0, Math.min(r, w / 2, h / 2));
      ctx.beginPath();
      ctx.moveTo(x + rr, y);
      ctx.arcTo(x + w, y, x + w, y + h, rr);
      ctx.arcTo(x + w, y + h, x, y + h, rr);
      ctx.arcTo(x, y + h, x, y, rr);
      ctx.arcTo(x, y, x + w, y, rr);
      ctx.closePath();
    }
  }

  function drawPortrait(canvas, roleKey = 'general', status = 'active') {
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const pal = status !== 'active'
      ? { body: '#8b95a5', hat: '#475569', bg1: '#cbd5e1', bg2: '#94a3b8' }
      : (roleKey === 'researcher' ? { ...ROLE_COLORS.researcher, bg1: '#d1fae5', bg2: '#6ee7b7' }
        : (roleKey === 'analyst' ? { ...ROLE_COLORS.analyst, bg1: '#dbeafe', bg2: '#93c5fd' }
          : (roleKey === 'editor' ? { ...ROLE_COLORS.editor, bg1: '#ffedd5', bg2: '#fdba74' }
            : (roleKey === 'attacker' ? { ...ROLE_COLORS.attacker, bg1: '#3b0764', bg2: '#1e1b4b' }
              : { ...ROLE_COLORS.general, bg1: '#cffafe', bg2: '#67e8f9' }))));

    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, pal.bg1);
    grad.addColorStop(1, pal.bg2);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    ctx.fillStyle = roleKey === 'attacker' ? 'rgba(168,85,247,0.28)' : 'rgba(255,255,255,0.45)';
    ctx.beginPath(); ctx.ellipse(w * 0.5, h * 0.84, 72, 18, 0, 0, Math.PI * 2); ctx.fill();
    for (const [sx, sy, sr] of [[52, 34, 4], [252, 42, 3], [220, 108, 4], [76, 118, 2.5]]) {
      ctx.fillStyle = roleKey === 'attacker' ? 'rgba(251,146,60,0.75)' : 'rgba(255,255,255,0.85)';
      ctx.beginPath(); ctx.arc(sx, sy, sr, 0, Math.PI * 2); ctx.fill();
    }

    const scale = Math.max(0.95, Math.min(w / 180, h / 80));
    ctx.save();
    ctx.translate(w / 2, h * 0.8);
    ctx.scale(scale, scale);
    const rr = (x, y, rw, rh, rad) => {
      const r = Math.min(rad, rw / 2, rh / 2);
      ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + rw, y, x + rw, y + rh, r);
      ctx.arcTo(x + rw, y + rh, x, y + rh, r); ctx.arcTo(x, y + rh, x, y, r); ctx.arcTo(x, y, x + rw, y, r); ctx.closePath();
    };
    ctx.fillStyle = 'rgba(0,0,0,0.22)'; ctx.beginPath(); ctx.ellipse(0, 6, 15, 6, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#2b241d'; ctx.beginPath(); ctx.arc(-6, 3, 4.5, 0, Math.PI * 2); ctx.arc(6, 3, 4.5, 0, Math.PI * 2); ctx.fill();
    if (roleKey === 'researcher') {
      rr(-18, -22, 10, 18, 4); ctx.fillStyle = '#8b5e34'; ctx.fill(); ctx.strokeStyle = '#1e242b'; ctx.lineWidth = 1.6; ctx.stroke();
    }
    rr(-13, -24, 26, 26, 10); ctx.fillStyle = pal.body; ctx.fill(); ctx.strokeStyle = '#1e242b'; ctx.lineWidth = 2; ctx.stroke();
    ctx.beginPath(); ctx.arc(0, -34, 13.5, 0, Math.PI * 2); ctx.fillStyle = '#f6d5b0'; ctx.fill(); ctx.stroke();
    ctx.fillStyle = pal.hat;
    if (roleKey === 'researcher') {
      ctx.beginPath(); ctx.arc(0, -40, 14, Math.PI, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#4ade80'; ctx.beginPath(); ctx.ellipse(10, -49, 8, 3.5, -0.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    } else if (roleKey === 'analyst') {
      ctx.beginPath(); ctx.arc(0, -40, 13.5, Math.PI, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.fillRect(-17, -42, 34, 4);
    } else if (roleKey === 'editor') {
      ctx.beginPath(); ctx.ellipse(-2, -45, 15, 7, -0.22, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#fffbeb'; ctx.beginPath(); ctx.ellipse(12, -52, 9, 3, -0.7, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    } else if (roleKey === 'attacker') {
      ctx.beginPath(); ctx.moveTo(-14, -38); ctx.lineTo(0, -56); ctx.lineTo(14, -38); ctx.closePath(); ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#1e1b2e'; ctx.fillRect(-11, -33, 22, 7);
    } else {
      ctx.beginPath(); ctx.arc(0, -40, 13.5, Math.PI, Math.PI * 2); ctx.fill(); ctx.stroke();
    }
    ctx.fillStyle = '#1e242b';
    if (status !== 'active') {
      ctx.fillRect(-6, -34, 4, 1.8); ctx.fillRect(2, -34, 4, 1.8);
    } else {
      ctx.beginPath(); ctx.arc(-4.5, -34, 2, 0, Math.PI * 2); ctx.arc(4.5, -34, 2, 0, Math.PI * 2); ctx.fill();
    }
    if (roleKey === 'analyst') {
      ctx.strokeStyle = '#d97706'; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(-4.5, -34, 4.2, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.arc(4.5, -34, 4.2, 0, Math.PI * 2); ctx.stroke();
      ctx.fillStyle = '#fef3c7'; ctx.fillRect(10, -20, 8, 11);
      ctx.strokeStyle = '#78350f'; ctx.lineWidth = 1.3; ctx.strokeRect(10, -20, 8, 11);
    } else if (roleKey === 'editor') {
      ctx.strokeStyle = '#fffdf5'; ctx.lineWidth = 2.6;
      ctx.beginPath(); ctx.moveTo(11, -10); ctx.lineTo(20, -26); ctx.stroke();
    } else if (roleKey === 'researcher') {
      ctx.fillStyle = '#d97706'; ctx.fillRect(10, -18, 9, 4);
    }
    ctx.restore();
  }

  window.RelayMeshWorld = RelayMeshWorld;
  window.RelayMeshDrawPortrait = drawPortrait;
  window.RelayMeshRank = getAgentRank;
})();
