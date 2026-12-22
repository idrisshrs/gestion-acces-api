'use strict';

const ROLES = {
  employee: ['Employé', "Demandez un droit, puis passez sur Manager pour y répondre."],
  manager: ['Manager', "Approuvez ou refusez les demandes. Essayez aussi de valider votre propre demande, ou un droit sensible : l'API refuse."],
  admin: ['Administrateur', 'Seul rôle qui valide un droit sensible et retire un accès.'],
  auditor: ['Auditeur', "Lit le journal et vérifie qu'aucune ligne n'a été modifiée. Ne peut rien approuver."],
};
const STATUS = { pending: ['En attente', 'wait'], approved: ['Approuvée', 'ok'], rejected: ['Refusée', 'no'] };
const $ = (id) => document.getElementById(id);
const tokens = {};
let role = 'employee';
let lastRefresh = 0;

function el(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function say(text, kind = '') {
  $('message').textContent = text;
  $('message').className = `message ${kind}`;
}

async function requestToken(name) {
  const response = await fetch('/auth/token', { method: 'POST', body: new URLSearchParams({ username: name, password: 'demo' }) });
  if (!response.ok) throw new Error("La connexion a échoué, réessayez dans un instant.");
  return (await response.json()).access_token;
}

// Une promesse par rôle : plusieurs appels lancés ensemble partagent la même connexion.
function login(name) {
  return requestToken(name).catch((error) => { delete tokens[name]; throw error; });
}

async function api(method, path, body, as = role, retry = true) {
  tokens[as] ??= login(as);
  const headers = { Authorization: `Bearer ${await tokens[as]}` };
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  if (response.status === 401 && retry) {
    delete tokens[as];
    return api(method, path, body, as, false);
  }
  if (method !== 'GET' || path === '/audit/verify') {
    const line = el('li');
    line.append(el('code', `${method} ${path} `), el('code', String(response.status), response.ok ? 'ok' : 'no'));
    $('calls').querySelector('.empty')?.remove();
    $('calls').prepend(line);
  }
  const data = response.status === 204 ? null : await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Requête refusée');
  return data;
}

async function act(call, success) {
  document.querySelectorAll('main button').forEach((b) => { b.disabled = true; });
  try {
    const result = await call();
    say(typeof success === 'function' ? success(result) : success, 'ok');
  } catch (error) {
    say(error.message, 'no');
  }
  await refresh();
}

function button(text, onClick, main = false) {
  const node = el('button', text, main ? 'main' : '');
  node.type = 'button';
  node.addEventListener('click', onClick);
  return node;
}

function fill(id, items, render, empty) {
  $(id).replaceChildren(...(items.length ? items.map(render) : [el('li', empty, 'empty')]));
}

function item(title, detail, actions = []) {
  const node = el('li', title);
  node.append(el('small', detail));
  if (actions.length) {
    const row = el('div', '', 'actions');
    row.append(...actions);
    node.append(row);
  }
  return node;
}

function renderRequest(r) {
  const canDecide = r.status === 'pending' && ['manager', 'admin'].includes(role);
  const decide = (decision, done) => () => act(() => api('POST', `/requests/${r.id}/decision`, { decision }), done);
  const by = r.decided_by ? ` par ${ROLES[r.decided_by.username][0]}` : '';
  const node = item(r.entitlement.name, `Demandé par ${ROLES[r.user.username][0]}`, canDecide
    ? [button('Approuver', decide('approved', 'Accès accordé.'), true), button('Refuser', decide('rejected', 'Demande refusée.'))] : []);
  const [label, kind] = STATUS[r.status];
  node.querySelector('small').append(' · ', el('span', label + by, kind));
  return node;
}

async function refresh() {
  // Si l'on change de rôle pendant le chargement, seule la dernière réponse s'affiche.
  const turn = ++lastRefresh;
  try {
    const seesLog = ['auditor', 'admin'].includes(role);
    const [rights, requests, grants, log] = await Promise.all([
      api('GET', '/entitlements'), api('GET', '/requests'), api('GET', '/grants'), seesLog ? api('GET', '/audit') : [],
    ]);
    if (turn !== lastRefresh) return;
    $('rights-section').hidden = !['employee', 'manager'].includes(role);
    $('audit-section').hidden = !seesLog;
    fill('rights', rights, (r) => item(r.name, r.description + (r.sensitive ? ' · Sensible' : ''), [
      button('Demander', () => act(() => api('POST', '/requests', { entitlement_id: r.id, reason: 'Essai depuis la page de démonstration' }), 'Demande envoyée. Changez de rôle pour y répondre.')),
    ]), 'Aucun droit.');
    fill('requests', requests, renderRequest, 'Aucune demande pour le moment.');
    fill('grants', grants, (g) => item(g.entitlement.name, ROLES[g.user.username][0], role === 'admin'
      ? [button('Retirer', () => act(() => api('DELETE', `/grants/${g.id}`), 'Accès retiré.'))] : []), 'Aucun accès actif.');
    fill('audit', log, (e) => {
      const line = el('li', `${e.at.slice(11, 19)} · ${ROLES[e.actor]?.[0] ?? e.actor} · `);
      line.append(el('code', e.action), ' ', el('span', e.allowed ? 'autorisé' : 'refusé', e.allowed ? 'ok' : 'no'));
      if (!e.target.startsWith('/')) line.append(el('small', e.target));
      return line;
    }, 'Journal vide.');
  } catch (error) {
    if (turn !== lastRefresh) return;
    say(error.message, 'no');
  }
  $('hint').textContent = ROLES[role][1];
  document.querySelectorAll('main button').forEach((b) => { b.disabled = false; });
  document.querySelectorAll('#roles button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.role === role)));
}

async function restart(onlyIfIdle) {
  await fetch(`/demo/reset?only_if_idle=${onlyIfIdle}`, { method: 'POST' });
  Object.keys(tokens).forEach((name) => delete tokens[name]);
  role = 'employee';
  fill('calls', [], null, "Vos actions s'afficheront ici.");
  say('');
  await refresh();
}

for (const [name, [label]] of Object.entries(ROLES)) {
  const node = button(label, () => { role = name; say(''); refresh(); });
  node.dataset.role = name;
  $('roles').append(node);
}
$('reset').addEventListener('click', () => restart(false));
$('verify').addEventListener('click', () => act(() => api('GET', '/audit/verify'), (r) => {
  if (!r.valid) throw new Error(`Journal modifié à la ligne ${r.broken_at}.`);
  return `Journal intact : ${r.entries} lignes vérifiées.`;
}));
restart(true);
