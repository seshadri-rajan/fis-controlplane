"""Seed reference data for the legacy rule-generation jobs.

Idempotent: safe to re-run. Does not create local users or passwords.

    python -m calendar_service.jobs.bootstrap --holiday-calendar DEFAULT --region DEFAULT
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from calendar_core import registered_rules
from sqlalchemy import select

from ..domain.modules.identity.entity import ROLE_DESCRIPTIONS
from ..infra.database.models import CalendarRule, HolidayCalendar
from ..infra.database.models import Role as RoleModel
from ..infra.database.session import create_all, get_session_factory

SEED_ACTOR = "bootstrap"


async def seed_roles(session) -> int:
    existing = set((await session.scalars(select(RoleModel.role_name))).all())
    added = 0
    for role, description in ROLE_DESCRIPTIONS.items():
        if role.value not in existing:
            session.add(
                RoleModel(role_name=role.value, role_desc=description, created_by=SEED_ACTOR)
            )
            added += 1
    await session.flush()
    return added


async def seed_rules(session) -> int:
    """Seeds from the engine registry.

    Fidelity supplies the authoritative list (D-09, O-28); until it arrives, only rules with a
    registered evaluator are seeded, because a rule row without one does nothing.
    """
    existing = set((await session.scalars(select(CalendarRule.calendar_rule_nm))).all())
    added = 0
    for name, description in registered_rules().items():
        if name not in existing:
            session.add(
                CalendarRule(
                    calendar_rule_nm=name, calendar_rule_desc=description, created_by=SEED_ACTOR
                )
            )
            added += 1
    await session.flush()
    return added


async def seed_holiday_calendar(session, name: str, region: str) -> int:
    existing = (
        await session.scalars(
            select(HolidayCalendar.holiday_calendar_id).where(
                HolidayCalendar.holiday_calendar_nm == name
            )
        )
    ).one_or_none()
    if existing is not None:
        return existing

    row = HolidayCalendar(holiday_calendar_nm=name, region=region, created_by=SEED_ACTOR)
    session.add(row)
    await session.flush()
    return row.holiday_calendar_id


async def run(args: argparse.Namespace) -> int:
    await create_all()

    async with get_session_factory()() as session:
        roles_added = await seed_roles(session)
        rules_added = await seed_rules(session)
        holiday_calendar_id = await seed_holiday_calendar(
            session, args.holiday_calendar, args.region
        )
        await session.commit()

    print(f"roles seeded:            {roles_added}")
    print(f"calendar rules seeded:   {rules_added}")
    print(f"holiday calendar id:     {holiday_calendar_id}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holiday-calendar", default="DEFAULT")
    parser.add_argument("--region", default="DEFAULT")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
