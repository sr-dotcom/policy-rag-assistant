from src.pipeline.scope import GREETING_RESPONSE, REDIRECT_CATALOG, classify_query_scope


def test_classify_greeting():
    label, _, _ = classify_query_scope("hello")
    assert label == "greeting"


def test_classify_oos_financial_aid():
    label, msg, key = classify_query_scope("how do I apply for financial aid?")
    assert label == "out_of_scope_refusal"
    assert key == "financial_aid"


def test_classify_allowed():
    label, _, _ = classify_query_scope("what is the GPA requirement for graduation?")
    assert label == "allowed"


def test_greeting_response_not_empty():
    assert "UNC Charlotte" in GREETING_RESPONSE


def test_redirect_catalog_has_isso():
    assert "isso" in REDIRECT_CATALOG
