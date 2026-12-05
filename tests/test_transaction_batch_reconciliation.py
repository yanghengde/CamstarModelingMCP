import asyncio
import json
from unittest.mock import AsyncMock

from tools import component_issue_plans, production_verification


def test_transaction_batch_keeps_unverified_item_independent(monkeypatch):
    production = AsyncMock(return_value='{"transaction_verified": true, "state": "history_committed"}')
    material = AsyncMock(return_value='{"verified_success": true, "state": "unknown"}')
    monkeypatch.setattr(production_verification, 'verify_production_transaction', production)
    monkeypatch.setattr(component_issue_plans, 'reconcile_component_issue', material)
    digest = 'a' * 64
    plans = [
        {'kind': 'production', 'plan_id': '1' * 32, 'plan_digest': digest},
        {'kind': 'component_issue', 'plan_id': '2' * 32, 'plan_digest': digest},
    ]
    outcome = json.loads(asyncio.run(production_verification.reconcile_transaction_batch(plans)))
    assert [item['verified'] for item in outcome['results']] == [True, False]
    assert outcome['all_verified'] is False and outcome['mes_write_performed'] is False
    production.assert_awaited_once_with('1' * 32, digest)
    material.assert_awaited_once_with('2' * 32, digest)


def test_transaction_batch_rejects_duplicates_before_reconciliation(monkeypatch):
    verifier = AsyncMock()
    monkeypatch.setattr(production_verification, 'verify_production_transaction', verifier)
    plan = {'kind': 'production', 'plan_id': '1' * 32, 'plan_digest': 'a' * 64}
    outcome = json.loads(asyncio.run(production_verification.reconcile_transaction_batch([plan, plan])))
    assert outcome['results'] == [] and outcome.get('error')
    verifier.assert_not_awaited()
