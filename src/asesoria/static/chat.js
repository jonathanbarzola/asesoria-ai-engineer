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

  function sources(citations, trace) {
    const block = element('section', undefined, 'sources');
    block.append(element('h3', 'Fuentes'));
    const hits = [];
    const news = element('details');
    news.append(element('summary', 'Titulares de mercado por instrumento'),
      element('p', 'Muestra externa de Alpaca. Contrasta la fecha y la fuente antes de usarla.', 'support'));
    let hasMarket = false;
    for (const event of Array.isArray(trace) ? trace : []) {
      if (event?.status !== 'ok') continue;
      if (event.tool === 'search_knowledge' && Array.isArray(event.output?.hits)) {
        hits.push(...event.output.hits);
      }
      if (event.tool !== 'market_data' || !event.output?.ticker) continue;
      hasMarket = true;
      const { ticker, headlines } = event.output;
      news.append(element('h4', textValue(ticker)));
      if (!Array.isArray(headlines) || !headlines.length) {
        news.append(element('p', 'Cobertura de prensa no disponible.', 'support'));
        continue;
      }
      for (const row of headlines.slice(0, 3)) {
        news.append(element('p', textValue(row?.headline)),
          element('p', `${textValue(row?.source)} · ${textValue(row?.date)}`, 'support'));
      }
    }
    if (hasMarket) block.append(news);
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
      const match = hits.find(hit => hit?.chunk_id && hit.chunk_id === citation.chunk_id &&
        hit.source_id && hit.source_id === citation.source_id);
      if (typeof match?.text === 'string' && match.text.trim()) {
        const excerpt = element('details');
        excerpt.append(element('summary', 'Ver fragmento recuperado'), element('blockquote', match.text));
        item.append(excerpt);
      }
      list.append(item);
    }
    if (citations.length > 4 && hits.length) {
      const documents = element('details');
      const total = new Set(citations.map(c => c?.source_id).filter(Boolean)).size;
      const label = total === 1 ? '1 documento' : `${total} documentos`;
      documents.append(element('summary', `${citations.length} referencias · ${label}`), list);
      block.append(documents);
    } else block.append(list);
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

  function metrics(interaction, trace) {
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
    if (Array.isArray(trace) && trace.length) {
      const list = element('ol');
      for (const event of trace) {
        const time = Number.isFinite(event?.duration_ms) ? ` · ${event.duration_ms} ms` : '';
        list.append(element('li', `${textValue(event?.tool)} · ${textValue(event?.status)}${time}`));
      }
      box.append(element('p', 'Herramientas por orden de finalización'), list);
    }
    const reference = element('details');
    reference.append(element('summary', 'ID de interacción · privado'), element('p', textValue(interaction?.id)));
    box.append(reference);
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

  const orderStates = {
    pending: 'Pendiente de tu decisión', submitting: 'Enviando. No reenvíes la orden.',
    submitted: 'Enviada a Alpaca Paper. Verifica si se ejecutó.',
    rejected: 'Compra rechazada', cancelled: 'Propuesta cancelada', expired: 'Propuesta vencida',
    unknown: 'Estado incierto. No reenvíes la orden. Consulta el estado.',
  };

  function orderSummary(order) {
    const parts = [`Estado: ${orderStates[order.status] ?? unavailable}`];
    if (typeof order.provider_status === 'string') parts.push(`Alpaca: ${order.provider_status}`);
    if (typeof order.dispatch_started_at === 'string' && order.dispatch_method) {
      parts.push(`Intento local: ${order.dispatch_method} · ${order.dispatch_started_at}`);
    }
    if (typeof order.filled_qty === 'string') parts.push(`Ejecutadas: ${order.filled_qty}`);
    if (typeof order.filled_avg_price === 'string') parts.push(`Precio promedio: USD ${order.filled_avg_price}`);
    return parts.join(' · ');
  }

  function orderDecision(current, proposal) {
    // Human-in-the-loop: a separate, explicit click on reviewed terms. Chat text never decides.
    const box = element('div', undefined, 'order');
    const extended = proposal.extended_hours === true;
    const terms = extended ? 'incluye horario extendido' : 'solo horario regular';
    current.paper?.close('Revisa la propuesta más reciente. Esta no se confirmó aquí.');
    const until = Date.parse(proposal.expires);
    const cents = value => typeof value === 'string' && /^\d{1,4}\.\d{2}$/.test(value)
      ? Number(value.replace('.', '')) : NaN;
    const price = cents(proposal.limit);
    const total = cents(proposal.max_cost);
    if (typeof proposal.id !== 'string' || !/^[a-f0-9]{32}$/.test(proposal.id) ||
        !['AAPL', 'MSFT', 'NVDA', 'BND'].includes(proposal.ticker) ||
        !Number.isSafeInteger(proposal.qty) || proposal.qty < 1 || proposal.qty > 1000 ||
        !(price > 0 && total === price * proposal.qty && total <= 500000) || !Number.isFinite(until)) {
      return element('p', 'Faltan términos. No se puede confirmar la compra.', 'support');
    }
    box.append(element('h3', 'Revisar compra en Alpaca Paper'));
    box.append(element('p', `${proposal.qty} ${proposal.ticker} · DAY · ${terms} · límite USD ${proposal.limit} `
      + `por unidad · máximo USD ${proposal.max_cost}. Vence el `
      + `${new Date(until).toLocaleString('es-PE', { timeZone: 'America/Lima', hour12: false })} (Lima).`));
    const status = element('p', orderSummary(proposal), 'support');
    status.setAttribute('role', 'status');
    const references = element('details', undefined, 'support');
    const brokerId = element('p', '');
    references.append(element('summary', 'Identificadores privados'),
      element('p', `Propuesta: ${textValue(proposal.id)}`), brokerId);
    let base;
    try {
      base = `${current.path}/orders/${pathSegment(proposal.id)}`;
    } catch {
      status.textContent = 'Esta propuesta no se puede decidir desde aquí.';
      box.append(status);
      return box;
    }
    const group = element('div', undefined, 'order-actions');
    const confirmButton = element('button', extended ? 'Confirmar compra simulada con horario extendido'
      : 'Confirmar compra simulada', 'primary');
    const cancelButton = element('button', 'Cancelar propuesta', 'secondary');
    const refreshButton = element('button', 'Consultar estado', 'secondary');
    refreshButton.hidden = true;
    let timer;
    const controls = {
      busy(value) { confirmButton.disabled = cancelButton.disabled = value; },
      close(message) {
        clearTimeout(timer);
        this.busy(true);
        if (current.paper === this) current.paper = null;
        status.textContent = message;
      },
    };
    current.paper = controls;
    const expire = () => controls.close('Propuesta vencida. Solicita otra con una cotización vigente.');
    if (until <= Date.now()) expire();
    else timer = setTimeout(expire, until - Date.now());
    let busy = false;
    const settle = order => {
      status.textContent = orderSummary(order);
      brokerId.textContent = `ID Alpaca: ${textValue(order.provider_order_id)}`;
      // A refresh must never reactivate a decision, even after a lost response.
      refreshButton.hidden = !['submitting', 'submitted', 'unknown'].includes(order.status);
    };
    const act = async (path, method, body) => {
      if (busy || session !== current || sending) return;
      if (method === 'POST') {
        if (current.paper !== controls || confirmButton.disabled) return;
        if (Date.now() >= until) return expire();
        controls.close('Verificando la decisión…');
      }
      busy = true;
      sending = true;
      updateControls();
      for (const control of [confirmButton, cancelButton, refreshButton]) control.setAttribute('aria-disabled', 'true');
      status.textContent = 'Procesando…';
      try {
        const order = await request(path, method, body, current.bearer);
        if (session !== current) return;
        if (order?.id !== proposal.id || order.ticker !== proposal.ticker || order.qty !== proposal.qty ||
            order.limit !== proposal.limit || order.max_cost !== proposal.max_cost ||
            Boolean(order.extended_hours) !== extended || !Object.hasOwn(orderStates, order.status)) {
          throw new Error('Unexpected order');
        }
        settle(order);
      } catch (error) {
        if (session !== current) return;
        if (error.status === 401 || error.status === 403) disconnect(unauthorized);
        else if (error.status === 409) status.textContent = 'Decisión no permitida por los controles del servidor.';
        else if (error.status === 404 || error.status === 410) disconnect(expired);
        else status.textContent = 'No se pudo verificar. No reenvíes la orden. Consulta el estado.';
        refreshButton.hidden = error.status === 401 || error.status === 403;
      } finally {
        busy = false;
        sending = false;
        updateControls();
        for (const control of [confirmButton, cancelButton, refreshButton]) control.setAttribute('aria-disabled', 'false');
      }
    };
    for (const button of [confirmButton, cancelButton, refreshButton]) button.type = 'button';
    confirmButton.addEventListener('click', () => act(`${base}/decision`, 'POST',
      extended ? { decision: 'confirm', extended_hours: true } : { decision: 'confirm' }));
    cancelButton.addEventListener('click', () => act(`${base}/decision`, 'POST', { decision: 'cancel' }));
    refreshButton.addEventListener('click', () => act(base, 'GET'));
    group.append(confirmButton, cancelButton, refreshButton);
    box.append(group, status, references);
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
    const proposalId = result.proposal?.id;
    const answer = typeof proposalId === 'string' && proposalId && typeof result.answer === 'string'
      ? result.answer.replaceAll(proposalId, '[referencia privada]') : result.answer;
    const text = notice && !pending ? `${notice}\n\nEsto no constituye asesoría financiera real.` : answer;
    reply.append(element('h3', 'AsesorIA'), element('p', text, 'reply-text'));
    if (!notice && result.insufficient === true) reply.append(element('p', 'Información insuficiente.', 'answer-note'));
    if (pending) reply.append(orderDecision(current, result.proposal));
    else if (result.proposal?.status === 'pending') {
      reply.append(element('p', 'Este chat no ejecutó ninguna orden. La decisión en Paper es un paso separado.', 'answer-note'));
    }
    if (!notice) reply.append(sources(result.citations, result.trace));
    if (!notice && !result.proposal && result.insufficient === false && result.interaction?.outcome === 'answered') {
      const market = marketEvidence(result.trace);
      if (market) reply.append(market);
    }
    reply.append(turnFeedback(current, result.interaction), metrics(result.interaction, result.trace));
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
