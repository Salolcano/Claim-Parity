import pytest

CONTRACT = "contracts/claim_parity.py"
CLAIMS = "https://trust.example.dev/security"
TERMS = "https://legal.example.net/terms"
TOPICS = ["ENCRYPTS_AT_REST", "ENCRYPTS_IN_TRANSIT", "NO_DATA_SALE", "UPTIME_GUARANTEE"]
REQUIRED = ["UPTIME_GUARANTEE"]


def open_p(contract, pid="northwind", topics=None, required=None, claims=CLAIMS, terms=TERMS):
    return contract.open_pair(
        pid, "Northwind Cloud",
        TOPICS if topics is None else topics,
        REQUIRED if required is None else required,
        claims, terms,
    )


def fetched(available=(True, True), tag="a"):
    pages = [
        "Security page. All customer data is encrypted at rest and in transit. We never sell customer data to anyone.",
        "Terms of service. Customer data is encrypted in transit. We may sell aggregated customer data to partners. The service is provided without any uptime guarantee.",
    ]
    return [
        {"source_index": i, "url": [CLAIMS, TERMS][i], "host": [CLAIMS, TERMS][i].split("/")[2],
         "available": ok, "content": pages[i] if ok else "", "sha256": ("%s%063x" % (tag, i + 1)) if ok else ""}
        for i, ok in enumerate(available)
    ]


def cell(doc, topic, stance, quote=""):
    return {"document": doc, "topic": topic, "stance": stance, "quote": quote}


def parity_of(contract, claims_terms, topics=TOPICS):
    """claims_terms: {topic: (claims_stance, terms_stance)}; missing topics are SILENT/SILENT."""
    cells = []
    for t in topics:
        a, b = claims_terms.get(t, ("SILENT", "SILENT"))
        cells.append(cell(0, t, a, "quote a long enough" if a in ("AFFIRMS", "DENIES") else ""))
        cells.append(cell(1, t, b, "quote b long enough" if b in ("AFFIRMS", "DENIES") else ""))
    return contract._parity(cells, topics)


def script(contract, monkeypatch, *parities, available=(True, True), tags=None):
    queue, tag_queue = list(parities), list(tags or [])
    monkeypatch.setattr(contract, "_snapshot", lambda p: fetched(available, tag_queue.pop(0) if tag_queue else "a"))
    monkeypatch.setattr(contract, "_judge", lambda p, f: queue.pop(0))


ALL_OK = {"ENCRYPTS_AT_REST": ("AFFIRMS", "AFFIRMS"), "ENCRYPTS_IN_TRANSIT": ("AFFIRMS", "AFFIRMS"),
          "NO_DATA_SALE": ("AFFIRMS", "AFFIRMS"), "UPTIME_GUARANTEE": ("DENIES", "DENIES")}


# ----------------------------------------------------------------- opening


def test_open_and_duplicate_rejected(direct_deploy):
    contract = direct_deploy(CONTRACT)
    assert open_p(contract) == "northwind"
    assert contract.list_pairs() == ["northwind"]
    assert set(TOPICS) <= set(contract.get_catalog())
    with pytest.raises(Exception):
        open_p(contract)


def test_topic_and_required_validation(direct_deploy):
    contract = direct_deploy(CONTRACT)
    nine = list(contract.get_catalog())[:9]
    for kwargs in (
        {"topics": []},
        {"topics": ["TELEPORTATION"]},
        {"topics": ["NO_DATA_SALE", "NO_DATA_SALE"]},
        {"topics": nine},
        {"required": ["BREACH_NOTICE"]},  # not among chosen topics
    ):
        with pytest.raises(Exception):
            open_p(contract, "bad-topics", **kwargs)
    assert open_p(contract, "lowercase-ok", ["no_data_sale"], []) == "lowercase-ok"


def test_document_validation(direct_deploy):
    contract = direct_deploy(CONTRACT)
    with pytest.raises(Exception):
        open_p(contract, "plain-http", claims="http://trust.example.dev/x")
    with pytest.raises(Exception):
        open_p(contract, "local-doc", claims="https://localhost/x")
    with pytest.raises(Exception):
        open_p(contract, "same-family", claims="https://a.example.com/x", terms="https://b.example.com/y")
    with pytest.raises(Exception):
        open_p(contract, "same-family-uk", claims="https://a.acme.co.uk/x", terms="https://b.acme.co.uk/y")


# ------------------------------------------------------------------ checks


def test_contradiction_gaps_and_consistency_are_all_reported(direct_deploy, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    p = parity_of(contract, {
        "ENCRYPTS_AT_REST": ("AFFIRMS", "SILENT"),
        "ENCRYPTS_IN_TRANSIT": ("AFFIRMS", "AFFIRMS"),
        "NO_DATA_SALE": ("AFFIRMS", "DENIES"),
        "UPTIME_GUARANTEE": ("SILENT", "DENIES"),
    })
    script(contract, monkeypatch, p)
    check = contract.check_pair("northwind")
    assert check["classification"] == "CONTRADICTION" and check["contradictions"] == ["NO_DATA_SALE"]
    assert {(g["topic"], g["kind"]) for g in check["gaps"]} == {("ENCRYPTS_AT_REST", "ONLY_IN_CLAIMS"), ("UPTIME_GUARANTEE", "ONLY_IN_TERMS")}
    status = {e["topic"]: e["status"] for e in check["parity"]}
    assert status["ENCRYPTS_IN_TRANSIT"] == "CONSISTENT"
    view = contract.get_parity("northwind")
    assert view["consistent"] is False and view["status"] == "CONTRADICTION" and len(view["receipt"]) == 64


def test_full_parity_is_consistent(direct_deploy, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    script(contract, monkeypatch, parity_of(contract, ALL_OK))
    assert contract.check_pair("northwind")["classification"] == "CONSISTENT"
    assert contract.get_parity("northwind")["consistent"] is True


def test_absence_is_a_gap_only_for_required_topics(direct_deploy, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract, "strict-pair")
    open_p(contract, "relaxed-pair", required=[])
    both_silent = dict(ALL_OK, UPTIME_GUARANTEE=("SILENT", "SILENT"))
    script(contract, monkeypatch, parity_of(contract, both_silent), parity_of(contract, both_silent))
    strict = contract.check_pair("strict-pair")
    assert strict["classification"] == "GAP" and strict["gaps"] == [{"topic": "UPTIME_GUARANTEE", "kind": "ABSENT"}]
    assert contract.check_pair("relaxed-pair")["classification"] == "CONSISTENT"


def test_priority_contradiction_over_unresolved_over_gap(direct_deploy):
    contract = direct_deploy(CONTRACT)
    v = contract._verdict(parity_of(contract, {"NO_DATA_SALE": ("AFFIRMS", "DENIES"), "ENCRYPTS_AT_REST": ("UNCLEAR", "AFFIRMS"), "ENCRYPTS_IN_TRANSIT": ("AFFIRMS", "SILENT")}), REQUIRED)
    assert v["classification"] == "CONTRADICTION"
    v = contract._verdict(parity_of(contract, {"ENCRYPTS_AT_REST": ("UNCLEAR", "AFFIRMS"), "ENCRYPTS_IN_TRANSIT": ("AFFIRMS", "SILENT")}), REQUIRED)
    assert v["classification"] == "INCONCLUSIVE" and v["unresolved"] == ["ENCRYPTS_AT_REST"]
    v = contract._verdict(parity_of(contract, {"ENCRYPTS_IN_TRANSIT": ("AFFIRMS", "SILENT")}), [])
    assert v["classification"] == "GAP"


def test_unavailable_document_skips_model_and_allows_retry(direct_deploy, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    monkeypatch.setattr(contract, "_snapshot", lambda p: fetched((True, False)))
    monkeypatch.setattr(contract, "_judge", lambda *a: (_ for _ in ()).throw(AssertionError("model must not run")))
    first = contract.check_pair("northwind")
    assert first["classification"] == "SOURCE_UNAVAILABLE" and first["parity"] == [] and first["fingerprint"] == ""
    script(contract, monkeypatch, parity_of(contract, ALL_OK))
    assert contract.check_pair("northwind")["classification"] == "CONSISTENT"


def test_recheck_requires_changed_documents_unless_retryable(direct_deploy, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    p = parity_of(contract, ALL_OK)
    script(contract, monkeypatch, p, p, p, tags=["a", "a", "b"])
    contract.check_pair("northwind")
    with pytest.raises(Exception):  # same bytes, last result was final-quality
        contract.check_pair("northwind")
    second = contract.check_pair("northwind")  # changed bytes
    assert second["check"] == 2 and second["fingerprint"] != contract.get_pair("northwind")["checks"][0]["fingerprint"]


def test_inconclusive_may_retry_on_identical_documents(direct_deploy, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    unclear = parity_of(contract, dict(ALL_OK, NO_DATA_SALE=("UNCLEAR", "AFFIRMS")))
    script(contract, monkeypatch, unclear, parity_of(contract, ALL_OK))
    assert contract.check_pair("northwind")["classification"] == "INCONCLUSIVE"
    assert contract.check_pair("northwind")["classification"] == "CONSISTENT"


def test_history_is_compacted_and_capped(direct_deploy, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    p = parity_of(contract, {"NO_DATA_SALE": ("AFFIRMS", "DENIES")})
    script(contract, monkeypatch, *[p] * 7, tags=list("abcdefg"))
    for _ in range(6):
        contract.check_pair("northwind")
    history = contract.get_pair("northwind")["checks"]
    assert len(history) == 6 and "claims_quote" in history[-1]["parity"][0] and "claims_quote" not in history[0]["parity"][0]
    with pytest.raises(Exception):
        contract.check_pair("northwind")


def test_receipts_differ_with_content(direct_deploy, monkeypatch):
    a, b = direct_deploy(CONTRACT), direct_deploy(CONTRACT)
    for c, mapping in ((a, ALL_OK), (b, dict(ALL_OK, NO_DATA_SALE=("AFFIRMS", "DENIES")))):
        open_p(c)
        script(c, monkeypatch, parity_of(c, mapping))
    assert a.check_pair("northwind")["receipt"] != b.check_pair("northwind")["receipt"]


# ------------------------------------------------------------------ retire


def test_retire_rules(direct_vm, direct_deploy, direct_alice, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    owner = direct_vm.sender
    direct_vm.sender = direct_alice
    with pytest.raises(Exception):
        contract.retire_pair("northwind")
    direct_vm.sender = owner
    assert contract.retire_pair("northwind") == "RETIRED"
    script(contract, monkeypatch, parity_of(contract, ALL_OK))
    with pytest.raises(Exception):
        contract.check_pair("northwind")
    with pytest.raises(Exception):
        contract.retire_pair("northwind")


def test_anyone_can_check_and_unknown_pair_rejected(direct_vm, direct_deploy, direct_alice, monkeypatch):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    direct_vm.sender = direct_alice
    script(contract, monkeypatch, parity_of(contract, ALL_OK))
    assert contract.check_pair("northwind")["classification"] == "CONSISTENT"
    with pytest.raises(Exception):
        contract.get_parity("missing-one")


def test_unchecked_pair_reports_not_consistent(direct_deploy):
    contract = direct_deploy(CONTRACT)
    open_p(contract)
    view = contract.get_parity("northwind")
    assert view["status"] == "UNCHECKED" and view["consistent"] is False and view["checks"] == 0


# ---------------------------------------------------- comparison (_parity)


def test_every_stance_combination(direct_deploy):
    contract = direct_deploy(CONTRACT)
    expected = {
        ("AFFIRMS", "AFFIRMS"): ("CONSISTENT", "AFFIRMS"), ("DENIES", "DENIES"): ("CONSISTENT", "DENIES"),
        ("AFFIRMS", "DENIES"): ("CONTRADICTION", ""), ("DENIES", "AFFIRMS"): ("CONTRADICTION", ""),
        ("AFFIRMS", "SILENT"): ("ONLY_IN_CLAIMS", "AFFIRMS"), ("DENIES", "SILENT"): ("ONLY_IN_CLAIMS", "DENIES"),
        ("SILENT", "AFFIRMS"): ("ONLY_IN_TERMS", "AFFIRMS"), ("SILENT", "DENIES"): ("ONLY_IN_TERMS", "DENIES"),
        ("SILENT", "SILENT"): ("ABSENT", ""),
    }
    for stances in ("AFFIRMS", "DENIES", "SILENT", "UNCLEAR"):
        for other in ("AFFIRMS", "DENIES", "SILENT", "UNCLEAR"):
            entry = parity_of(contract, {"NO_DATA_SALE": (stances, other)}, ["NO_DATA_SALE"])[0]
            if "UNCLEAR" in (stances, other):
                assert entry["status"] == "UNRESOLVED"  # the other side's stance is irrelevant
            else:
                assert (entry["status"], entry["position"]) == expected[(stances, other)]


# ---------------------------------------------- evidence binding (_clean)

KEYS = ["NO_DATA_SALE", "UPTIME_GUARANTEE"]


def clean(contract, raw, available=(True, True)):
    return contract._clean(raw, fetched(available), KEYS)


def find(cells, doc, topic):
    return [c for c in cells if c["document"] == doc and c["topic"] == topic][0]


def test_verified_quotes_survive_and_omissions_are_unclear(direct_deploy):
    contract = direct_deploy(CONTRACT)
    raw = '```json\n{"cells":[{"document":0,"topic":"no_data_sale","stance":"affirms","quote":"We NEVER sell customer data to anyone"},{"document":1,"topic":"NO_DATA_SALE","stance":"DENIES","quote":"We may sell aggregated customer data to partners."},{"document":0,"topic":"UPTIME_GUARANTEE","stance":"SILENT"}]}\n```'
    cells = clean(contract, raw)
    assert len(cells) == 4
    assert find(cells, 0, "NO_DATA_SALE")["stance"] == "AFFIRMS" and find(cells, 1, "NO_DATA_SALE")["stance"] == "DENIES"
    assert find(cells, 0, "UPTIME_GUARANTEE")["stance"] == "SILENT"
    assert find(cells, 1, "UPTIME_GUARANTEE")["stance"] == "UNCLEAR"


def test_bad_claims_degrade_to_unclear(direct_deploy):
    contract = direct_deploy(CONTRACT)
    cases = [
        cell(1, "NO_DATA_SALE", "DENIES", "we sell everything to everyone always"),  # fabricated
        cell(1, "NO_DATA_SALE", "DENIES", "We never sell customer data to anyone"),  # exists only in doc 0
        cell(1, "NO_DATA_SALE", "DENIES", "ay sell aggregated customer data to partner"),  # partial tokens
        cell(1, "NO_DATA_SALE", "DENIES", "sell"),  # too short to bind
        cell(1, "NO_DATA_SALE", "AFFIRMS", ""),  # no quote
        cell(1, "NO_DATA_SALE", "MAYBE", "We may sell aggregated customer data to partners"),
    ]
    for bad in cases:
        assert find(clean(contract, {"cells": [bad]}), 1, "NO_DATA_SALE")["stance"] == "UNCLEAR"


def test_duplicates_unknown_topics_and_bool_index(direct_deploy):
    contract = direct_deploy(CONTRACT)
    good = cell(0, "NO_DATA_SALE", "AFFIRMS", "We never sell customer data to anyone")
    cells = clean(contract, {"cells": [good, dict(good), cell(0, "TELEPORT", "AFFIRMS", "x"), cell(True, "UPTIME_GUARANTEE", "SILENT")]})
    assert find(cells, 0, "NO_DATA_SALE")["stance"] == "UNCLEAR"  # duplicated -> ambiguous
    assert find(cells, 0, "UPTIME_GUARANTEE")["stance"] == "UNCLEAR"  # bool index ignored
    assert len(cells) == 4


def test_malformed_output_never_fakes_parity_or_gaps(direct_deploy):
    contract = direct_deploy(CONTRACT)
    for raw in ("no json", "{broken", "", None, [1], {"cells": "x"}, {"cells": [1, None, "a"]}):
        cells = clean(contract, raw)
        assert {c["stance"] for c in cells} == {"UNCLEAR"}
        assert contract._verdict(contract._parity(cells, KEYS), [])["classification"] == "INCONCLUSIVE"


def test_unavailable_document_cannot_support_a_claim(direct_deploy):
    contract = direct_deploy(CONTRACT)
    raw = {"cells": [cell(1, "NO_DATA_SALE", "DENIES", "We may sell aggregated customer data to partners")]}
    assert find(clean(contract, raw, (True, False)), 1, "NO_DATA_SALE")["stance"] == "UNCLEAR"


def test_clean_is_idempotent(direct_deploy):
    contract = direct_deploy(CONTRACT)
    raw = {"cells": [cell(0, "NO_DATA_SALE", "AFFIRMS", "We never sell customer data to anyone"), cell(1, "NO_DATA_SALE", "DENIES", "We may sell aggregated customer data to partners")]}
    once = clean(contract, raw)
    assert clean(contract, {"cells": once}) == once
