'use strict';

const $ = (id) => document.getElementById(id);
const PERSON = '<path d="M12 12a4.500 4.500 0 1 0 0-9 4.500 4.500 0 0 0 0 9Zm0 2.200c-4.600 0-8.500 2.300-8.500 5.300V21h17v-1.500c0-3-3.900-5.300-8.500-5.300Z"/>';
const ROLES = {
  employee: ['Vous êtes', "l'employé"],
  manager: ['Vous êtes', 'le manager'],
  auditor: ['Vous êtes', "l'auditeur"],
};
const NAMES = { employee: "L'employé", manager: 'Le manager', auditor: "L'auditeur", admin: "L'administrateur" };
const LOCK = '<path d="M7 10V7.500a5 5 0 0 1 10 0V10h1.500v11h-13V10H7Zm2 0h6V7.500a3 3 0 0 0-6 0V10Z"/>';
const OPEN = '<path d="M9 10h9.500v11h-13V10H7V7.500a5 5 0 0 1 9.600-2l-1.850.8A3 3 0 0 0 9 7.500V10Z"/>';

const tokens = {};
let doors = [];
let state = {};

function svg(path) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  node.setAttribute('viewBox', '0 0 24 24');
  node.setAttribute('fill', 'currentColor');
  node.setAttribute('aria-hidden', 'true');
  node.innerHTML = path;
  return node;
}

function el(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

async function token(role) {
  if (!tokens[role]) {
    const response = await fetch('/auth/token', { method: 'POST', body: new URLSearchParams({ username: role, password: 'demo' }) });
    if (!response.ok) throw new Error('Le serveur ne répond pas. Réessayez dans un instant.');
    tokens[role] = (await response.json()).access_token;
  }
  return tokens[role];
}

/** Appelle le serveur au nom d'un rôle. Un refus n'est pas une erreur ici : c'est ce que la démonstration montre. */
async function call(role, method, path, body) {
  const headers = { Authorization: `Bearer ${await token(role)}` };
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  const data = await response.json();
  const meaning = { 200: 'accepté', 201: 'enregistré', 403: 'refusé', 409: 'déjà fait' }[response.status] ?? 'erreur';
  $('call').textContent = `${method} ${path} → ${response.status}, ${meaning}`;
  $('call').className = response.ok ? 'ok' : 'no';
  return { ok: response.ok, data };
}

function drawBadge() {
  const open = doors.filter((d) => state[d.id] === 'open').length;
  $('badge-state').textContent = open ? `${open} accès` : 'Aucun accès';
  $('doors').replaceChildren(...doors.map((door) => {
    const item = el('li', '', state[door.id] ?? '');
    const label = el('div', door.name.split(',')[0]);
    label.append(el('small', { open: 'Ouvert', wait: 'Demande en attente' }[state[door.id]] ?? 'Fermé'));
    item.append(svg(state[door.id] === 'open' ? OPEN : LOCK), label);
    return item;
  }));
}

function show(step, { role, title, text, result, kind, log, actions }) {
  $('progress').replaceChildren(...[1, 2, 3, 4].map((n) => {
    const item = el('li', `Étape ${n}`, n <= step ? 'done' : '');
    if (n === step) item.setAttribute('aria-current', 'step');
    return item;
  }));
  const [start, name] = ROLES[role];
  const who = el('span', `${start} `);
  who.append(el('b', name));
  $('who').replaceChildren(svg(PERSON), who);
  $('title').textContent = title;
  $('text').textContent = text;
  $('result').hidden = !result;
  $('result').textContent = result ?? '';
  $('result').className = `result ${kind ?? 'ok'}`;
  $('log').hidden = !log;
  $('log').replaceChildren(...(log ?? []));
  $('actions').replaceChildren(...actions.map(([label, action], i) => {
    if (typeof action === 'string') return Object.assign(el('a', label, 'button'), { href: action });
    const button = el('button', label, i ? '' : 'main');
    button.type = 'button';
    button.addEventListener('click', () => run(action));
    return button;
  }));
  const story = document.querySelector('.story');
  story.classList.remove('turn');
  void story.offsetWidth; // relance l'animation
  story.classList.add('turn');
}

async function run(action) {
  document.querySelectorAll('.actions button').forEach((b) => { b.disabled = true; });
  try {
    await action();
  } catch (error) {
    $('result').hidden = false;
    $('result').className = 'result no';
    $('result').textContent = error.message;
    document.querySelectorAll('.actions button').forEach((b) => { b.disabled = false; });
  }
  drawBadge();
}

function ask() {
  show(1, {
    role: 'employee',
    title: 'Vous avez besoin de la comptabilité.',
    text: "La porte est fermée. Vous ne pouvez pas l'ouvrir vous-même : il faut en faire la demande.",
    actions: [["Demander l'accès", async () => {
      const { ok, data } = await call('employee', 'POST', '/requests', { entitlement_id: doors[0].id, reason: 'Clôture du mois' });
      if (!ok) throw new Error(data.detail);
      state[doors[0].id] = 'wait';
      answer(data.id);
    }]],
  });
}

function answer(requestId) {
  const decide = (decision) => async () => {
    const { ok, data } = await call('manager', 'POST', `/requests/${requestId}/decision`, { decision });
    if (!ok) throw new Error(data.detail);
    state[doors[0].id] = decision === 'approved' ? 'open' : '';
    cheat(decision === 'approved');
  };
  show(2, {
    role: 'manager',
    title: "L'employé demande la comptabilité.",
    text: 'Motif : clôture du mois. Le serveur sait que vous êtes manager, vous avez le droit de répondre.',
    actions: [['Accepter', decide('approved')], ['Refuser', decide('rejected')]],
  });
}

function cheat(accepted) {
  show(3, {
    role: 'manager',
    title: "Et si vous vous donniez un accès à vous-même ?",
    text: "Vous êtes manager, vous pouvez valider des demandes. Essayez de valider la vôtre.",
    result: accepted ? "Accepté. Regardez le badge de l'employé : la porte est ouverte." : "Refusé. Le badge de l'employé n'a pas changé.",
    kind: accepted ? 'ok' : 'no',
    actions: [['Valider ma propre demande', async () => {
      const mine = await call('manager', 'POST', '/requests', { entitlement_id: doors[1].id, reason: 'Pour moi-même' });
      if (!mine.ok) throw new Error(mine.data.detail);
      const { ok, data } = await call('manager', 'POST', `/requests/${mine.data.id}/decision`, { decision: 'approved' });
      await journal(ok ? 'Accepté.' : `Le serveur refuse : « ${data.detail} ».`);
    }]],
  });
}

function sentence(entry) {
  const target = entry.target.split(' pour ')[0].split(',')[0].toLowerCase();
  return {
    'request.create': `${NAMES[entry.actor]} demande l'accès : ${target}`,
    'request.approved': `${NAMES[entry.actor]} accepte : ${target}`,
    'request.rejected': `${NAMES[entry.actor]} refuse : ${target}`,
    'request.decide': `${NAMES[entry.actor]} essaie de valider sa propre demande : bloqué`,
  }[entry.action];
}

async function journal(refusal) {
  const { data } = await call('auditor', 'GET', '/audit');
  const log = data.filter(sentence).reverse().map((entry) => {
    const item = el('li');
    const time = el('time', new Date(entry.at).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    item.append(time, el('span', sentence(entry), entry.allowed ? '' : 'no'));
    return item;
  });
  const last = (result, kind, actions) => show(4, {
    role: 'auditor',
    title: 'Que s\'est-il passé ?',
    text: 'Tout est écrit, même la tentative bloquée. Reste à savoir si quelqu\'un a modifié ce journal.',
    log,
    result,
    kind,
    actions,
  });
  last(refusal, 'no', [['Vérifier le journal', async () => {
    const check = (await call('auditor', 'GET', '/audit/verify')).data;
    last(
      check.valid ? `Journal intact : ${check.entries} lignes contrôlées une par une, connexions comprises.` : `Ligne ${check.broken_at} modifiée.`,
      check.valid ? 'ok' : 'no',
      [['Recommencer', start], ['Voir le code', 'https://github.com/idrisshrs/gestion-acces-api']],
    );
  }]]);
}

async function start() {
  Object.keys(tokens).forEach((role) => delete tokens[role]);
  state = {};
  await fetch('/demo/reset', { method: 'POST' });
  doors = (await call('employee', 'GET', '/entitlements')).data;
  $('call').textContent = 'En attente de votre action';
  $('call').className = '';
  ask();
}

run(start);
