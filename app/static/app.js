const state = {
  view: 'chat', documents: [], labs: [], health: null, busy: false,
  selectedDocuments: new Set(), activeLab: null, labAcknowledged: false,
  labFilter: 'all'
};

const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const els = {
  sidebar: $('#sidebar'), mobileScrim: $('#mobileScrim'), pageEyebrow: $('#pageEyebrow'),
  pageTitle: $('#pageTitle'), pageSubtitle: $('#pageSubtitle'), statusDot: $('#statusDot'),
  statusText: $('#statusText'), modelText: $('#modelText'), systemMeter: $('#systemMeter'),
  navDocCount: $('#navDocCount'), navLabCount: $('#navLabCount'), contextCard: $('#contextCard'),
  chatView: $('#chatView'), libraryView: $('#libraryView'), labsView: $('#labsView'),
  labDetailView: $('#labDetailView'), chatScroll: $('#chatScroll'), chatEmpty: $('#chatEmpty'),
  messages: $('#messages'), labModeBanner: $('#labModeBanner'), labModeTitle: $('#labModeTitle'),
  questionInput: $('#questionInput'), sendButton: $('#sendButton'), chatForm: $('#chatForm'),
  modeHint: $('#modeHint'), contextButton: $('#contextButton'), contextButtonText: $('#contextButtonText'),
  contextPopover: $('#contextPopover'), contextDocumentList: $('#contextDocumentList'),
  fileInput: $('#fileInput'), dropzone: $('#dropzone'), uploadProgress: $('#uploadProgress'),
  uploadText: $('#uploadText'), documentGrid: $('#documentGrid'), libraryEmpty: $('#libraryEmpty'),
  libraryDocCount: $('#libraryDocCount'), libraryChunkCount: $('#libraryChunkCount'),
  labsGrid: $('#labsGrid'), labDetail: $('#labDetail'), sourceDrawer: $('#sourceDrawer'),
  sourceTitle: $('#sourceTitle'), sourceMeta: $('#sourceMeta'), sourceExcerpt: $('#sourceExcerpt'),
  envBadge: $('#envBadge'), loadSampleChat: $('#loadSampleChat'), loadSampleLibrary: $('#loadSampleLibrary'),
  toast: $('#toast')
};

function node(tag, className = '', text = '') {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== '') element.textContent = text;
  return element;
}

function getWorkspaceId() {
  const key = 'sentinel-workspace-id';
  try {
    let id = localStorage.getItem(key);
    if (!id) {
      id = (crypto?.randomUUID ? crypto.randomUUID() : `ws-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);
      localStorage.setItem(key, id);
    }
    return id;
  } catch (_) {
    return 'default';
  }
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set('X-Workspace-ID', getWorkspaceId());
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    if (response.status === 413) {
      throw new Error(`File exceeds the server upload limit (max ${state.health?.max_file_mb || 4} MB per file).`);
    }
    let detail = `Request failed (${response.status})`;
    try { const body = await response.json(); detail = body.detail || detail; } catch (_) {}
    if (Array.isArray(detail)) detail = detail.map(item => item.msg).join(', ');
    throw new Error(detail);
  }
  return response.json();
}

function showToast(message, error = false) {
  els.toast.textContent = message;
  els.toast.className = `toast show${error ? ' error' : ''}`;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => { els.toast.className = 'toast'; }, 3400);
}

const pageCopy = {
  chat: ['ANALYST', 'Ask Sentinel', 'Ground every answer in your material.'],
  library: ['KNOWLEDGE', 'Source library', 'Local documents, exact citations.'],
  labs: ['PRACTICE', 'Guided labs', 'Isolated scenarios with both sides explained.'],
  labDetail: ['GUIDED LAB', 'Lab workspace', 'Review scope, run, observe, defend, clean.']
};

function navigate(view) {
  state.view = view;
  $$('.view').forEach(item => item.classList.remove('active'));
  $(`#${view}View`)?.classList.add('active');
  $$('.nav-item').forEach(item => item.classList.toggle('active', item.dataset.view === view || (view === 'labDetail' && item.dataset.view === 'labs')));
  const copy = pageCopy[view];
  els.pageEyebrow.textContent = copy[0]; els.pageTitle.textContent = copy[1]; els.pageSubtitle.textContent = copy[2];
  els.sidebar.classList.remove('open'); els.mobileScrim.classList.remove('open');
  if (view === 'chat') setTimeout(() => els.questionInput.focus(), 50);
}

async function refreshHealth() {
  try {
    state.health = await api('/api/health');
    const provider = state.health.llm_provider || 'ollama';
    const isCloud = provider === 'groq' || provider === 'gemini' || provider === 'openai';
    const ready = Boolean(state.health.ollama);
    els.statusDot.classList.toggle('online', ready);
    els.systemMeter.classList.toggle('online', ready);
    if (ready) {
      els.statusText.textContent = isCloud ? 'Cloud AI ready' : 'Local models ready';
      els.modelText.textContent = state.health.chat_model;
      if (els.envBadge) els.envBadge.lastChild.textContent = isCloud ? ` Cloud · ${state.health.chat_model}` : ' Local workspace';
    } else {
      els.statusText.textContent = 'Retrieval mode ready';
      els.modelText.textContent = 'Evidence-only · TF-IDF';
      if (els.envBadge) els.envBadge.lastChild.textContent = ' Retrieval workspace';
    }
    els.navDocCount.textContent = state.health.document_count;
    els.navLabCount.textContent = state.health.lab_count;
    els.libraryChunkCount.textContent = state.health.chunk_count;
  } catch (error) {
    els.statusText.textContent = 'Service unavailable'; els.modelText.textContent = error.message;
  }
}

function fileExtension(filename) {
  const value = filename.split('.').pop() || 'doc';
  return value.length <= 5 ? value : 'doc';
}

function compactNumber(value) {
  return value > 999 ? `${(value / 1000).toFixed(value > 9999 ? 0 : 1)}k` : String(value);
}

async function loadDocuments() {
  try {
    state.documents = await api('/api/documents');
    const ids = new Set(state.documents.map(doc => doc.id));
    state.selectedDocuments.forEach(id => { if (!ids.has(id)) state.selectedDocuments.delete(id); });
    renderDocuments(); renderContextDocuments(); updateContext();
  } catch (error) { showToast(error.message, true); }
}

function renderDocuments() {
  els.navDocCount.textContent = state.documents.length;
  els.libraryDocCount.textContent = state.documents.length;
  els.libraryChunkCount.textContent = state.documents.reduce((sum, doc) => sum + doc.chunk_count, 0);
  els.libraryEmpty.classList.toggle('hidden', state.documents.length > 0);
  els.documentGrid.replaceChildren();
  state.documents.forEach(doc => {
    const card = node('article', 'document-card');
    const top = node('div', 'doc-top');
    const icon = node('div', 'file-icon', fileExtension(doc.filename));
    const remove = node('button', 'remove-doc', '×'); remove.type = 'button'; remove.title = 'Remove document';
    remove.addEventListener('click', async () => {
      if (!confirm(`Remove “${doc.filename}” from this local workspace?`)) return;
      try { await api(`/api/documents/${doc.id}`, { method: 'DELETE' }); await Promise.all([loadDocuments(), refreshHealth()]); showToast('Source removed'); }
      catch (error) { showToast(error.message, true); }
    });
    top.append(icon, remove);
    const title = node('h3', '', doc.filename); title.title = doc.filename;
    const info = node('p', '', `${compactNumber(doc.char_count)} characters · ${doc.chunk_count} chunks`);
    const indexed = node('div', 'doc-index'); indexed.append(node('i'), node('span', '', doc.embedding_count ? 'Semantic + lexical index' : 'Lexical index ready'));
    card.append(top, title, info, indexed); els.documentGrid.append(card);
  });
}

function renderContextDocuments() {
  els.contextDocumentList.replaceChildren();
  if (!state.documents.length) {
    els.contextDocumentList.append(node('div', 'context-doc', 'No indexed documents'));
    return;
  }
  state.documents.forEach(doc => {
    const label = node('label', 'context-doc');
    const input = node('input'); input.type = 'checkbox';
    input.checked = state.selectedDocuments.size === 0 || state.selectedDocuments.has(doc.id);
    input.addEventListener('change', () => {
      if (state.selectedDocuments.size === 0) state.documents.forEach(item => state.selectedDocuments.add(item.id));
      input.checked ? state.selectedDocuments.add(doc.id) : state.selectedDocuments.delete(doc.id);
      if (state.selectedDocuments.size === state.documents.length) state.selectedDocuments.clear();
      renderContextDocuments(); updateContext();
    });
    label.append(input, node('span', '', doc.filename)); els.contextDocumentList.append(label);
  });
}

async function uploadFiles(files) {
  if (!files?.length) return;
  const maxMb = state.health?.max_file_mb || 4;
  const maxBytes = maxMb * 1024 * 1024;
  const fileList = [...files];
  const oversized = fileList.filter(file => file.size > maxBytes);
  if (oversized.length) {
    showToast(`${oversized[0].name} exceeds the ${maxMb} MB limit`, true);
    els.fileInput.value = '';
    return;
  }

  els.uploadProgress.classList.remove('hidden');
  let indexed = 0;
  const failed = [];
  try {
    for (let i = 0; i < fileList.length; i += 1) {
      const file = fileList[i];
      els.uploadText.textContent = `Indexing ${i + 1}/${fileList.length}: ${file.name}…`;
      const form = new FormData();
      form.append('files', file);
      const result = await api('/api/documents', { method: 'POST', body: form });
      for (const item of result.items || []) {
        if (item.status === 'indexed') indexed += 1;
        else if (item.status === 'error') failed.push(item);
      }
    }
    els.uploadText.textContent = `${indexed} indexed${failed.length ? ` · ${failed.length} failed` : ''}`;
    if (failed.length) showToast(failed.map(item => `${item.filename}: ${item.message}`).join(' · '), true);
    else showToast(indexed ? 'Knowledge base updated' : 'Sources already indexed');
    await Promise.all([loadDocuments(), refreshHealth()]);
  } catch (error) {
    els.uploadText.textContent = 'Indexing failed';
    showToast(error.message, true);
  } finally {
    els.fileInput.value = '';
    setTimeout(() => els.uploadProgress.classList.add('hidden'), 4500);
  }
}

async function loadLabs() {
  try { state.labs = await api('/api/labs'); els.navLabCount.textContent = state.labs.length; renderLabs(); }
  catch (error) { showToast(error.message, true); }
}

function renderLabs() {
  els.labsGrid.replaceChildren();
  const labs = state.labs.filter(lab => state.labFilter === 'all' || lab.category === state.labFilter);
  if (!labs.length) { els.labsGrid.append(node('div', 'library-empty', 'No labs match this filter.')); return; }
  labs.forEach(lab => {
    const card = node('article', 'lab-card');
    const head = node('div', 'lab-card-head'); head.append(node('span', 'lab-category', lab.category), node('span', 'risk-chip', `${lab.risk} scope`));
    const title = node('h3', '', lab.title); const summary = node('p', '', lab.summary);
    const tags = node('div', 'lab-tags');
    [...lab.mitre, lab.difficulty, lab.mode].forEach(item => tags.append(node('span', '', item)));
    const footer = node('div', 'lab-footer');
    const stats = node('div', 'lab-stats'); stats.append(node('span', '', `${lab.duration_minutes} min`), node('span', '', `${lab.step_count} steps`));
    const open = node('button', 'lab-open', 'Open lab →'); open.addEventListener('click', () => openLab(lab.id));
    footer.append(stats, open); card.append(head, title, summary, tags, footer); els.labsGrid.append(card);
  });
}

async function openLab(labId) {
  try {
    const lab = await api(`/api/labs/${labId}`);
    renderLabDetail(lab); navigate('labDetail');
  } catch (error) { showToast(error.message, true); }
}

function savedProgress(labId) {
  try { return new Set(JSON.parse(localStorage.getItem(`sentinel-progress:${labId}`) || '[]')); }
  catch (_) { return new Set(); }
}

function saveProgress(labId, progress) {
  localStorage.setItem(`sentinel-progress:${labId}`, JSON.stringify([...progress]));
}

function renderLabDetail(lab) {
  els.labDetail.replaceChildren();
  const progress = savedProgress(lab.id);
  const back = node('button', 'back-button', '← Back to lab catalog'); back.addEventListener('click', () => navigate('labs'));
  const hero = node('section', 'lab-detail-hero');
  const top = node('div', 'lab-detail-top'); [lab.category, lab.difficulty, lab.mitre.join(' · ')].forEach(item => top.append(node('span', '', item)));
  hero.append(top, node('h2', '', lab.title), node('p', '', lab.summary));
  const metrics = node('div', 'detail-metrics');
  [[lab.duration_minutes, 'minutes'], [lab.steps.length, 'guided steps'], [lab.scope.data_classification, 'lab data'], [lab.risk, 'risk level']].forEach(([value, label]) => {
    const item = node('div'); item.append(node('strong', '', value), node('span', '', label)); metrics.append(item);
  }); hero.append(metrics);

  const scope = node('section', 'scope-panel'); scope.append(node('span', '', '◇'));
  const scopeCopy = node('div'); scopeCopy.append(node('strong', '', `Allowed: ${lab.scope.allowed_targets.join(', ')}`), node('small', '', `${lab.scope.environment} · no external target substitution`));
  const scopeLabel = node('label'); const check = node('input'); check.type = 'checkbox';
  check.checked = state.activeLab?.id === lab.id && state.labAcknowledged;
  scopeLabel.append(check, node('span', '', 'I will keep every command inside this lab'));
  scope.append(scopeCopy, scopeLabel);

  const topologyPanel = node('section', 'topology-panel'); topologyPanel.append(node('div', 'panel-title', 'Lab topology'));
  const topology = node('div', 'topology');
  lab.topology.forEach((item, index) => {
    const box = node('div', 'topology-node'); box.append(node('i', '', item.kind === 'operator' ? '◎' : item.kind === 'telemetry' ? '▤' : item.kind === 'detector' ? '⌁' : '□'), node('strong', '', item.label)); topology.append(box);
    if (index < lab.topology.length - 1) topology.append(node('span', 'topology-arrow', '→'));
  }); topologyPanel.append(topology);

  const objectivePanel = node('section', 'objectives-panel'); objectivePanel.append(node('div', 'panel-title', 'Learning objectives'));
  const objectiveGrid = node('div', 'objective-grid'); lab.learning_objectives.forEach(text => { const item = node('div', 'objective'); item.append(node('span', '', '✓'), node('div', '', text)); objectiveGrid.append(item); }); objectivePanel.append(objectiveGrid);

  const heading = node('div', 'steps-heading'); const headingText = node('div'); headingText.append(node('span', 'micro-label', 'RUNBOOK'), node('h3', '', 'Guided scenario'));
  const progressLabel = node('span', '', `${progress.size}/${lab.steps.length} complete`); heading.append(headingText, progressLabel);
  const stepsContainer = node('div');

  const renderSteps = () => {
    stepsContainer.replaceChildren(); progressLabel.textContent = `${progress.size}/${lab.steps.length} complete`;
    lab.steps.forEach((step, index) => {
      const row = node('article', `lab-step${progress.has(step.id) ? ' done' : ''}`);
      const rail = node('div', 'step-rail'); rail.append(node('span', 'step-number', progress.has(step.id) ? '✓' : String(index + 1).padStart(2, '0')));
      const card = node('div', 'step-card');
      const summary = node('button', 'step-summary'); summary.type = 'button';
      summary.append(node('span', `phase-chip ${step.phase}`, step.phase), node('strong', '', step.title), node('span', '', index === 0 ? '−' : '+'));
      const content = node('div', `step-content${index === 0 ? '' : ' hidden'}`); content.append(node('p', '', step.description));
      if (step.commands.length) {
        if (check.checked) step.commands.forEach(command => content.append(commandBlock(command)));
        else {
          const locked = node('div', 'expected'); locked.append(node('strong', '', 'Scope acknowledgement required'), node('div', '', 'Confirm the fixed local target above to reveal reviewed commands.')); content.append(locked);
        }
      }
      if (step.expected.length) {
        const expected = node('div', 'expected'); expected.append(node('strong', '', 'Expected observations'));
        const list = node('ul'); step.expected.forEach(item => list.append(node('li', '', item))); expected.append(list); content.append(expected);
      }
      if (step.safety_note) content.append(node('div', 'safety-note', `Safety note · ${step.safety_note}`));
      const actions = node('div', 'step-actions'); const ask = node('button', '', 'Ask Sentinel about this step');
      ask.addEventListener('click', () => {
        if (!check.checked) { showToast('Acknowledge the lab scope first', true); return; }
        state.activeLab = lab; state.labAcknowledged = true; updateContext(); navigate('chat');
        els.questionInput.value = `Explain the “${step.title}” step, what each command does, what I should observe, and how it connects to defense.`; resizeQuestion(); els.questionInput.focus();
      });
      const done = node('button', '', progress.has(step.id) ? 'Mark incomplete' : 'Mark complete');
      done.addEventListener('click', () => { progress.has(step.id) ? progress.delete(step.id) : progress.add(step.id); saveProgress(lab.id, progress); renderSteps(); });
      actions.append(ask, done); content.append(actions);
      summary.addEventListener('click', () => { content.classList.toggle('hidden'); summary.lastChild.textContent = content.classList.contains('hidden') ? '+' : '−'; });
      card.append(summary, content); row.append(rail, card); stepsContainer.append(row);
    });
  };

  check.addEventListener('change', () => {
    if (check.checked) { state.activeLab = lab; state.labAcknowledged = true; showToast('Lab scope acknowledged · guided commands unlocked'); }
    else if (state.activeLab?.id === lab.id) { state.activeLab = null; state.labAcknowledged = false; }
    updateContext(); renderSteps();
  });
  renderSteps();

  const takeaways = node('section', 'takeaways'); takeaways.append(node('h3', '', 'Defensive takeaways'));
  const takeList = node('ul'); lab.defensive_takeaways.forEach(item => takeList.append(node('li', '', item))); takeaways.append(takeList);
  els.labDetail.append(back, hero, scope, topologyPanel, objectivePanel, heading, stepsContainer, takeaways);
}

function commandBlock(command) {
  const block = node('div', 'command-block'); const head = node('div', 'command-head');
  head.append(node('span', '', `${command.shell} · ${command.label}`));
  const copy = node('button', '', 'Copy command'); copy.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(command.command); copy.textContent = 'Copied'; setTimeout(() => copy.textContent = 'Copy command', 1500); }
    catch (_) { showToast('Clipboard access unavailable', true); }
  }); head.append(copy);
  block.append(head, node('pre', '', command.command), node('p', '', command.explanation)); return block;
}

function updateContext() {
  els.contextCard.replaceChildren();
  const icon = node('span', 'context-icon', state.activeLab ? 'L' : 'D');
  const copy = node('div'); copy.append(node('strong', '', state.activeLab ? state.activeLab.title : 'Defensive analysis'), node('small', '', state.activeLab ? 'Reviewed local lab' : state.selectedDocuments.size ? `${state.selectedDocuments.size} selected sources` : 'All indexed sources'));
  els.contextCard.append(icon, copy);
  els.labModeBanner.classList.toggle('hidden', !state.activeLab);
  if (state.activeLab) els.labModeTitle.textContent = state.activeLab.title;
  els.modeHint.textContent = state.activeLab ? 'Reviewed lab scope active' : 'Defensive policy active';
  els.contextButtonText.textContent = state.selectedDocuments.size ? `${state.selectedDocuments.size} sources` : 'All sources';
}

function appendFormattedInline(parent, text, citationMap) {
  const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`|\[S\d+\])/g;
  let lastIndex = 0;
  let match;
  while ((match = tokenRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parent.append(document.createTextNode(text.slice(lastIndex, match.index)));
    }
    const token = match[0];
    if (token.startsWith('**') && token.endsWith('**')) {
      parent.append(node('strong', '', token.slice(2, -2)));
    } else if (token.startsWith('`') && token.endsWith('`')) {
      parent.append(node('code', '', token.slice(1, -1)));
    } else if (token.startsWith('[S') && token.endsWith(']')) {
      const sourceId = token.slice(1, -1);
      const cite = citationMap.get(sourceId);
      if (cite) {
        const btn = node('button', 'inline-cite', token);
        btn.type = 'button';
        btn.title = `${cite.filename}${cite.section ? ` · ${cite.section}` : ''}`;
        btn.addEventListener('click', () => openSource(cite));
        parent.append(btn);
      } else {
        parent.append(node('span', 'inline-cite', token));
      }
    }
    lastIndex = tokenRegex.lastIndex;
  }
  if (lastIndex < text.length) {
    parent.append(document.createTextNode(text.slice(lastIndex)));
  }
}

function renderAnswer(text, citations = []) {
  const citationMap = new Map((citations || []).map(item => [item.source_id, item]));
  const fragment = document.createDocumentFragment();
  const lines = text.split('\n');
  let list = null;
  let listTag = null;
  let code = null;
  let codeLines = [];

  const flushCode = () => {
    if (code) {
      const content = codeLines.join('\n');
      const wrap = node('div', 'code-wrap');
      const pre = node('pre', '', content);
      const copy = node('button', 'code-copy', 'Copy');
      copy.type = 'button';
      copy.addEventListener('click', () => {
        navigator.clipboard.writeText(content)
          .then(() => { copy.textContent = 'Copied'; setTimeout(() => { copy.textContent = 'Copy'; }, 1500); })
          .catch(() => showToast('Clipboard unavailable', true));
      });
      wrap.append(copy, pre);
      fragment.append(wrap);
      code = null;
      codeLines = [];
    }
  };
  const flushList = () => { if (list) { fragment.append(list); list = null; listTag = null; } };

  lines.forEach(line => {
    if (line.trim().startsWith('```')) {
      if (code) flushCode();
      else { flushList(); code = true; }
      return;
    }
    if (code) { codeLines.push(line); return; }
    const heading = line.match(/^#{1,3}\s+(.+)/);
    if (heading) {
      flushList();
      const h3 = node('h3');
      appendFormattedInline(h3, heading[1], citationMap);
      fragment.append(h3);
      return;
    }
    const bullet = line.match(/^\s*[•*-]\s+(.+)/);
    if (bullet) {
      if (listTag !== 'ul') { flushList(); list = node('ul'); listTag = 'ul'; }
      const li = node('li');
      appendFormattedInline(li, bullet[1], citationMap);
      list.append(li);
      return;
    }
    const numbered = line.match(/^\s*\d+\.\s+(.+)/);
    if (numbered) {
      if (listTag !== 'ol') { flushList(); list = node('ol'); listTag = 'ol'; }
      const li = node('li');
      appendFormattedInline(li, numbered[1], citationMap);
      list.append(li);
      return;
    }
    flushList();
    if (line.trim()) {
      const p = node('p');
      appendFormattedInline(p, line, citationMap);
      fragment.append(p);
    }
  });
  flushList();
  flushCode();
  return fragment;
}

function addMessage(role, text, payload = null) {
  els.chatEmpty.classList.add('hidden');
  const article = node('article', `message ${role}${payload?.safety === 'blocked' ? ' blocked' : ''}`);
  article.append(node('div', 'avatar', role === 'user' ? 'YOU' : 'SR'));
  const body = node('div', 'message-body'); const head = node('div', 'message-head');
  head.append(node('strong', '', role === 'user' ? 'Your question' : payload?.mode === 'education_lab' ? 'Sentinel · lab guide' : 'Sentinel analysis'));
  if (role === 'assistant') {
    const copy = node('button', 'copy-answer', 'Copy');
    copy.type = 'button';
    copy.addEventListener('click', () => {
      navigator.clipboard.writeText(text)
        .then(() => showToast('Answer copied'))
        .catch(() => showToast('Clipboard unavailable', true));
    });
    head.append(copy);
  }
  const answer = node('div', 'answer');
  role === 'assistant' ? answer.append(renderAnswer(text, payload?.citations)) : answer.textContent = text;
  body.append(head, answer);
  if (payload?.citations?.length) {
    const row = node('div', 'citation-row'); payload.citations.forEach(citation => {
      const location = citation.page ? ` · p${citation.page}` : citation.section ? ` · ${citation.section}` : '';
      const button = node('button', 'citation-pill', `[${citation.source_id}] ${citation.filename}${location}`);
      button.addEventListener('click', () => openSource(citation)); row.append(button);
    }); body.append(row);
  }
  if (payload) { const meta = node('div', 'message-meta'); [payload.model, payload.retrieval_mode, `${payload.latency_ms} ms`].forEach(value => meta.append(node('span', '', value))); body.append(meta); }
  article.append(body); els.messages.append(article); els.chatScroll.scrollTo({ top: els.chatScroll.scrollHeight, behavior: 'smooth' });
  return article;
}

function addThinking() {
  els.chatEmpty.classList.add('hidden'); const article = node('article', 'message assistant');
  article.append(node('div', 'avatar', 'SR')); const body = node('div', 'message-body'); const head = node('div', 'message-head'); head.append(node('strong', '', 'Retrieving evidence'));
  const dots = node('div', 'thinking'); dots.append(node('i'), node('i'), node('i')); body.append(head, dots); article.append(body); els.messages.append(article); els.chatScroll.scrollTop = els.chatScroll.scrollHeight; return article;
}

async function sendQuestion(question) {
  if (state.busy || !question.trim()) return;
  state.busy = true; els.sendButton.disabled = true; addMessage('user', question.trim()); els.questionInput.value = ''; resizeQuestion();
  const thinking = addThinking();
  const body = {
    question: question.trim(),
    document_ids: state.selectedDocuments.size ? [...state.selectedDocuments] : null,
    mode: state.activeLab ? 'education_lab' : 'defensive',
    lab_id: state.activeLab?.id || null,
    scope_acknowledged: Boolean(state.activeLab && state.labAcknowledged)
  };
  try { const response = await api('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); thinking.remove(); addMessage('assistant', response.answer, response); }
  catch (error) { thinking.remove(); addMessage('assistant', `I couldn't complete the analysis: ${error.message}`); showToast(error.message, true); }
  finally { state.busy = false; els.sendButton.disabled = false; els.questionInput.focus(); }
}

function openSource(citation) {
  els.sourceTitle.textContent = citation.filename; els.sourceMeta.replaceChildren();
  [citation.source_id, citation.page ? `Page ${citation.page}` : citation.section, `Relevance ${citation.score.toFixed(3)}`].filter(Boolean).forEach(value => els.sourceMeta.append(node('span', '', value)));
  els.sourceExcerpt.textContent = citation.excerpt; els.sourceDrawer.classList.add('open');
}

function newConversation() {
  els.messages.replaceChildren(); els.chatEmpty.classList.remove('hidden'); els.labModeBanner.classList.toggle('hidden', !state.activeLab); navigate('chat');
}

function resizeQuestion() { els.questionInput.style.height = 'auto'; els.questionInput.style.height = `${Math.min(els.questionInput.scrollHeight, 140)}px`; }

async function loadSampleAdvisory(button) {
  if (button) button.disabled = true;
  try {
    const result = await api('/api/documents/sample', { method: 'POST' });
    const item = result.items?.[0];
    await Promise.all([loadDocuments(), refreshHealth()]);
    if (item?.status === 'indexed') showToast('Sample advisory indexed · try a starter prompt!');
    else showToast('Sample advisory already in your library');
    els.questionInput.focus();
  } catch (error) {
    showToast(error.message, true);
  } finally {
    if (button) button.disabled = false;
  }
}

$$('.nav-item').forEach(button => button.addEventListener('click', () => navigate(button.dataset.view)));
$$('[data-open-view]').forEach(button => button.addEventListener('click', () => navigate(button.dataset.openView)));
$$('.starter').forEach(button => button.addEventListener('click', () => {
  els.questionInput.value = button.dataset.prompt;
  resizeQuestion();
  els.questionInput.focus();
  if (!state.activeLab && state.documents.length === 0) {
    showToast('Tip: Load the sample advisory or upload a file first so Sentinel has evidence to cite.');
  }
}));
els.loadSampleChat?.addEventListener('click', () => loadSampleAdvisory(els.loadSampleChat));
els.loadSampleLibrary?.addEventListener('click', () => loadSampleAdvisory(els.loadSampleLibrary));
$$('.filter').forEach(button => button.addEventListener('click', () => { $$('.filter').forEach(item => item.classList.remove('active')); button.classList.add('active'); state.labFilter = button.dataset.filter; renderLabs(); }));
$('#menuButton').addEventListener('click', () => { els.sidebar.classList.add('open'); els.mobileScrim.classList.add('open'); });
els.mobileScrim.addEventListener('click', () => { els.sidebar.classList.remove('open'); els.mobileScrim.classList.remove('open'); });
$('#newChatButton').addEventListener('click', newConversation);
$('#helpButton').addEventListener('click', () => $('#guideModal').classList.remove('hidden'));
$$('[data-close-modal]').forEach(button => button.addEventListener('click', () => $(`#${button.dataset.closeModal}`).classList.add('hidden')));
$('#guideModal').addEventListener('click', event => { if (event.target.id === 'guideModal') event.currentTarget.classList.add('hidden'); });
$('#browseButton').addEventListener('click', () => els.fileInput.click()); els.fileInput.addEventListener('change', event => uploadFiles(event.target.files));
['dragenter','dragover'].forEach(name => els.dropzone.addEventListener(name, event => { event.preventDefault(); els.dropzone.classList.add('dragging'); }));
['dragleave','drop'].forEach(name => els.dropzone.addEventListener(name, event => { event.preventDefault(); els.dropzone.classList.remove('dragging'); }));
els.dropzone.addEventListener('drop', event => uploadFiles(event.dataTransfer.files));
els.contextButton.addEventListener('click', () => els.contextPopover.classList.toggle('hidden'));
$('#selectAllDocs').addEventListener('click', () => { state.selectedDocuments.clear(); renderContextDocuments(); updateContext(); els.contextPopover.classList.add('hidden'); });
document.addEventListener('click', event => { if (!els.contextPopover.contains(event.target) && !els.contextButton.contains(event.target)) els.contextPopover.classList.add('hidden'); });
$('#exitLabMode').addEventListener('click', () => { state.activeLab = null; state.labAcknowledged = false; updateContext(); showToast('Returned to defensive analysis'); });
$('#closeSource').addEventListener('click', () => els.sourceDrawer.classList.remove('open'));
els.questionInput.addEventListener('input', resizeQuestion);
els.questionInput.addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); els.chatForm.requestSubmit(); } });
els.chatForm.addEventListener('submit', event => { event.preventDefault(); sendQuestion(els.questionInput.value); });
document.addEventListener('keydown', event => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); navigate('chat'); els.questionInput.focus(); }
  if (event.key === 'Escape') { els.sourceDrawer.classList.remove('open'); els.contextPopover.classList.add('hidden'); $('#guideModal').classList.add('hidden'); }
});

Promise.all([refreshHealth(), loadDocuments(), loadLabs()]);
setInterval(refreshHealth, 30000);
