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
    'composer', 'question', 'send', 'chat-status', 'transcript'];
  const ui = Object.fromEntries(names.map(id => [id, new Element(id)]));
  ui.risk.value = 'moderate';
  ui.budget.value = '10000';
  const examples = [apple, comparison].map(prompt => Object.assign(new Element('button'), { textContent: prompt }));
  const calls = [];
  const replies = [];
  runInNewContext(staticFile('chat.js'), {
    URL,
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
  const proposal = { id: 'abc123', ticker: 'MSFT', qty: 5, limit: '480.10', max_cost: '2400.50',
    expires: new Date(Date.now() + 120000).toISOString(), status: 'pending', provider_order_id: null, provider_status: null };
  await ask('Compra 5 acciones de MSFT.', reply({ proposal, answer: 'Orden: abc123.' }));
  assert.equal(all('p').find(p => p.className === 'reply-text').textContent, 'Orden: [referencia privada].');
  const button = label => all('button').find(node => node.textContent === label);
  assert.ok(ui.transcript.textContent.includes('límite USD 480.10'));
  assert.equal(button('Consultar estado').hidden, true);

  queue({ ...proposal, status: 'submitted', provider_order_id: 'alp-1', provider_status: 'accepted' });
  await button('Confirmar compra simulada').fire('click');
  request(calls.at(-1), `${session}/orders/abc123/decision`, 'POST', { decision: 'confirm' });
  assert.equal(button('Confirmar compra simulada').disabled, true);
  assert.equal(button('Cancelar').disabled, true);
  assert.equal(button('Consultar estado').hidden, false);

  queue({ ...proposal, status: 'submitted', provider_order_id: 'alp-1', provider_status: 'filled',
    filled_qty: '5', filled_avg_price: '479.95' });
  await button('Consultar estado').fire('click');
  assert.equal(calls.at(-1).path, `${session}/orders/abc123`);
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
  const proposal = { id: 'abc124', ticker: 'MSFT', qty: 1, limit: '480.10', max_cost: '480.10',
    expires: new Date(Date.now() + 120000).toISOString(), status: 'pending' };
  await ask('Compra 1 acciones de MSFT.', reply({ proposal }));
  const button = label => all('button').find(node => node.textContent === label);
  queue({ detail: 'x' }, 503);
  await button('Confirmar compra simulada').fire('click');
  const sent = calls.filter(call => call.path.endsWith('/decision')).length;
  assert.equal(sent, 1);
  assert.equal(button('Confirmar compra simulada').disabled, true);
  assert.equal(button('Cancelar').disabled, true);
  assert.equal(button('Consultar estado').hidden, false);
});

test('extended hours are displayed and bound, repeats are inert and traces omit arguments', async () => {
  const { ui, calls, queue, connect, ask, all } = harness();
  await connect();
  const proposal = { id: 'q', ticker: 'BND', qty: 2, limit: '70.00', max_cost: '140.00',
    expires: new Date(Date.now() + 120000).toISOString(), status: 'pending', extended_hours: true };
  await ask('Compra 2 BND.', reply({ proposal, trace: [{ tool: 'propose_buy', duration_ms: 3.5,
    status: 'ok', arguments: { text: 'private-data' } }] }));
  const button = all('button').find(node => node.textContent.includes('horario extendido'));
  assert.ok(ui.transcript.textContent.includes('propose_buy · ok · 3.5 ms'));
  assert.ok(!ui.transcript.textContent.includes('private-data'));
  queue({ ...proposal, status: 'unknown' });
  await Promise.all([button.fire('click'), button.fire('click')]);
  request(calls.at(-1), `${session}/orders/q/decision`, 'POST', { decision: 'confirm', extended_hours: true });
  assert.equal(calls.length, 3);
});

test('a stale card cannot send a decision', async () => {
  const { calls, connect, ask, all } = harness();
  await connect();
  const proposal = { id: 'old', ticker: 'MSFT', qty: 1, limit: '420', max_cost: '420',
    expires: '2020-01-01T00:00:00Z', status: 'pending' };
  await ask('Compra 1 MSFT.', reply({ proposal }));
  await all('button').find(node => node.textContent === 'Confirmar compra simulada').fire('click');
  assert.equal(calls.length, 2);
});
