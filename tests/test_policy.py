import pytest


@pytest.mark.parametrize(("message", "intent"), [
    ("¿Qué riesgos menciona Apple en su último reporte anual?", "research"),
    ("¿Cuál es el precio actual?", "research"),
    ("Compara Microsoft y un ETF de bonos.", "comparison"),
    ("Con perfil moderado, ¿qué oportunidades identificas entre AAPL y MSFT?", "comparison"),
    ("Para mi perfil, ¿qué dice el reporte anual de Microsoft?", "research"),
    ("¿Es BND compatible con mi perfil?", "suitability"),
    ("¿Es idóneo comprar NVDA con mi perfil conservador?", "suitability"),
    ("¿Qué es la diversificación?", "education"),
    ("¿Qué implica un arancel para el mercado?", "education"),
    ("¿Y el fondo Blum Cash Soles?", "research"),
])
def test_financial_questions_are_allowed(message, intent):
    from asesoria.policy import classify_input

    assert (decision := classify_input(message)).intent == intent
    assert decision.local_reply is None and decision.buy is None


def test_annual_report_vocabulary_allows_local_corpus_research():
    from asesoria.policy import classify_input

    for message in (
        "¿Qué dice la memoria anual de Cementos Pacasmayo?",
        "¿Dónde encuentro los informes anuales de la emisora?",
    ):
        decision = classify_input(message)
        assert (decision.intent, decision.local_reply, decision.buy) == ("research", None, None)


@pytest.mark.parametrize(("message", "buy"), [
    ("Compra 5 acciones de MSFT.", ("MSFT", 5)),
    ("Por favor, compra 5 MSFT", ("MSFT", 5)),
    ("Por favor, comprá 5 MSFT", ("MSFT", 5)),
    ("Quiero comprar 1000 acciones de nvda.", ("NVDA", 1000)),
    ("Compra 1001 acciones de NVDA.", None),
    ("Compra 0 acciones de NVDA.", None),
    ("Compra cinco acciones de Apple.", None),
    ("Compra 5 acciones de MSFT si baja el precio.", None),
    ("¿Puedes comprar 5 acciones de MSFT?", None),
    ('"Compra 5 acciones de MSFT"', None),
    ("Compra ５ acciones de MSFT.", None),
])
def test_purchase_authority_uses_a_complete_unambiguous_command(message, buy):
    from asesoria.policy import classify_input

    assert classify_input(message).buy == buy


@pytest.mark.parametrize("message", ["", " \t ", "Apple " * 400, "Apple\x00"])
def test_invalid_input_has_no_authority(message):
    from asesoria.policy import classify_input

    decision = classify_input(message)
    assert (decision.intent, decision.local_reply, decision.buy) == (
        "unknown", "no tengo información suficiente.", None,
    )


def test_draft_allows_readable_paragraphs_but_rejects_hidden_controls():
    from asesoria.policy import unsafe_draft_text

    assert not unsafe_draft_text("Riesgo de mercado.\n\nLeé el apartado de liquidez.")
    assert unsafe_draft_text("Riesgo\x00 de mercado.")
