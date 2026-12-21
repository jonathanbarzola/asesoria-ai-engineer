import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const staticFile = name => readFileSync(new URL(`../../src/asesoria/static/${name}`, import.meta.url), 'utf8');
const apple = '¿Qué riesgos menciona Apple en su último reporte anual?';
const comparison = 'Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos?';
const bearer = 'fixture-only';
const session = '/sessions/session%3F%23';
const feedback = `${session}/interactions/turn%3F%23/feedback`;

// Only browser primitives the script uses; exercise the shipped script through
// form and button events rather than exporting application internals.
class Element {
  constructor(tag = '') {
    this.tag = tag;
    this.children = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.value = '';
  }
  get textContent() { return (this.text ?? '') + this.children.map(child => child.textContent).join(''); }
  set textContent(value) { this.text = String(value); this.children = []; }
  set innerHTML(_) { assert.fail('The chat must never interpret strings as markup'); }
  append(...children) { this.children.push(...children); }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name); }
  addEventListener(event, callback) { this.listeners.set(event, callback); }
  focus() { this.focused = true; }
  fire(event) {
    if (this.disabled) return;
    let prevented = false;
    const result = this.listeners.get(event)?.({ preventDefault: () => { prevented = true; } });
    if (event === 'submit') assert.equal(prevented, true, 'Form must never navigate');
    return result;
  }
}

function* descendants(node) {
  for (const child of node.children) {
    yield child;
    yield* descendants(child);
  }
}

function harness() {
  const names = ['connection', 'connect-form', 'token', 'risk', 'budget', 'connect', 'reset', 'connection-status',
    'composer', 'question', 'send', 'chat-status', 'transcript', 'ideas'];
  const ui = Object.fromEntries(names.map(id => [id, new Element(id)]));
  ui.ideas.open = true;
  ui.composer.requestSubmit = () => ui.composer.fire('submit');
  ui.risk.value = 'moderate';
  ui.budget.value = '10000';
  const examples = [apple, comparison, 'Compra 5 acciones de MSFT.', 'Noticias']
    .map(prompt => Object.assign(new Element('button'), { textContent: prompt }));
  examples[3].setAttribute('data-example', '¿Qué noticias recientes hay sobre NVDA?');
  const calls = [];
  const replies = [];
  runInNewContext(staticFile('chat.js'), {
    URL,
    setTimeout: (callback, delay) => setTimeout(callback, delay).unref(), clearTimeout,
    document: {
      querySelector: selector => ui[selector.slice(1)],
      querySelectorAll: selector => {
        assert.equal(selector, '[data-example]');
        return examples;
      },
      createElement: tag => new Element(tag),
      createElementNS: (namespace, tag) => {
        assert.equal(namespace, 'http://www.w3.org/2000/svg');
        return new Element(tag);
      },
    },
    fetch: (path, options) => {
      calls.push({ path, options });
      assert.notEqual(replies.length, 0, `Unexpected request: ${path}`);
      return replies.shift()();
    },
  });
  const queue = (data, status = 200) => replies.push(async () => ({
    ok: status >= 200 && status < 300, status, json: async () => data,
  }));
  const connect = async (sessionId = 'session?#') => {
    queue({ session_id: sessionId }, 201);
    ui.token.value = bearer;
    const result = ui['connect-form'].fire('submit');
    assert.equal(ui.token.value, '');
    await result;
  };
  const ask = async (message, data, status) => {
    queue(data, status);
    ui.question.value = message;
    await ui.composer.fire('submit');
  };
  const all = tag => [...descendants(ui.transcript)].filter(node => node.tag === tag);
  return { ui, examples, calls, replies, queue, connect, ask, all };
}

function request(call, path, method, body) {
  assert.equal(call.path, path);
  assert.equal(call.options.method, method);
  assert.equal(call.options.mode, 'same-origin');
  assert.equal(call.options.redirect, 'error');
  assert.equal(call.options.credentials, 'omit');
  assert.equal(call.options.cache, 'no-store');
  assert.equal(call.options.headers.Authorization, `Bearer ${bearer}`);
  assert.equal(call.options.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(call.options.body), body);
  assert.ok(!call.path.includes(bearer) && !call.options.body.includes(bearer));
}

const reply = (overrides = {}) => ({
  answer: 'Respuesta de prueba.', insufficient: false, citations: [], proposal: null,
  interaction: { id: 'turn?#', intent: 'research', outcome: 'answered', input_tokens: 0,
    output_tokens: null, latency_ms: 34, tool_calls: 0, feedback_enabled: true }, ...overrides,
});
const pressed = buttons => buttons.map(button => button.getAttribute('aria-pressed'));

test('a provider error retains the draft without claiming a lack of evidence or retrying', async () => {
  const h = harness();
  await h.connect();
  await h.ask(comparison, reply({ answer: 'no tengo información suficiente.', insufficient: true,
    interaction: { outcome: 'provider_error', input_tokens: null, tool_calls: 9 } }));
  assert.equal(h.calls.length, 2);
  assert.equal(h.ui.question.value, comparison);
  assert.match(h.ui.transcript.textContent, /No se pudo completar la consulta al modelo/);
  assert.doesNotMatch(h.ui.transcript.textContent, /información suficiente|información insuficiente/i);
  assert.match(h.ui.transcript.textContent, /Esto no constituye asesoría financiera real/);
  assert.match(h.ui['chat-status'].textContent, /no se reenvió/);
});

async function pending(overrides = {}) {
  const h = harness();
  await h.connect();
  const proposal = { id: 'a'.repeat(32), status: 'pending', ticker: 'MSFT', qty: 2,
    limit: '120.50', max_cost: '241.00', expires: new Date(Date.now() + 90000).toISOString(), ...overrides };
  await h.ask('Compra 2 acciones de MSFT.', reply({ proposal,
    interaction: { outcome: 'proposal_pending', intent: 'paper_order' } }));
  const find = text => h.all('button').find(b => b.textContent === text);
  return { ...h, proposal, confirm: find('Confirmar compra simulada'), cancel: find('Cancelar propuesta') };
}

for (const [decision, status, expected] of [
  ['confirm', 'submitted', /Enviada a Alpaca Paper/], ['cancel', 'cancelled', /Propuesta cancelada/],
  ['confirm', 'unknown', /No reenvíes/], ['confirm', 'expired', /Propuesta vencida/],
  ['confirm', 'rejected', /Compra rechazada/], ['confirm', 'submitting', /No reenvíes/],
]) {
  test(`Paper ${decision}: ${status} uses a single authenticated decision`, async () => {
    const h = await pending();
    assert.equal(h.calls.length, 2);
    for (const value of ['MSFT', '2', '120.50', '241.00', 'Vence']) assert.ok(h.ui.transcript.textContent.includes(value));
    h.queue({ ...h.proposal, status });
    const waiting = h[decision].fire('click');
    assert.ok(h.confirm.disabled && h.cancel.disabled && h.ui.reset.disabled);
    await h.confirm.fire('click');
    await waiting;
    await h.cancel.fire('click');
    assert.equal(h.calls.length, 3);
    request(h.calls[2], `${session}/orders/${h.proposal.id}/decision`, 'POST', { decision });
    assert.match(h.ui.transcript.textContent, expected);
    assert.ok(h.confirm.disabled && h.cancel.disabled && !h.ui.reset.disabled);
  });
}

test('a missing or inconsistent acknowledgment can never trigger a second submission', async () => {
  for (const code of [200, 503]) {
    const h = await pending();
    h.queue({ id: 'b'.repeat(32), status: 'submitted' }, code);
    await h.confirm.fire('click');
    await h.confirm.fire('click');
    assert.match(h.ui.transcript.textContent, /No reenvíes/);
    assert.doesNotMatch(h.ui.transcript.textContent, /Enviada a Alpaca/);
    assert.equal(h.calls.length, 3);
  }
});

test('invalid, expired or disconnected proposals cannot be approved', async () => {
  for (const changes of [{ id: '..' }, { max_cost: '0.01' }, { expires: '2020-01-01T00:00:00Z' }]) {
    const h = await pending(changes);
    assert.ok(!h.confirm || h.confirm.disabled);
    assert.equal(h.calls.length, 2);
  }
  const h = await pending();
  h.ui.reset.fire('click');
  await h.connect('other');
  await h.confirm.fire('click');
  assert.equal(h.calls.length, 3);
  assert.ok(h.confirm.disabled);
});

test('explicit access and suggested questions do not start a model request; only same-origin session and chat calls are made', async () => {
  const { ui, calls, examples, connect, ask } = harness();
  examples[0].fire('click');
  assert.equal(ui.question.value, apple);
  assert.equal(ui.question.focused, true);
  await ui.composer.fire('submit');
  assert.equal(calls.length, 0);
  assert.equal(ui.connection.open, true);
  assert.equal(ui.token.focused, true);
  assert.equal(ui.transcript.textContent, '');
  await connect();
  assert.equal(calls.length, 1);
  request(calls[0], '/sessions', 'POST', { risk: 'moderate', budget_usd: '10000' });
  assert.equal(ui.risk.disabled, true);
  assert.equal(ui.budget.disabled, true);
  assert.equal(ui.question.value, apple);
  await ask(apple, reply());
  assert.equal(calls.length, 2);
  request(calls[1], `${session}/chat`, 'POST', { message: apple });
  assert.equal(ui.question.value, '');
  assert.match(ui.transcript.textContent, /Respuesta de prueba\./);
});

test('shortcuts only fill drafts and suggestions return after a session reset', async () => {
  const { ui, calls, examples, connect, ask } = harness();
  ui.connection.open = true;
  await connect();
  assert.equal(ui.connection.open, false);
  for (const [i, text] of [apple, comparison, 'Compra 5 acciones de MSFT.', '¿Qué noticias recientes hay sobre NVDA?'].entries()) {
    examples[i].fire('click');
    assert.equal(ui.question.value, text);
    assert.equal(ui.question.focused, true);
    assert.equal(calls.length, 1);
  }
  await ask(apple, reply());
  assert.equal(ui.ideas.open, false);
  ui.ideas.open = true;
  examples[2].fire('click');
  assert.equal(ui.ideas.open, false);
  assert.equal(ui.question.value, 'Compra 5 acciones de MSFT.');
  ui.reset.fire('click');
  assert.equal(ui.ideas.open, true);
  assert.equal(ui.question.value, '');
  assert.equal(calls.length, 2);
});

test('plain Enter submits once; line breaks, composition and repeated keys do not', async () => {
  const { ui, calls, connect, queue } = harness();
  await connect();
  ui.question.value = apple;
  const enter = options => ui.question.listeners.get('keydown')({ key: 'Enter', preventDefault() {}, ...options });
  for (const flags of [{ shiftKey: true }, { isComposing: true }, { repeat: true }]) enter(flags);
  assert.equal(calls.length, 1);
  queue(reply());
  await enter({});
  assert.equal(calls.length, 2);
  request(calls[1], `${session}/chat`, 'POST', { message: apple });
});

test('market observations stay dated, literal and separate from the model and private trace', async () => {
  const { ui, connect, ask, all, calls } = harness();
  await connect();
  const trace = [
    { tool: 'lookup_suitability', status: 'ok', output: { ticker: 'NVDA', max_exposure_usd: 'private' } },
    { tool: 'market_data', status: 'unavailable', output: { ticker: 'AAPL' } },
    { tool: 'market_data', status: 'ok', output: { ticker: 'MSFT',
      quote: { price: '120.05', timestamp: '2026-01-12T15:00:00Z' }, daily: { return_pct: '-2.4', bars: '8' },
      headlines: [{ source: 'Agency', date: '2026-01-11T11:30:00Z', headline: '<img src=x>' }] } },
    { tool: 'market_data', status: 'ok', output: { ticker: 'BND', headlines: { status: 'unavailable' } } },
  ];
  await ask(comparison, reply({ trace }));
  const text = ui.transcript.textContent;
  for (const expected of ['Alpaca', 'USD 120.05', '2026-01-12', '-2.4 %', '8 barras', 'Agency',
    '2026-01-11', '<img src=x>', 'Noticias: No disponible']) assert.ok(text.includes(expected), expected);
  assert.doesNotMatch(text, /private|AAPL/);
  assert.equal(all('img').length + all('a').length, 0);
  assert.equal(all('p').find(p => p.className === 'reply-text').textContent, 'Respuesta de prueba.');
  await ask(comparison, reply({ trace, insufficient: true }));
  assert.equal(all('h3').filter(h => h.textContent === 'Mercado · Alpaca').length, 1);
  assert.equal(calls.length, 3);
});

test('turns display untrusted strings literally, only safe citations link, and telemetry keeps zero distinct from missing', async () => {
  const { ui, calls, connect, ask, all } = harness();
  await connect();
  const source = { title: '<b>Informe</b>', source_id: 'publicación', chunk_id: 'bloque', section: 'Riesgos',
    report_date: '2026-02-01' };
  const urls = ['HTTPS://reports.example/annual#r', 'https://user:pass@reports.example/',
    'http://reports.example/', '//reports.example/', 'javascript:alert(1)', 'not a URL'];
  await ask('<em>Consulta</em>', reply({ answer: '<img src=x onerror=alert(1)>', insufficient: true,
    citations: urls.map(url => ({ ...source, url })), proposal: { status: 'pending' } }));
  assert.equal(calls.length, 2);
  const transcript = ui.transcript.textContent;
  for (const literal of ['<em>Consulta</em>', '<img src=x onerror=alert(1)>', '<b>Informe</b>',
    'publicación', 'bloque', 'Riesgos', '2026-02-01', 'Información insuficiente',
    'Este chat no ejecutó ninguna orden. La decisión en Paper es un paso separado.']) {
    assert.ok(transcript.includes(literal), literal);
  }
  assert.equal(all('img').length, 0);
  assert.equal(all('a').length, 1);
  const [sourceLink] = all('a');
  assert.equal(sourceLink.href, 'https://reports.example/annual#r');
  assert.equal(sourceLink.rel, 'noopener noreferrer');
  const [details] = all('details');
  for (const labelAndValue of ['Intención detectadaresearch', 'Resultadoanswered', 'Tokens de entrada0',
    'Tokens de salidaNo disponible', 'Latencia34 ms', 'Llamadas a herramientas0']) {
    assert.ok(details.textContent.includes(labelAndValue), labelAndValue);
  }
});

test('evidence is limited to matched passages and dated headlines rendered as plain text', async () => {
  const { ui, calls, connect, ask, all } = harness();
  await connect();
  const source = { source_id: 'issuer', chunk_id: 'a1' };
  await ask(comparison, reply({
    citations: [source, { source_id: 'other', chunk_id: 'x' }],
    trace: [
      { tool: 'search_knowledge', status: 'ok', output: { hits: [
        { ...source, text: '<script>riesgo</script>' },
        { ...source, chunk_id: 'x', text: 'wrong issuer' },
        { ...source, chunk_id: 'a3', text: 'not cited' },
      ] } },
      { tool: 'market_data', status: 'ok', output: { ticker: 'MSFT',
        headlines: [{ headline: '<img src=x>', source: 'Example', date: '2026-01-12' }] } },
      { tool: 'market_data', status: 'ok', output: { ticker: 'BND' } },
      { tool: 'market_data', status: 'invalid', output: { ticker: 'private' } },
    ],
  }));
  assert.deepEqual(all('blockquote').map(b => b.textContent), ['<script>riesgo</script>']);
  assert.equal(all('script').length + all('img').length, 0);
  assert.match(ui.transcript.textContent, /MSFT<img src=x>Example · 2026-01-12/);
  assert.match(ui.transcript.textContent, /BNDCobertura de prensa no disponible/);
  assert.doesNotMatch(ui.transcript.textContent, /private|wrong issuer|not cited/);
  assert.equal(calls.length, 2);
});

test('thumbs change only after acknowledgment; a failed replacement can be explicitly retried', async () => {
  const { ui, calls, replies, queue, connect, ask, all } = harness();
  await connect();
  assert.equal(all('button').length, 0);
  await ask(apple, reply());
  const buttons = all('button');
  assert.deepEqual(pressed(buttons), ['false', 'false']);
  assert.equal(all('svg').length, 2);
  let ack;
  replies.push(() => new Promise(resolve => { ack = resolve; }));
  const waiting = buttons[0].fire('click');
  request(calls[2], feedback, 'PUT', { vote: 'up' });
  assert.deepEqual(pressed(buttons), ['false', 'false']);
  await buttons[1].fire('click');
  assert.equal(calls.length, 3);
  ack({ ok: true, json: async () => ({ vote: 'up' }) });
  await waiting;
  assert.deepEqual(pressed(buttons), ['true', 'false']);
  queue({ detail: '<b>Una respuesta inesperada</b>' }, 503);
  await buttons[1].fire('click');
  assert.deepEqual(pressed(buttons), ['true', 'false']);
  assert.match(ui.transcript.textContent, /No se pudo guardar el voto\. Vuelve a intentarlo\./);
  assert.doesNotMatch(ui.transcript.textContent, /Una respuesta inesperada/);
  queue({ vote: 'down' });
  await buttons[1].fire('click');
  request(calls[3], feedback, 'PUT', { vote: 'down' });
  request(calls[4], feedback, 'PUT', { vote: 'down' });
  assert.deepEqual(pressed(buttons), ['false', 'true']);
  assert.match(ui.transcript.textContent, /Voto guardado\./);
  await ask(comparison, reply({ interaction: { id: 'other', feedback_enabled: false } }));
  const disabled = all('button').slice(2);
  assert.equal(disabled.length, 2);
  assert.ok(disabled.every(button => button.disabled));
  assert.deepEqual(pressed(disabled), ['false', 'false']);
  assert.match(ui.transcript.textContent, /No se pueden guardar votos para esta respuesta\./);
  await disabled[0].fire('click');
  assert.equal(calls.length, 6);
});

test('progress, rejected credentials, chat retry, expired session and reset never replay a question', async () => {
  const { ui, calls, replies, queue, connect, ask } = harness();
  queue({ detail: 'internal auth detail' }, 401);
  ui.token.value = bearer;
  await ui['connect-form'].fire('submit');
  assert.equal(ui.token.value, '');
  assert.match(ui['connection-status'].textContent, /Acceso no autorizado/);
  assert.equal(calls.length, 1);
  assert.equal(ui.transcript.textContent, '');
  await connect();
  let rejectReply;
  replies.push(() => new Promise((_resolve, reject) => { rejectReply = reject; }));
  ui.question.value = apple;
  const waiting = ui.composer.fire('submit');
  assert.match(ui['chat-status'].textContent, /Consultando/);
  assert.equal(ui.send.disabled, true);
  rejectReply(new Error('offline fixture'));
  await waiting;
  assert.equal(calls.length, 3);
  assert.equal(ui.transcript.textContent, '');
  assert.equal(ui.question.value, apple);
  assert.match(ui['chat-status'].textContent, /No se recibió una respuesta/);
  await ask(apple, reply());
  assert.equal(calls.length, 4);
  await ask(comparison, { detail: 'Sesión no encontrada.' }, 404);
  assert.equal(calls.length, 5);
  assert.equal(ui.question.value, comparison);
  assert.match(ui['chat-status'].textContent, /venció o no se encontró/);
  assert.equal(ui.risk.disabled, false);
  await connect();
  assert.equal(calls.length, 6);
  assert.equal(ui.question.value, comparison);
  assert.equal(ui.transcript.textContent, '');
  ui.reset.fire('click');
  assert.equal(calls.length, 6);
  assert.equal(ui.question.value, '');
  assert.equal(ui.token.value, '');
  assert.equal(ui.risk.disabled, false);
  assert.equal(ui.transcript.textContent, '');
});

test('a pending paper proposal is decided only by an explicit click and then reconciled read-only', async () => {
  const { ui, calls, queue, connect, ask, all } = harness();
  await connect();
  const proposal = { id: 'abc123'.padEnd(32, '0'), ticker: 'MSFT', qty: 5, limit: '480.10', max_cost: '2400.50',
    expires: new Date(Date.now() + 120000).toISOString(), status: 'pending', provider_order_id: null, provider_status: null };
  await ask('Compra 5 acciones de MSFT.', reply({ proposal, answer: `Orden: ${proposal.id}.`,
    interaction: { outcome: 'proposal_pending', intent: 'paper_order' } }));
  assert.equal(all('p').find(p => p.className === 'reply-text').textContent, 'Orden: [referencia privada].');
  const button = label => all('button').find(node => node.textContent === label);
  assert.ok(ui.transcript.textContent.includes('límite USD 480.10'));
  assert.equal(button('Consultar estado').hidden, true);

  queue({ ...proposal, status: 'submitted', provider_order_id: 'alp-1', provider_status: 'accepted' });
  await button('Confirmar compra simulada').fire('click');
  request(calls.at(-1), `${session}/orders/${proposal.id}/decision`, 'POST', { decision: 'confirm' });
  assert.equal(button('Confirmar compra simulada').disabled, true);
  assert.equal(button('Cancelar propuesta').disabled, true);
  assert.equal(button('Consultar estado').hidden, false);

  queue({ ...proposal, status: 'submitted', provider_order_id: 'alp-1', provider_status: 'filled',
    filled_qty: '5', filled_avg_price: '479.95' });
  await button('Consultar estado').fire('click');
  assert.equal(calls.at(-1).path, `${session}/orders/${proposal.id}`);
  assert.equal(calls.at(-1).options.method, 'GET');
  const text = ui.transcript.textContent;
  assert.ok(text.includes('Alpaca: filled') && text.includes('Ejecutadas: 5') && text.includes('USD 479.95'));
  const refs = all('details').find(d => d.textContent.includes('Identificadores privados'));
  assert.ok(!refs.open && refs.textContent.includes('abc123') && refs.textContent.includes('alp-1'));
  assert.ok(!all('p').find(p => p.getAttribute('role') === 'status' && p.textContent.includes('filled'))
    .textContent.includes('alp-1'));
});

test('an uncertain confirmation is never retried by the page', async () => {
  const { calls, queue, connect, ask, all } = harness();
  await connect();
  const proposal = { id: 'abc124'.padEnd(32, '0'), ticker: 'MSFT', qty: 1, limit: '480.10', max_cost: '480.10',
    expires: new Date(Date.now() + 120000).toISOString(), status: 'pending' };
  await ask('Compra 1 acciones de MSFT.', reply({ proposal, interaction: { outcome: 'proposal_pending', intent: 'paper_order' } }));
  const button = label => all('button').find(node => node.textContent === label);
  queue({ detail: 'x' }, 503);
  await button('Confirmar compra simulada').fire('click');
  const sent = calls.filter(call => call.path.endsWith('/decision')).length;
  assert.equal(sent, 1);
  assert.equal(button('Confirmar compra simulada').disabled, true);
  assert.equal(button('Cancelar propuesta').disabled, true);
  assert.equal(button('Consultar estado').hidden, false);
});

test('extended hours are displayed and bound, repeats are inert and traces omit arguments', async () => {
  const { ui, calls, queue, connect, ask, all } = harness();
  await connect();
  const proposal = { id: 'b'.padEnd(32, '0'), ticker: 'BND', qty: 2, limit: '70.00', max_cost: '140.00',
    expires: new Date(Date.now() + 120000).toISOString(), status: 'pending', extended_hours: true };
  await ask('Compra 2 BND.', reply({ proposal, interaction: { outcome: 'proposal_pending', intent: 'paper_order' }, trace: [{ tool: 'propose_buy', duration_ms: 3.5,
    status: 'ok', arguments: { text: 'private-data' } }] }));
  const button = all('button').find(node => node.textContent.includes('horario extendido'));
  assert.ok(ui.transcript.textContent.includes('propose_buy · ok · 3.5 ms'));
  assert.ok(!ui.transcript.textContent.includes('private-data'));
  queue({ ...proposal, status: 'unknown' });
  await Promise.all([button.fire('click'), button.fire('click')]);
  request(calls.at(-1), `${session}/orders/${proposal.id}/decision`, 'POST', { decision: 'confirm', extended_hours: true });
  assert.equal(calls.length, 3);
});

test('a stale card cannot send a decision', async () => {
  const { calls, connect, ask, all } = harness();
  await connect();
  const proposal = { id: 'd'.padEnd(32, '0'), ticker: 'MSFT', qty: 1, limit: '420.00', max_cost: '420.00',
    expires: '2020-01-01T00:00:00Z', status: 'pending' };
  await ask('Compra 1 MSFT.', reply({ proposal, interaction: { outcome: 'proposal_pending', intent: 'paper_order' } }));
  await all('button').find(node => node.textContent === 'Confirmar compra simulada').fire('click');
  assert.equal(calls.length, 2);
});
