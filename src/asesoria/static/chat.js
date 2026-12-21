(() => {
  'use strict';

  const connection = document.querySelector('#connection');
  const connectForm = document.querySelector('#connect-form');
  const token = document.querySelector('#token');
  const risk = document.querySelector('#risk');
  const budget = document.querySelector('#budget');
  const connect = document.querySelector('#connect');
  const reset = document.querySelector('#reset');
  const connectionStatus = document.querySelector('#connection-status');
  const composer = document.querySelector('#composer');
  const question = document.querySelector('#question');
  const send = document.querySelector('#send');
  const chatStatus = document.querySelector('#chat-status');
  const transcript = document.querySelector('#transcript');
  const examples = document.querySelectorAll('[data-example]');
  const ideas = document.querySelector('#ideas');

  connection.addEventListener('keydown', event => {
    if (event.key === 'Escape' && connection.open) {
      connection.open = false;
      document.querySelector('#access-toggle').focus();
    }
  });
  connection.addEventListener('focusout', event => {
    if (event.relatedTarget && !connection.contains(event.relatedTarget)) connection.open = false;
  });
  question.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey ||
        event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!event.repeat && !send.disabled) return composer.requestSubmit();
  });

  const profiles = { conservative: 'Conservador', moderate: 'Moderado', aggressive: 'Agresivo' };
  const disconnected = 'Conéctate al piloto para enviar una consulta.';
  const unauthorized = 'Acceso no autorizado. Comprueba tu token y vuelve a conectar.';
  const expired = 'La sesión venció o no se encontró. Conéctate de nuevo para volver a consultar.';
  const unavailable = 'No disponible';
  const votesToDisable = new Set();
  let session = null;
  let connecting = false;
  let sending = false;

  class HttpError extends Error {
    constructor(status) {
      super();
      this.status = status;
    }
  }

  function pathSegment(value) {
    // Dot segments are normalized by the browser, even when percent-encoded.
    if (typeof value !== 'string' || !value || value === '.' || value === '..') {
      throw new Error('Invalid identifier');
    }
    return encodeURIComponent(value);
  }

  async function request(path, method, body, bearer) {
    const response = await fetch(path, {
      method, mode: 'same-origin', credentials: 'omit', redirect: 'error', cache: 'no-store',
      referrerPolicy: 'no-referrer',
      headers: { Authorization: `Bearer ${bearer}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new HttpError(response.status);
    return response.json();
  }

  function updateControls() {
    connectForm.hidden = session !== null;
    reset.hidden = session === null;
    reset.disabled = sending;
    session?.paper?.busy(sending);
    connect.disabled = token.disabled = risk.disabled = budget.disabled = connecting || session !== null;
    send.disabled = connecting || sending;
    question.readOnly = sending;
    for (const example of examples) example.disabled = sending;
  }

  function disconnect(message) {
    session?.paper?.close('Sesión cerrada. Esta propuesta ya no se puede decidir aquí.');
    if (session) session.bearer = '';
    session = null;
    for (const disable of votesToDisable) disable();
    votesToDisable.clear();
    token.value = '';
    connection.open = true;
    connectionStatus.textContent = message;
    chatStatus.textContent = message;
    updateControls();
  }

  function element(tag, text, className) {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    if (className) item.className = className;
    return item;
  }

  function textValue(value) {
    return typeof value === 'string' && value.trim() !== '' ? value : unavailable;
  }

  function count(value) {
    return Number.isSafeInteger(value) && value >= 0 ? String(value) : unavailable;
  }

  function citationURL(value) {
    if (typeof value !== 'string') return null;
    try {
      const parsed = new URL(value);
      if (parsed.protocol === 'https:' && !parsed.username && !parsed.password) return parsed.href;
    } catch {
      // Keep the source metadata readable even if the address is malformed.
    }
    return null;
  }

  function sources(citations) {
    const block = element('section', undefined, 'sources');
    block.append(element('h3', 'Fuentes'));
    if (!Array.isArray(citations) || !citations.length) {
      block.append(element('p', 'La respuesta no incluye fuentes citadas.', 'support'));
      return block;
    }
    const list = element('ol');
    for (const entry of citations) {
      const citation = entry ?? {};
      const item = element('li');
      const title = typeof citation.title === 'string' && citation.title.trim() ? citation.title : 'Fuente sin título';
      const url = citationURL(citation.url);
      if (url) {
        const link = element('a', title, 'source-title');
        link.href = url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        item.append(link);
      } else {
        item.append(element('p', title, 'source-title'));
      }
      const metadata = [
        ['Sección', citation.section], ['Fecha del reporte', citation.report_date],
        ['ID de fuente', citation.source_id], ['ID de fragmento', citation.chunk_id],
      ];
      item.append(element('p', metadata.map(([label, value]) => `${label}: ${textValue(value)}`).join(' · '), 'support'));
      list.append(item);
    }
    block.append(list);
    return block;
  }

  function marketEvidence(trace) {
    const readings = new Map();
    for (const event of Array.isArray(trace) ? trace : []) {
      const row = event?.output;
      if (event?.tool === 'market_data' && event.status === 'ok' &&
          typeof row?.ticker === 'string' && /^[A-Z]{1,5}$/.test(row.ticker)) {
        readings.set(row.ticker, row);
      }
    }
    if (!readings.size) return null;
    const block = element('section', undefined, 'sources market-evidence');
    block.append(element('h3', 'Mercado · Alpaca'));
    const list = element('ol');
    for (const [ticker, { quote, daily, headlines }] of readings) {
      const item = element('li');
      const price = /^\d+(?:\.\d+)?$/.test(quote?.price) && Number(quote.price) > 0
        ? `USD ${quote.price} · ${textValue(quote.timestamp)}` : unavailable;
      const change = /^-?\d+(?:\.\d+)?$/.test(daily?.return_pct) && /^\d+$/.test(daily?.bars)
        ? `${daily.return_pct} % entre cierres de ${daily.bars} barras diarias` : unavailable;
      const latest = Array.isArray(headlines) ? headlines[0] : null;
      const news = latest?.headline ? `${textValue(latest.date)} · ${textValue(latest.source)}: ${textValue(latest.headline)}` : unavailable;
      item.append(element('strong', ticker), element('p', `Precio de venta IEX: ${price}`),
        element('p', `Variación: ${change}`, 'support'), element('p', `Noticias: ${news}`, 'support'));
      list.append(item);
    }
    block.append(list, element('p', 'Datos del turno, no precios garantizados de ejecución.', 'support'));
    return block;
  }

  function metrics(interaction) {
    const box = element('details', undefined, 'metrics');
    const fields = element('dl');
    const latency = interaction?.latency_ms;
    for (const [label, value] of [
      ['Intención detectada', textValue(interaction?.intent)],
      ['Resultado', textValue(interaction?.outcome)],
      ['Tokens de entrada', count(interaction?.input_tokens)],
      ['Tokens de salida', count(interaction?.output_tokens)],
      ['Latencia', Number.isFinite(latency) && latency >= 0 ? `${latency} ms` : unavailable],
      ['Llamadas a herramientas', count(interaction?.tool_calls)],
    ]) {
      fields.append(element('dt', label), element('dd', value));
    }
    box.append(element('summary', 'Detalles técnicos de la interacción'), fields);
    return box;
  }

  function thumb(down) {
    const namespace = 'http://www.w3.org/2000/svg';
    const icon = document.createElementNS(namespace, 'svg');
    icon.setAttribute('viewBox', '0 0 24 24');
    icon.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS(namespace, 'path');
    path.setAttribute('d', 'M7 10v10H3V10zm0 9h10a2 2 0 0 0 2-1.6l1.4-6.3A1.7 1.7 0 0 0 18.7 9H14l.7-3.3A2.3 2.3 0 0 0 12.5 3L7 10');
    if (down) path.setAttribute('transform', 'rotate(180 12 12)');
    icon.append(path);
    return icon;
  }

  function turnFeedback(current, interaction) {
    const box = element('div', undefined, 'feedback');
    const group = element('div', undefined, 'votes');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', 'Valorar esta respuesta');
    const status = element('p', '', 'support');
    status.setAttribute('role', 'status');

    let endpoint;
    if (interaction?.feedback_enabled === true) {
      try {
        endpoint = `${current.path}/interactions/${pathSegment(interaction.id)}/feedback`;
      } catch {
        // An unidentifiable turn is not votable.
      }
    }
    const buttons = new Map();
    let pending = false;
    let saved;
    const disable = (message = 'Conéctate de nuevo para valorar respuestas nuevas.') => {
      for (const button of buttons.values()) button.disabled = true;
      status.textContent = message;
    };
    if (endpoint) votesToDisable.add(disable);
    else status.textContent = 'No se pueden guardar votos para esta respuesta.';

    for (const [vote, label] of [['up', 'Respuesta útil'], ['down', 'Respuesta no útil']]) {
      const button = element('button', undefined, 'secondary');
      button.type = 'button';
      button.disabled = !endpoint;
      button.setAttribute('aria-label', label);
      button.setAttribute('aria-pressed', 'false');
      button.append(thumb(vote === 'down'));
      buttons.set(vote, button);
      button.addEventListener('click', async () => {
        if (!endpoint || session !== current || pending || button.disabled || saved === vote) return;
        pending = true;
        status.textContent = 'Guardando voto…';
        for (const control of buttons.values()) control.setAttribute('aria-disabled', 'true');
        try {
          const ack = await request(endpoint, 'PUT', { vote }, current.bearer);
          if (session !== current) return;
          if (ack?.vote !== vote) throw new Error('Invalid vote acknowledgment');
          saved = vote;
          for (const [key, control] of buttons) control.setAttribute('aria-pressed', String(key === saved));
          status.textContent = 'Voto guardado.';
        } catch (error) {
          if (session !== current) return;
          if (error.status === 401 || error.status === 403) {
            disconnect(unauthorized);
            status.textContent = 'No se guardó el voto. Vuelve a conectar.';
          } else if (error.status === 404 || error.status === 410) {
            disable('Ya no se encuentra esta respuesta para votar.');
            votesToDisable.delete(disable);
          } else {
            status.textContent = 'No se pudo guardar el voto. Vuelve a intentarlo.';
          }
        } finally {
          pending = false;
          for (const control of buttons.values()) control.setAttribute('aria-disabled', 'false');
        }
      });
      group.append(button);
    }
    box.append(element('p', '¿Te sirvió esta respuesta?', 'support'), group, status);
    return box;
  }

  function paperDecision(order, current) {
    const box = element('section', undefined, 'scope');
    box.append(element('h3', 'Compra simulada · Alpaca Paper'));
    const status = element('p', '', 'answer-note');
    status.setAttribute('role', 'status');
    const until = Date.parse(order.expires);
    const cents = value => typeof value === 'string' && /^\d{1,4}\.\d{2}$/.test(value)
      ? Number(value.replace('.', '')) : NaN;
    const price = cents(order.limit);
    const total = cents(order.max_cost);
    current.paper?.close('Revisa la propuesta más reciente. Esta no se confirmó aquí.');
    if (typeof order.id !== 'string' || !/^[a-f0-9]{32}$/.test(order.id) ||
        !['AAPL', 'MSFT', 'NVDA', 'BND'].includes(order.ticker) ||
        !Number.isSafeInteger(order.qty) || order.qty < 1 || order.qty > 1000 ||
        !(price > 0 && total === price * order.qty && total <= 500000) || !Number.isFinite(until)) {
      box.append(element('p', 'No se pudieron verificar los términos. No se puede confirmar.', 'answer-note'));
      return box;
    }
    const end = new Date(until).toLocaleString('es-PE', { timeZone: 'America/Lima', hour12: false });
    const actions = element('div', undefined, 'composer-footer');
    const confirm = element('button', 'Confirmar compra simulada', 'primary');
    const cancel = element('button', 'Cancelar propuesta', 'secondary');
    confirm.type = cancel.type = 'button';
    actions.append(cancel, confirm);
    box.append(element('p', `${order.qty} × ${order.ticker} · Límite por unidad: USD ${order.limit}`),
      element('p', `Costo máximo: USD ${order.max_cost} · Orden limitada del día.`),
      element('p', `Vence el ${end} (Lima). Solo se usa dinero simulado.`), actions, status);
    const elapsed = 'Propuesta vencida. Solicita otra con una cotización vigente.';
    const uncertain = 'No se pudo verificar el resultado. No reenvíes la orden. Revisa Alpaca Paper.';
    const messages = new Map([
      ['submitted', 'Enviada a Alpaca Paper. Verifica en Alpaca si se ejecutó.'] ,
      ['cancelled', 'Propuesta cancelada.'], ['expired', elapsed], ['rejected', 'Compra rechazada.'] ,
    ]);
    let timer;
    function busy(value) { confirm.disabled = cancel.disabled = value; }
    function close(message) {
      clearTimeout(timer);
      busy(true);
      current.paper = null;
      status.textContent = message;
    }
    const controls = { busy, close };
    current.paper = controls;
    if (until <= Date.now()) close(elapsed);
    else timer = setTimeout(() => close(elapsed), until - Date.now());

    async function decide(decision) {
      if (session !== current || sending || current.paper !== controls) return;
      if (Date.now() >= until) return close(elapsed);
      close('Verificando la decisión…');
      sending = true;
      updateControls();
      try {
        const path = `${current.path}/orders/${pathSegment(order.id)}/decision`;
        const result = await request(path, 'POST', { decision }, current.bearer);
        const same = ['id', 'ticker', 'qty', 'limit', 'max_cost'].every(key => result?.[key] === order[key]);
        status.textContent = same ? messages.get(result.status) ?? uncertain : uncertain;
      } catch (error) {
        status.textContent = error.status === 409 ? 'Decisión no permitida. Verifica el estado en Alpaca Paper.' : uncertain;
        if (session === current && [401, 403].includes(error.status)) disconnect(unauthorized);
        if (session === current && [404, 410].includes(error.status)) disconnect(expired);
      } finally {
        sending = false;
        updateControls();
      }
    }
    confirm.addEventListener('click', () => decide('confirm'));
    cancel.addEventListener('click', () => decide('cancel'));
    return box;
  }

  function showTurn(message, result, current) {
    const turn = element('article', undefined, 'turn');
    turn.append(element('h2', 'Tu consulta'), element('p', message, 'question-text'));
    const reply = element('section', undefined, 'reply');
    const serviceError = result.interaction?.outcome === 'provider_error';
    const noProposal = result.interaction?.intent === 'paper_order' && !result.proposal;
    const pending = result.interaction?.outcome === 'proposal_pending' && result.proposal?.status === 'pending';
    const notice = serviceError ? 'No se pudo completar la consulta al modelo. Intenta de nuevo en un minuto.'
      : noProposal ? 'No se generó una propuesta. Revisa el perfil, los límites y la disponibilidad de una cotización vigente.'
      : pending ? 'Revisa los términos antes de decidir. El chat no envía órdenes.' : null;
    const text = notice ? `${notice}\n\nEsto no constituye asesoría financiera real.` : result.answer;
    reply.append(element('h3', 'AsesorIA'), element('p', text, 'reply-text'));
    if (!notice && result.insufficient === true) reply.append(element('p', 'Información insuficiente.', 'answer-note'));
    if (pending) reply.append(paperDecision(result.proposal, current));
    else if (result.proposal?.status === 'pending') {
      reply.append(element('p', 'Este chat no ejecutó ninguna orden. La decisión en Paper es un paso separado.', 'answer-note'));
    }
    if (!notice) reply.append(sources(result.citations));
    if (!notice && !result.proposal && result.insufficient === false && result.interaction?.outcome === 'answered') {
      const market = marketEvidence(result.trace);
      if (market) reply.append(market);
    }
    reply.append(turnFeedback(current, result.interaction), metrics(result.interaction));
    turn.append(reply);
    transcript.append(turn);
    ideas.open = false;
    turn.scrollIntoView?.({ block: 'start' });
  }

  for (const example of examples) {
    example.addEventListener('click', () => {
      if (sending) return;
      question.value = example.getAttribute('data-example') || example.textContent.trim();
      if (transcript.children.length) ideas.open = false;
      question.focus();
    });
  }

  connectForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (connecting || session) return;
    const bearer = token.value;
    token.value = '';
    if (!/^[\x21-\x7e]{1,512}$/.test(bearer)) {
      connectionStatus.textContent = 'Introduce el token de acceso sin espacios.';
      token.focus();
      return;
    }
    const profile = { risk: risk.value, budget_usd: budget.value };
    connecting = true;
    connectionStatus.textContent = 'Conectando…';
    updateControls();
    try {
      const result = await request('/sessions', 'POST', profile, bearer);
      const path = `/sessions/${pathSegment(result?.session_id)}`;
      session = { path, bearer };
      transcript.textContent = '';
      ideas.open = true;
      connection.open = false;
      const dollars = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 2 }).format(Number(profile.budget_usd));
      connectionStatus.textContent = `Sesión activa. ${profiles[profile.risk]} · USD ${dollars}.`;
      chatStatus.textContent = 'Ya puedes enviar una consulta.';
    } catch (error) {
      connectionStatus.textContent = error.status === 401 || error.status === 403 ? unauthorized
        : error.status === 422 ? 'Revisa el perfil y el presupuesto. Vuelve a introducir el token para conectar.'
        : 'No se pudo iniciar la sesión. Vuelve a introducir el token e inténtalo de nuevo.';
    } finally {
      connecting = false;
      updateControls();
      (session ? question : token).focus();
    }
  });

  reset.addEventListener('click', () => {
    if (!session || sending) return;
    disconnect('Sesión reiniciada en este navegador.');
    transcript.textContent = '';
    ideas.open = true;
    question.value = '';
    chatStatus.textContent = disconnected;
    token.focus();
  });

  composer.addEventListener('submit', async event => {
    event.preventDefault();
    if (sending || connecting) return;
    const message = question.value.trim();
    if (!message) {
      chatStatus.textContent = 'Escribe una consulta antes de enviarla.';
      question.focus();
      return;
    }
    if (!session) {
      connection.open = true;
      chatStatus.textContent = disconnected;
      token.focus();
      return;
    }
    const current = session;
    sending = true;
    chatStatus.textContent = 'Consultando al asesor…';
    question.focus();
    updateControls();
    try {
      const result = await request(`${current.path}/chat`, 'POST', { message }, current.bearer);
      if (session !== current) return;
      if (typeof result?.answer !== 'string' || !result.answer.trim()) throw new Error('Missing answer');
      showTurn(message, result, current);
      if (result.interaction?.outcome === 'provider_error') {
        chatStatus.textContent = 'La consulta no se completó. Se conservó el texto y no se reenvió.';
        return;
      }
      question.value = '';
      chatStatus.textContent = 'Respuesta recibida.';
    } catch (error) {
      if (session !== current) return;
      if (error.status === 401 || error.status === 403) disconnect(unauthorized);
      else if (error.status === 404 || error.status === 410) disconnect(expired);
      else if (error.status === 422 || error.status === 413) {
        chatStatus.textContent = 'La consulta no es válida. Revísala antes de enviarla de nuevo.';
      } else {
        chatStatus.textContent = 'No se recibió una respuesta. Puedes volver a enviar la consulta manualmente.';
      }
    } finally {
      sending = false;
      updateControls();
    }
  });
})();
