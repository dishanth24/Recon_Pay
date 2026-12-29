import json
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.config import REPO_ROOT
from app.db import Base, build_engine
from app.models.catalog import AgentAction
from app.services.planning_service import run_trace_and_plan_for_action
from app.services.seed import seed_grocery_if_empty


@pytest.fixture()
def seeded_session(tmp_path) -> Generator[sessionmaker[Session], None, None]:
    db_file = tmp_path / "test_demo_engine.db"
    eng = build_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autocommit=False, autoflush=False, class_=Session)
    with TestSession() as db:
        seed_grocery_if_empty(db)
    yield TestSession
    eng.dispose()


def test_demo_json_exact_match_through_real_seeded_db(seeded_session) -> None:
    demo = json.loads((Path(REPO_ROOT) / "sample-data" / "demo.json").read_text(encoding="utf-8"))
    expected = demo["expected"]

    with seeded_session() as db:
        err_action = db.execute(
            select(AgentAction).where(AgentAction.action_code == "ACT-001")
        ).scalar_one()

        plan = run_trace_and_plan_for_action(db, err_action.id)

        assert plan.affected_count == expected["affected"]  # 4
        assert plan.excluded_count == expected["excluded"]  # 3
        assert plan.review_count == 0
        assert plan.total_refund_paise == expected["total_refund_rs"] * 100  # 24000 paise = Rs 240
        assert len(plan.plan_hash) == 64

        # Verify each individual order matches demo.json expected refund exactly.
        by_order_num = {line.order_number: line for line in plan.lines}
        for spec in demo["orders"]:
            order_num = f"ORD-{int(spec['id']):04d}"
            line = by_order_num[order_num]
            assert line.calculated_refund_paise == int(spec["expect_refund_rs"]) * 100, (
                f"{order_num}: got {line.calculated_refund_paise}, expected {spec['expect_refund_rs'] * 100}"
            )
            assert len(line.breakdown) >= 1

        # Verify genuine price rise order #7 was excluded by ticket proof (not hardcoded boolean).
        assert by_order_num["ORD-0007"].disposition == "excluded"
        assert by_order_num["ORD-0007"].reason_code == "genuine_rise_with_ticket"
        # Verify cancelled order #5 excluded.
        assert by_order_num["ORD-0005"].disposition == "excluded"
        assert by_order_num["ORD-0005"].reason_code == "cancelled"
        # Verify before-error order #1 excluded.
        assert by_order_num["ORD-0001"].disposition == "excluded"
        assert by_order_num["ORD-0001"].reason_code == "before_error"
        # Verify old cart after rollback order #6 INCLUDED.
        assert by_order_num["ORD-0006"].disposition == "affected"
        assert by_order_num["ORD-0006"].reason_code == "old_cart_after_rollback"
