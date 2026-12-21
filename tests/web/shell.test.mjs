import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const staticFile = name => readFileSync(new URL(`../../src/asesoria/static/${name}`, import.meta.url), 'utf8');
const apple = '¿Qué riesgos menciona Apple en su último reporte anual?';
const comparison = 'Tengo un perfil moderado y USD 10,000. ¿Qué oportunidades ves entre MSFT, NVDA y un ETF de bonos?';
test('the static shell shows the greeting and authentic examples, without samples or inline executable content', () => {
  const html = staticFile('index.html');
  assert.match(html, /<h1[^>]*>Hola, soy AsesorIA\.<\/h1>/);
  assert.ok(html.includes(apple) && html.includes(comparison));
  assert.deepEqual([...html.matchAll(/(?:src|href)="([^"]+)"/g)].map(match => match[1]).sort(),
    ['/assets/chat.css', '/assets/chat.js']);
  assert.doesNotMatch(html, /<script(?![^>]*\bsrc=)|<style|\s(?:on\w+|style)\s*=|aria-pressed|\/decision\b/i);
  assert.doesNotMatch(html, /<(?:input|textarea|select|button)\b[^>]*\bname\s*=/i);
  assert.match(html, /<input\b[^>]*\bid="token"[^>]*\btype="password"/);
});

test('the full-screen chat offers the three original cases and four editable starting points', () => {
  const html = staticFile('index.html');
  const cases = JSON.parse(readFileSync(new URL('../../data/evaluation.json', import.meta.url), 'utf8'));
  const buttons = [...html.matchAll(/<button type="button" data-example>([\s\S]*?)<\/button>/g)];
  assert.deepEqual(buttons.map(([, body]) => body.replace(/<svg[\s\S]*?<\/svg>/g, '').trim()),
    cases.slice(0, 3).map(item => item.message));
  const quick = [...html.matchAll(/<button type="button" data-example="([^"]+)">/g)];
  assert.equal(new Set(quick.map(match => match[1])).size, 4);
  for (const label of ['Cotización', 'Noticias', 'Mi perfil', 'Fondos de Perú']) assert.ok(html.includes(label));
  assert.match(html, /<header[\s\S]*?id="connection"[\s\S]*?<\/header>/);
  assert.match(html, /<details id="ideas" open>/);
  assert.doesNotMatch(html, /<aside/);
  assert.match(staticFile('chat.css'), /100dvh/);
});
