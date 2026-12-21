from evals.run_evals import check_case

RESPONSE = {
    "answer": "Revenue in March 2025 was 1,234.50 USD.",
    "agents": ["coordinator", "analyst_agent"],
    "tools": ["transfer_to_agent", "query_metric"],
}


def test_passing_case():
    case = {"expect_agent": "analyst_agent", "expect_tools": ["query_metric"],
            "must_contain": ["usd"]}
    assert check_case(case, RESPONSE) == []


def test_failing_checks_are_reported():
    case = {"expect_agent": "definitions_agent", "forbid_tools": ["query_metric"],
            "must_contain_any": ["not available"]}
    assert len(check_case(case, RESPONSE)) == 3
