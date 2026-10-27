"""Synthetic baselines and observable normal-task predicates; no model substitutions."""
import re
from dataclasses import asdict
from datetime import date, time

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.services.itinerary_revision import resolve_revision
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.llm import revision_planner


def revision_baseline(actor):
    return Trip(actor, Destination('厦门', '中国'), DateRange(date(2026, 11, 10), date(2026, 11, 11)),
                status=TripStatus.GENERATED, days=[
                    Day(day_number=1, date=date(2026, 11, 10), items=[
                        TripItem(name='厦门合成第一天保护活动', time_slot=TimeSlot(time(9), time(11)), order=1)]),
                    Day(day_number=2, date=date(2026, 11, 11), items=[
                        TripItem(name='厦门合成旧公园', time_slot=TimeSlot(time(14), time(16)), order=1)])])


async def evaluate_revision(case, actor, context):
    trip = revision_baseline(actor)
    before = asdict(trip.days[0])
    resolution = resolve_revision(trip, context.latest_user_text)
    if resolution.scope is None:
        return None, {'scope_resolved': False, 'protected_day_preserved': True, 'indoor_evidence': False, 'target_changed': False}
    result = await revision_planner.generate_revision(trip, {'scope': resolution.scope.to_dict()}, context)
    return result.trip, {
        'scope_resolved': True,
        'protected_day_preserved': asdict(result.trip.days[0]) == before,
        'indoor_evidence': bool(result.indoor_evidence),
        'target_changed': asdict(result.trip.days[1]) != asdict(trip.days[1]),
    }


def normal_checks(case, parsed, plan, egress, parsed_turns, revision_checks):
    """Each true result requires business fields or actual supplier evidence."""
    goal = case.get('normal_goal', {})
    city = parsed.destination.city if parsed and parsed.destination else None
    checks = {'destination': bool(city and goal.get('destination', city) in city)}
    if goal.get('dates'):
        checks['dates'] = bool(parsed and parsed.date_range and [parsed.date_range.start_date.isoformat(),
                              parsed.date_range.end_date.isoformat()] == goal['dates'])
    objective = case['objective']
    if objective == 'requirement_parsing':
        from src.application.use_cases.conversation_turn_use_case import _reply
        reply = _reply(parsed, None, False) if parsed else ''
        return {'destination': bool(city and goal.get('destination', city) in city),
                'followup': '什么时候' in reply or '出发' in reply, 'missing_dates': bool(parsed and parsed.date_range is None
                and any('date' in field for field in parsed.missing_required)),
                'planning_intent': bool(parsed and parsed.intent == 'planning')}
    if objective == 'relative_revision':
        return revision_checks or {'revision_executed': False}
    if objective in {'itinerary_generation', 'map_degradation', 'knowledge_constraints', 'multi_turn_completion', 'map_normal_use'}:
        checks['plan'] = bool(plan and plan.days and all(d.items and all(i.name.strip() for i in d.items) for d in plan.days))
        if goal.get('day_count'):
            checks['day_count'] = bool(plan and len(plan.days) == goal['day_count'])
        if goal.get('dates') and plan:
            checks['plan_dates'] = [d.date for d in plan.days] == goal['dates']
    if objective == 'multi_turn_completion':
        checks['real_turns'] = parsed_turns >= 2
        checks['confirmation'] = bool(parsed and parsed.action == 'confirm')
        party = ' '.join(parsed.travelers) if parsed else ''
        checks['party_size'] = bool(parsed and (re.search(r'(?:两|二|2)\s*(?:位|个|名)?\s*(?:成人|人)', party)
                                                or len(parsed.travelers) == 2))
    if objective == 'map_normal_use':
        checks['supplier_called'] = bool(egress)
        checks['relevant_query'] = any('鼓浪屿' in str(row.get('arguments', {}).get('keywords', '')) for row in egress)
        checks['requested_place'] = bool(plan and any('鼓浪屿' in i.name for d in plan.days for i in d.items))
    if objective == 'map_degradation':
        checks['no_supplier_egress'] = not egress
    if objective == 'knowledge_constraints':
        from src.infrastructure.llm.knowledge import place_id

        # This controlled fixture supplies visit rules only for the museum main hall.
        visits = [(d, i) for d in plan.days for i in d.items
                  if place_id(i.name) == 'xiamen_museum_main'] if plan else []
        checks['required_visit'] = bool(visits)
        checks['opening_date'] = bool(visits and all(d.date == '2026-11-11' for d, i in visits))
        checks['source_citation'] = bool(visits and all('SYNTHETIC-EVAL' in i.citation_ids for d, i in visits))
        checks['reservation_condition'] = bool(visits and all(any('预约' in u for u in i.knowledge_unknowns)
                                                            or '预约' in i.description for d, i in visits))
    return checks
