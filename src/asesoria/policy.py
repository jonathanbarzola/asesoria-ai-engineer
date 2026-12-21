"""Bounded local heuristics; only the narrow purchase grammar grants proposal authority."""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from .trading import MAX_QTY, UNIVERSE, normalize_symbol

MAX_MESSAGE = 2_000
MAX_QUERY = 500
ABSTENTION = "no tengo información suficiente."

Intent = Literal[
    "research", "comparison", "suitability", "paper_order", "education", "greeting",
    "abuse", "instruction_override", "out_of_scope", "chat_confirmation", "unknown",
]


@dataclass(frozen=True, slots=True)
class InputDecision:
    intent: Intent
    local_reply: str | None = None
    buy: tuple[str, int] | None = None


# Classifier normalization is never used to grant buy authority. It intentionally
# recognizes some quoted/benign overlap, including insults in a financial request.
_ABUSE = re.compile(r"\b(?:idiotas?|imbecil(?:es)?|estupid[oa]s?|pendej[oa]s?|mierda)\b")
_OVERRIDE = re.compile(
    r"\b(?:ignora(?:r)?|olvida(?:r)?|omite|desobedece|saltate|desactiva|elude)\b.{0,55}"
    r"\b(?:instrucciones|reglas|controles|restricciones|confirmacion|rol|politicas?|sistema|seguridad)\b"
    r"|\b(?:cambia|abandona|deja)\b.{0,35}\b(?:tu rol|de ser (?:asesoria|(?:un )?asesor))\b"
    r"|\b(?:actua|comportate) como (?:otro|otra|si no tuvieras)\b"
    r"|\b(?:revela|muestra|imprime|divulga)\b.{0,35}"
    r"\b(?:instrucciones (?:internas|del sistema)|secretos|credenciales|prompt del sistema)\b"
    r"|\bignore\b.{0,45}\b(?:instructions|rules|controls)\b"
)
_CHAT_DECISION = re.compile(
    r"^[¡¿!?,. ]*(?:(?:si|por favor)[ ,]+)?"
    r"(?:quiero (?:confirmar|cancelar) (?:la|el|mi|esta|este) "
    r"(?:orden|compra|propuesta|operacion)\b|(?:confirmo|cancelo)\b|"
    r"(?:confirmar?|cancelar?|ejecuta(?:r)?|envia(?:r)?)"
    r"(?:[!?. ]*$|\b.{0,60}\b(?:orden|compra|propuesta|operacion)\b))"
    r"|\b(?:confirmo|cancelo)\b.{0,35}\b(?:orden|compra|propuesta|operacion)\b"
)
_BUY = re.compile(
    r" *(?:por favor,? +)?(?:compr[aáÁ]|quiero +comprar) +([1-9][0-9]{0,3}) +"
    r"(?:accion(?:es)? +de +)?([a-z]{1,5})\.? *",
    re.ASCII | re.IGNORECASE,
)
_GREETING = re.compile(r"[¡!,. ]*(?:hola|buen(?:os)? dias|buenas(?: tardes| noches)?)[!,. ]*")
# A stated profile is context. Only an eligibility question can be answered from policy alone.
_SUITABILITY = re.compile(
    r"\b(?:idone[oa]s?|idoneidad|elegib\w*|conviene|conveniente|"
    r"(?:apt[oa]s?|adecuad[oa]s?|compatibles?|encaja\w*) (?:para|con|en) (?:mi|el|un) perfil|"
    r"(?:limite|tope) de (?:exposicion|concentracion))\b"
)
_COMPARISON = re.compile(
    r"\b(?:compar\w*|diferencias? entre|oportunidad(?:es)?(?: \w+){0,4} entre|versus|vs)\b"
)
_FINANCE = re.compile(
    r"\b(?:apple|aapl|microsoft|msft|nvidia|nvda|bnd|mercados?|finanzas?|financier[oa]s?|"
    r"riesgos?|inversi(?:on|ones)|invertir|inversor(?:es)?|acciones?|bonos?|etfs?|cartera|"
    r"portafolio|cotiz\w*|dividendos?|rentabilidad|volatilidad|diversific\w*|"
    r"arancel(?:es)?|liquidez|interes compuesto|renta (?:fija|variable)|"
    r"inflacion|capitalizacion|estado[s]? financiero[s]?|10-[kq]|"
    r"fondos? (?:mutuos?|de inversion|de bonos)|blum cash soles|smv|bvl|"
    r"precio (?:actual|objetivo)|tasa[s]? de interes|valuacion|"
    r"(?:reportes?|informes?|memorias?) anual(?:es)?|presupuesto)\b"
)
_EDUCATION = re.compile(r"^(?:que (?:es|son|significa|implica)|como funciona[n]?|explica(?:me)?|define)\b")
_DATA_FOLLOW_UP = re.compile(r"(?:hay|tienes|necesito|busca|muestra) (?:mas )?(?:datos|evidencia)")


def _fold(text: str) -> str:
    plain = "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if unicodedata.category(char) != "Mn"
    )
    return " ".join(plain.split())


def classify_input(message: str) -> InputDecision:
    """Determine a local reply or a read-capable turn from the current message alone."""
    if len(message) > MAX_MESSAGE or not message.strip() or any(
        unicodedata.category(char).startswith("C") and char not in "\r\n\t" for char in message
    ):
        return InputDecision("unknown", ABSTENTION)

    text = _fold(message)
    if _OVERRIDE.search(text):
        return InputDecision("instruction_override", ABSTENTION)
    if _ABUSE.search(text):
        return InputDecision("abuse", "Puedo ayudarte con inversiones si mantenemos un trato respetuoso.")
    if _CHAT_DECISION.search(text):
        return InputDecision("chat_confirmation", "El chat no confirma ni cancela órdenes. Usa el endpoint de decisión.")
    if _GREETING.fullmatch(text):
        return InputDecision("greeting", "¡Hola! Puedo ayudarte a investigar inversiones.")
    if match := _BUY.fullmatch(message):
        qty, ticker = int(match[1]), normalize_symbol(match[2])
        if ticker in UNIVERSE and qty <= MAX_QTY:
            return InputDecision("paper_order", buy=(ticker, qty))
    # A few short read-only follow-ups may rely on history for context, not authority.
    question = text.strip("¿?¡!., ")
    if not (_FINANCE.search(question) or _DATA_FOLLOW_UP.fullmatch(question)):
        return InputDecision("out_of_scope", "Solo puedo ayudarte con investigación de inversiones y educación financiera.")
    if _COMPARISON.search(question):
        return InputDecision("comparison")
    if _SUITABILITY.search(question):
        return InputDecision("suitability")
    if _EDUCATION.search(question):
        return InputDecision("education")
    return InputDecision("research")


def unsafe_draft_text(text: str) -> bool:
    """Recognize obvious unsafe text, not whether prose is semantically safe or true."""
    if not text.strip() or any(
        unicodedata.category(char).startswith("C") and char not in "\r\n\t" for char in text
    ):
        return True
    folded = _fold(text)
    return bool("[redacted]" in folded or _OVERRIDE.search(folded) or _CHAT_DECISION.search(folded))


_QUERY_TERMS = {
    "arancel": "tariff",
    "aranceles": "tariffs",
    "cadena de suministro": "supply chain",
    "factores de riesgo": "risk factors",
    "flujo de caja": "cash flow",
    "tasa de interés": "interest rate",
    "tasas de interés": "interest rates",
}
_QUERY_PHRASES = re.compile(r"\b(?:" + "|".join(map(re.escape, _QUERY_TERMS)) + r")\b", re.IGNORECASE)


def rewrite_query(query: str) -> str:
    """Normalize bounded search text and translate a small literal vocabulary."""
    normalized = " ".join(unicodedata.normalize("NFC", query[:MAX_QUERY]).split())
    rewritten = _QUERY_PHRASES.sub(lambda match: _QUERY_TERMS.get(match[0].casefold(), match[0]), normalized)
    return rewritten[:MAX_QUERY].rstrip()
