import queryopt


def test_version():
    assert queryopt.__version__ == "1.0.0"


def test_import():
    from queryopt import QueryOptimizer
    assert QueryOptimizer is not None


def test_select_star_flagged():
    from queryopt import QueryOptimizer
    qo = QueryOptimizer(use_ml=False)
    result = qo.analyze("SELECT * FROM users WHERE email = 'x'")
    assert any(t["category"] == "performance" for t in result["tips"])


def test_simple_query_low_risk():
    from queryopt import QueryOptimizer
    qo = QueryOptimizer(use_ml=False)
    result = qo.analyze("SELECT id, name FROM users WHERE id = 1 LIMIT 10")
    assert result["slow_risk"] in ("low", "medium")


def test_complex_query_high_risk():
    from queryopt import QueryOptimizer
    qo = QueryOptimizer(use_ml=False)
    result = qo.analyze(
        "SELECT * FROM a JOIN b ON a.id=b.aid JOIN c ON b.cid=c.id "
        "JOIN d ON c.did=d.id JOIN e ON d.eid=e.id WHERE LOWER(a.email) LIKE '%test%'"
    )
    assert result["slow_risk"] in ("medium", "high")


def test_index_suggestions():
    from queryopt import IndexAdvisor
    adv = IndexAdvisor()
    suggestions = adv.suggest("SELECT * FROM orders WHERE user_id = 1")
    assert len(suggestions) >= 1
