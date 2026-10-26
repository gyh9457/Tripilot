"""Fixed, opt-in Xiamen HTTP/ARQ acceptance; never imported by the application.

Default is an offline plan. See API_ACCEPTANCE.md before --execute. Supplier calls,
authentication, SQL admission and quota remain production implementations.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

TERMINAL = {'succeeded', 'failed', 'timed_out', 'interrupted', 'cancelled'}
TIMEOUTS = {'MODEL_TIMEOUT_SECONDS': '300', 'PLANNING_PARSE_TIMEOUT_SECONDS': '350',
            'PLANNING_JOB_TIMEOUT_SECONDS': '900'}
STEP_SECONDS = 1850  # 350 parse + 600 queue + 900 job
CLEANUP_SECONDS = 180
WALL_SECONDS = 5400
CALL_CEILING = 96
REDIS_CHECK_SECONDS = 5
RESOURCE_CLOSE_SECONDS = 2
READINESS_SECONDS = 90
# At most 9 turns: initial + one confirmation, full, partial, two explanations,
# two clarifications, interrupted partial. No automatic failure retry.
TURN_RESERVES = {'initial': 19, 'initial_confirmation': 19, 'full': 19,
                 'partial': 8, 'partial_interruption': 8, 'saved_explanation': 1,
                 'closed_clarification': 8, 'accessibility_clarification': 19}
SCENARIOS = ('initial', 'full', 'partial', 'refresh', 'saved_explanation',
             'current_explanation', 'closed_clarification', 'accessibility_clarification',
             'partial_interruption')
INITIAL = ('请为2名成人规划2026年10月27日至28日厦门2天行程，中等预算、适中节奏，'
           '喜欢历史与园林，必须参观厦门市博物馆主馆、厦门园林植物园、菽庄花园、胡里山炮台。'
           '没有硬性无障碍要求。请核对官方资料，预约名额及无证据的条件明确待确认。'
           '信息已确认，请立即生成完整行程。')
FULL = '重新规划整个行程'
CLOSED = ('2名成人2026年10月26日仅一天游厦门，中等预算、适中节奏。'
          '必须进入厦门市博物馆主馆参观，日期及景点都不能改变。确认生成行程。')
ACCESS = ('2名成人2026年10月27日至28日游厦门，中等预算、适中节奏。'
          '必须去厦门市博物馆主馆、厦门园林植物园、菽庄花园、胡里山炮台，'
          '必须确保全程轮椅通行，不能接受待确认或未知的无障碍条件。确认生成。')


class Stop(RuntimeError):
    """Safe reportable reason; never include credentials or driver exceptions."""


def require(condition, reason):
    if not condition:
        raise Stop(reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    default=str).encode()).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w') as stream:
        os.chmod(temporary, 0o600)
        json.dump(value, stream, ensure_ascii=False, indent=2, default=str)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


class Manifest:
    def __init__(self, directory, data):
        self.directory, self.data = Path(directory), data

    @classmethod
    def create(cls, directory, admin_id):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        require(not (directory / 'manifest.json').exists(), 'manifest exists; use --cleanup')
        obj = cls(directory, {'schema': 1, 'run_id': str(uuid4()), 'admin_id': admin_id,
                             'created_at': datetime.now(UTC).isoformat(),
                             'conversations': {}, 'operations': {}, 'trips': {},
                             'steps': {s: {'status': 'NOT_COVERED'} for s in SCENARIOS},
                             'map_lane': 'fixed_unavailable', 'dollar_price': 'unknown'})
        obj.save()
        atomic_json(directory / 'call-budget.json', {'run_id': obj.data['run_id'],
            'admin_id': admin_id, 'day': datetime.now(UTC).date().isoformat(),
            'deadline': time.time() + WALL_SECONDS - CLEANUP_SECONDS,
            'limit': CALL_CEILING, 'used': 0, 'operations': {}})
        return obj

    @classmethod
    def load(cls, directory):
        return cls(directory, json.loads((Path(directory) / 'manifest.json').read_text()))

    def save(self):
        atomic_json(self.directory / 'manifest.json', self.data)

    def require(self, kind, identifier):
        require(identifier in self.data[kind], f'unowned {kind} ID')
        return self.data[kind][identifier]

    def conversation(self, label):
        identifier = str(uuid4())
        self.data['conversations'][identifier] = {'label': label}
        self.save()
        return identifier

    def operation(self, conversation, label, text):
        self.require('conversations', conversation)
        identifier = str(uuid4())
        self.data['operations'][identifier] = {'conversation_id': conversation, 'label': label,
                                              'text': text, 'states': []}
        self.save()  # Durable intent MUST precede any HTTP request.
        return identifier

    def artifact(self, name, value):
        atomic_json(self.directory / f'{name}.json', value)


def drained(row):
    return row is None or (row['state'] in TERMINAL and not row['permits'])


def validate_base_url(url):
    parsed = urlsplit(url)
    require(parsed.scheme == 'http' and parsed.hostname in {'127.0.0.1', '::1'}
            and parsed.port is not None and not parsed.username and not parsed.password
            and not parsed.path and not parsed.query and not parsed.fragment,
            'API must be an explicit literal loopback HTTP origin')


class Budget:
    def __init__(self, baseline, started):
        self.baseline, self.started = baseline, started

    def check(self, current, reserve, now):
        require(current['day'] == self.baseline['day'], 'UTC day changed; stop this run')
        spent = max(current['user'] - self.baseline['user'],
                    current['global'] - self.baseline['global'])
        require(0 <= spent and spent + reserve <= CALL_CEILING, 'task call budget exhausted')
        require(min(current['user_remaining'], current['global_remaining']) >= reserve,
                'normal daily quota insufficient')
        require(now + STEP_SECONDS + CLEANUP_SECONDS <= self.started + WALL_SECONDS,
                'wallclock reserve insufficient')


def assert_requested_scope(snapshot, day_number, period, reported):
    # Derive the exemption from the request and frozen baseline, never from server IDs.
    require(period in {'morning', 'afternoon'}, 'unsupported requested scope')
    lower, upper = (360, 720) if period == 'morning' else (720, 1080)
    day = next(d for d in snapshot['days'] if d['day_number'] == day_number)
    targets = []
    for item in day['items']:
        if item['type'] in {'hotel', 'accommodation', 'lodging'}:
            continue
        try:
            start, end = [sum(int(part) * factor for part, factor in
                zip(value.split(':'), (60, 1, 1 / 60), strict=False))
                for value in (item['start_time'], item['end_time'])]
        except (TypeError, ValueError, AttributeError):
            raise Stop('invalid baseline time for requested scope') from None
        require(0 <= start < end <= 1440, 'invalid baseline interval for requested scope')
        if start < upper and end > lower:
            require(start >= lower and end <= upper, 'baseline crosses requested scope')
            targets.append(item['id'])
    require(targets, 'empty requested scope')
    expected = {'day_id': day['id'], 'day_number': day_number, 'date': day['date'], 'period': period,
        'target_item_ids': targets,
        'protected_item_ids': [i['id'] for d in snapshot['days'] for i in d['items'] if i['id'] not in targets],
        'protected_day_ids': [d['id'] for d in snapshot['days'] if d['id'] != day['id']]}
    require(all(reported.get(key) == value for key, value in expected.items()),
            'server scope differs from requested scope')
    require(not any(reported.get(k) for k in ('indoor_required', 'hotel_replacement',
        'deletion_requested', 'excluded_item_names', 'excluded_poi_ids')), 'server flags broaden requested scope')
    return expected


def assert_outside_scope(before, after, scope):
    targets = set(scope['target_item_ids'])
    for snapshot in (before, after):
        for day in snapshot['days']:
            orders = [item.get('order') for item in day['items']]
            require(all(type(value) is int and value >= 0 for value in orders) and
                    all(left < right for left, right in pairwise(orders)),
                    'outside scope invalid displayed item order')
    require([day['day_number'] for day in before['days']] ==
            [day['day_number'] for day in after['days']], 'outside scope days changed')

    def content(day, item):
        return (day['day_number'], {k: v for k, v in item.items() if k != 'order'}
                if day['day_number'] == scope['day_number'] else item)

    protected = {item['id']: content(day, item)
                 for day in before['days'] for item in day['items'] if item['id'] not in targets}
    actual = {item['id']: content(day, item)
              for day in after['days'] for item in day['items']}
    require(all(actual.get(key) == value for key, value in protected.items()),
            'outside scope content/identity/evidence/unknowns changed')
    for day in before['days']:
        changed = next(d for d in after['days'] if d['day_number'] == day['day_number'])
        if day['day_number'] != scope['day_number']:
            require(changed == day, 'outside scope day changed')
        else:
            require({k: v for k, v in day.items() if k not in {'items', 'cover_image'}} ==
                    {k: v for k, v in changed.items() if k not in {'items', 'cover_image'}},
                    'outside scope edited day identity/date changed')
            require([item['id'] for item in day['items'] if item['id'] in protected] ==
                    [item['id'] for item in changed['items'] if item['id'] in protected],
                    'outside scope protected relative order changed')


def canonical_days(days):
    # Stored snapshots omit empty optional evidence arrays; the public DTO returns [].
    days = json.loads(json.dumps(days))
    for day in days:
        for item in day['items']:
            item.setdefault('knowledge_evidence', [])
            item.setdefault('knowledge_unknowns', [])
    return days


class Audit:
    """Read-only exact-ID SQL checks; no expire, reconcile, account or quota writes."""
    def __init__(self, manifest: Manifest | None = None):
        from src.infrastructure.persistence.database import get_session_factory
        self.factory = get_session_factory()
        self.manifest = manifest
        self.admin_id = None
        self.version = None

    async def identity(self):
        from src.infrastructure.config import settings
        from src.infrastructure.persistence.models import UserModel
        ids = {UUID(x.strip()) for x in settings.knowledge_eval_admin_user_ids.split(',') if x.strip()}
        require(len(ids) == 1, 'exactly one configured admin UUID required')
        identifier = next(iter(ids))
        async with self.factory() as session:
            user = await session.get(UserModel, identifier)
            require(user is not None and user.is_active, 'configured admin is not active')
            assert user is not None
            require(self.admin_id in {None, str(identifier)} and
                    self.version in {None, user.token_version}, 'admin identity/token_version changed')
            self.admin_id, self.version = str(identifier), user.token_version
        if self.manifest:
            require(self.admin_id == self.manifest.data['admin_id'], 'manifest admin mismatch')
            require(self.version == self.manifest.data['token_version'], 'manifest token_version changed')
        return self.admin_id

    async def token(self):
        from src.infrastructure.auth.jwt import JWTTokenService
        await self.identity()
        assert self.version is not None
        return JWTTokenService().create_access_token(UUID(self.admin_id), self.version, minutes=15)

    async def quota(self):
        from src.infrastructure.config import settings
        from src.infrastructure.persistence.models import ModelQuotaModel
        day = datetime.now(UTC).date()
        async with self.factory() as session:
            user = await session.get(ModelQuotaModel, (day, self.admin_id))
            global_ = await session.get(ModelQuotaModel, (day, 'global'))
            used, total = user.used if user else 0, global_.used if global_ else 0
        return {'day': str(day), 'user': used, 'global': total,
                'user_remaining': max(0, settings.model_user_daily_limit - used),
                'global_remaining': max(0, settings.model_global_daily_limit - total)}

    async def absent(self, kind, identifier):
        from src.infrastructure.persistence.models import ConversationModel, PlanningOperationModel
        model = ConversationModel if kind == 'conversations' else PlanningOperationModel
        async with self.factory() as session:
            require(await session.get(model, UUID(identifier)) is None, 'preallocated UUID already exists')

    async def operation(self, identifier):
        assert self.manifest is not None
        from sqlalchemy import select
        from sqlmodel import col

        from src.infrastructure.persistence.models import (
            ConversationModel,
            PlanningExternalPermit,
            PlanningOperationModel,
            PlanningRunModel,
            TripModel,
        )
        expected = self.manifest.require('operations', identifier)
        async with self.factory() as session:
            op = await session.get(PlanningOperationModel, UUID(identifier))
            if op is None:
                return None
            require(str(op.user_id) == self.admin_id and
                    str(op.conversation_id) == expected['conversation_id'], 'operation ownership mismatch')
            conversation = await session.get(ConversationModel, op.conversation_id)
            require(conversation is not None and str(conversation.user_id) == self.admin_id,
                    'conversation ownership mismatch')
            if op.trip_id:
                trip = await session.get(TripModel, op.trip_id)
                require(trip is not None and trip.user_id == op.user_id and
                        trip.conversation_id == op.conversation_id, 'trip ownership mismatch')
                self.manifest.data['trips'][str(op.trip_id)] = {'conversation_id': str(op.conversation_id)}
            run = await session.get(PlanningRunModel, op.run_id) if op.run_id else None
            require(run is None or (run.operation_id == op.operation_id and run.trip_id == op.trip_id),
                    'run relationship mismatch')
            permits = (await session.execute(select(PlanningExternalPermit).where(
                col(PlanningExternalPermit.operation_id) == op.operation_id))).scalars().all()
            row = {'operation_id': identifier, 'state': op.state, 'trip_id': str(op.trip_id) if op.trip_id else None,
                   'run_id': str(op.run_id) if op.run_id else None, 'owner': op.owner_instance,
                   'run_owner': run.owner_instance if run else None, 'run_state': run.state if run else None,
                   'result_version_id': str(op.result_version_id) if op.result_version_id else None,
                   'revision': op.revision, 'no_change': op.no_change,
                   'permits': [{'id': str(p.token), 'kind': p.kind, 'owner': p.owner_instance} for p in permits]}
        if not expected['states'] or expected['states'][-1] != row:
            expected['states'].append(row)
        self.manifest.save()
        return row

    async def versions(self, trip_id):
        assert self.manifest is not None
        from sqlalchemy import select
        from sqlmodel import col

        from src.infrastructure.persistence.models import ItineraryVersionModel, TripModel
        self.manifest.require('trips', trip_id)
        async with self.factory() as session:
            trip = await session.get(TripModel, UUID(trip_id))
            require(trip is not None and str(trip.user_id) == self.admin_id and
                    str(trip.conversation_id) == self.manifest.data['trips'][trip_id]['conversation_id'],
                    'version trip ownership mismatch')
            rows = (await session.execute(select(ItineraryVersionModel).where(
                col(ItineraryVersionModel.trip_id) == UUID(trip_id)).order_by(col(ItineraryVersionModel.sequence)))).scalars().all()
            from src.infrastructure.persistence.itinerary_versions import version_dict
            return [version_dict(v) for v in rows]

    async def capacity_available(self):
        from sqlalchemy import func, select
        from sqlmodel import col

        from src.domain.interfaces.planning_operations import ACTIVE_STATES
        from src.infrastructure.config import settings
        from src.infrastructure.persistence.models import PlanningOperationModel
        snapshot = await self.capacity()
        for kind, limit in [('active', settings.planning_active_limit),
                            ('running', settings.planning_execution_limit),
                            ('model', settings.planning_model_limit)]:
            require(snapshot[kind] < limit, 'shared SQL capacity unavailable')
        async with self.factory() as session:
            count = (await session.execute(select(func.count()).select_from(PlanningOperationModel).where(
                col(PlanningOperationModel.user_id) == UUID(self.admin_id),
                col(PlanningOperationModel.state).in_(ACTIVE_STATES)))).scalar_one()
        require(count < settings.planning_user_limit, 'admin operation capacity unavailable')

    async def capacity(self):
        from src.infrastructure.persistence.planning_operations import get_planning_operations
        return await get_planning_operations().snapshot()


class Harness:
    def __init__(self, manifest, audit, base_url, origin, interrupt=None):
        import httpx
        validate_base_url(base_url)
        self.m, self.audit, self.base_url, self.origin = manifest, audit, base_url, origin
        self.client = httpx.AsyncClient(base_url=base_url + '/api/v1/', trust_env=False,
                                       follow_redirects=False, timeout=370)
        self.interrupt = interrupt
        self.budget: Budget | None = None
        self.last_turn = 0.0
        self.versions = []
        self.main_trip = None

    async def owned_api(self):
        health = await self.client.get('health', timeout=3)
        require(health.status_code == 200 and health.headers.get('x-acceptance-run') == self.m.data['run_id'],
                'owned API identity not confirmed')

    async def request(self, method, path, body=None) -> Any:
        # Never persist request headers, cookies, token or raw transport exceptions.
        await self.owned_api()
        token = await self.audit.token()
        response = await self.client.request(method, path, json=body,
            headers={'Origin': self.origin, 'Cookie': 'access_token=' + token})
        self.m.data.setdefault('http', []).append({'method': method, 'path': path,
            'status': response.status_code, 'operation_id': (body or {}).get('message_id'),
            'trace_id': response.headers.get('x-trace-id')})
        self.m.save()
        require(response.status_code in {200, 201, 202, 204}, f'HTTP {response.status_code} at {path}')
        return response.json() if response.content else None

    async def conversation(self, label):
        identifier = self.m.conversation(label)
        await self.audit.absent('conversations', identifier)
        response = await self.request('POST', 'conversations', {'client_conversation_id': identifier})
        require(response['id'] == identifier and response['user_id'] == self.audit.admin_id,
                'created conversation ownership mismatch')
        return identifier

    async def turn(self, conversation, label, text, *, reserve=None):
        assert self.budget is not None
        from src.infrastructure.config import settings
        require(len(self.m.data['operations']) < 9, 'fixed paid turn ceiling reached')
        await self.audit.capacity_available()
        quota = await self.audit.quota()
        reserve = TURN_RESERVES[label] if reserve is None else reserve
        self.budget.check(quota, reserve, time.time())
        admitted = json.loads((self.m.directory / 'call-budget.json').read_text())
        require(admitted['used'] + reserve <= CALL_CEILING, 'task admission budget exhausted')
        self.m.data.setdefault('quota_steps', []).append({'step': label, **quota})
        spacing = 60 / min(settings.paid_user_per_minute, settings.paid_ip_per_minute) + 0.1
        await asyncio.sleep(max(0, self.last_turn + spacing - time.monotonic()))
        operation = self.m.operation(conversation, label, text)
        await self.audit.absent('operations', operation)
        self.m.data['operations'][operation]['request_started'] = True
        self.m.save()
        self.last_turn = time.monotonic()
        # On lost response, finally cleanup recovers only this preallocated operation ID.
        response = await self.request('POST', f'conversations/{conversation}/turns',
                                      {'message_id': operation, 'text': text})
        self.m.artifact(label + '-turn', response)
        await self.audit.operation(operation)
        return operation, response

    async def stream(self, trip_id, operation):
        self.m.require('trips', trip_id)
        events = []
        try:
            await self.owned_api()
            token = await self.audit.token()
            async with asyncio.timeout(STEP_SECONDS):
                async with self.client.stream('GET', f'trips/{trip_id}/stream',
                        headers={'Cookie': 'access_token=' + token}, timeout=None) as response:
                    require(response.status_code == 200, 'SSE HTTP failure')
                    async for line in response.aiter_lines():
                        if line.startswith('data: '):
                            events.append(json.loads(line[6:]))
                            self.m.artifact(operation + '-sse', events)
                            if len(events) >= 1000:
                                raise Stop('SSE event bound exceeded')
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - Persist only exception type, never secrets.
            self.m.artifact(operation + '-sse-error', {'type': type(exc).__name__})
        return events

    async def wait(self, operation, *, interruption=False, timeout=STEP_SECONDS):
        assert self.budget is not None
        stream = None
        signalled = False
        deadline = min(time.time() + timeout, self.budget.started + WALL_SECONDS - CLEANUP_SECONDS)
        try:
            while time.time() < deadline:
                row = await self.audit.operation(operation)
                if row is None:
                    raise Stop('HTTP completed without persisted operation')
                status = await self.request('GET', f'operations/{operation}')
                if row['trip_id'] and stream is None:
                    stream = asyncio.create_task(self.stream(row['trip_id'], operation))
                if interruption and not signalled and row['run_state'] == 'running':
                    # Wait for actual provider boundary observation AND a live SQL permit.
                    starts = [e for e in provider_events(self.m.directory, operation)
                              if e.get('run_id') == row['run_id']]
                    if pending_worker_supplier(starts) and any(p['kind'] == 'model' and p['owner'] == row['run_owner'] for p in row['permits']):
                        require(self.interrupt is not None, 'owned Worker interrupt unavailable')
                        assert self.interrupt is not None
                        qualifying = [e for e in starts if e['role'] == 'worker' and
                                      e['event'] == 'supplier_started' and not any(
                                          other.get('call_id') == e['call_id'] and other['event'] in
                                          {'supplier_ended', 'supplier_succeeded'} for other in starts)]
                        record = {'operation_id': operation, 'run_id': row['run_id'],
                                  'owner': row['run_owner'], 'supplier': qualifying[-1],
                                  'permits': [p for p in row['permits'] if p['kind'] == 'model' and p['owner'] == row['run_owner']], 'state': 'intent'}
                        self.m.data['interruption'] = record
                        self.m.save()
                        receipt = await self.interrupt(row)
                        record.update(receipt, state='sent')
                        self.m.save()
                        signalled = True
                if drained(row):
                    require(status['state'] in TERMINAL, 'HTTP/SQL terminal mismatch')
                    if interruption:
                        assert_injection(self.m.data.get('interruption'), row,
                            self.m.data.get('processes', {}).get('worker'))
                    if stream:
                        try:
                            await asyncio.wait_for(asyncio.shield(stream), 5)
                        except TimeoutError:
                            stream.cancel()
                    return row
                await asyncio.sleep(0.5 if interruption else 1)
            raise Stop('operation deadline exhausted')
        finally:
            if stream and not stream.done():
                stream.cancel()
            if stream:
                await asyncio.gather(stream, return_exceptions=True)

    async def snapshot(self, row, previous=None):
        require(row['state'] == 'succeeded' and row['run_id'] and row['result_version_id']
                and not row['no_change'], 'publication failed or no_change (not a successful edit)')
        trip_id = row['trip_id']
        trip = await self.request('GET', f'trips/{trip_id}')
        version = await self.request('GET', f'trips/{trip_id}/versions/{row["result_version_id"]}')
        require(trip['current_version_id'] == version['id'] == row['result_version_id'] and
                trip['published_run_id'] == row['run_id'] == version['run_id'] and
                version['operation_id'] == row['operation_id'], 'persisted publication relationship mismatch')
        require(version['parent_version_id'] == (previous['id'] if previous else None) and
                version['sequence'] == (previous['sequence'] + 1 if previous else 1), 'version chain mismatch')
        self.m.artifact('version-' + version['id'], version)
        self.m.artifact(row['operation_id'] + '-trip', trip)
        validate_evidence(version['snapshot'])
        if previous:
            require(semantic_schedule(previous['snapshot']) != semantic_schedule(version['snapshot']),
                    'new version has no actual schedule change')
        for old in self.versions:
            reread = await self.request('GET', f'trips/{trip_id}/versions/{old["id"]}')
            require(digest(reread) == digest(old), 'historical version mutated')
        self.m.artifact('version-' + version['id'], version)
        self.m.data.setdefault('version_hashes', {})[version['id']] = digest(version)
        self.m.save()
        self.versions.append(version)
        self.main_trip = trip_id
        conversation = self.m.data['trips'][trip_id]['conversation_id']
        for name, path in [('conversation', f'conversations/{conversation}'),
                           ('runs', f'conversations/{conversation}/planning-runs'),
                           ('activities', f'trips/{trip_id}/runs/{row["run_id"]}/activities')]:
            self.m.artifact(row['operation_id'] + '-' + name, await self.request('GET', path))
        self.m.artifact(row['operation_id'] + '-trip', trip)
        assert_sse_terminal(self.m.directory, row)
        events = provider_events(self.m.directory, row['operation_id'])
        require(any(e['event'] == 'supplier_succeeded' and e['kind'] == 'embedding' for e in events),
                'no successful real online embedding evidence for publication')
        require(any(e['event'] == 'supplier_succeeded' and e['kind'] == 'chat' for e in events),
                'no successful real chat evidence for publication')
        return version

    async def unchanged(self, before):
        trip = await self.request('GET', f'trips/{self.main_trip}')
        current = await self.request('GET', f'trips/{self.main_trip}/versions/{before["id"]}')
        require(trip['current_version_id'] == before['id'] and digest(current) == digest(before),
                'current snapshot changed unexpectedly')
        # Current materialized itinerary must match saved days, not just its version pointer.
        require(digest(canonical_days(trip['days'])) == digest(canonical_days(before['snapshot']['days'])),
                'materialized days/evidence/unknowns mutated')
        versions = await self.audit.versions(self.main_trip)
        require([digest(v) for v in versions] == [digest(v) for v in self.versions],
                'historical snapshots/version count changed')

    def passed(self, name, **details):
        self.m.data['steps'][name] = {'status': 'PASS', **details}
        self.m.save()

    async def scenarios(self):
        conversation = await self.conversation('main')
        operation, response = await self.turn(conversation, 'initial', INITIAL)
        row = await self.wait(operation)
        if not row['run_id'] and row['state'] == 'succeeded':
            operation, response = await self.turn(conversation, 'initial_confirmation',
                '确认上述2026年10月27日至28日厦门2天、2名成人、中等预算、适中节奏及四个景点，立即生成。')
            row = await self.wait(operation)
        v1 = await self.snapshot(row)
        self.passed('initial', version=v1['id'])
        operation, response = await self.turn(conversation, 'full', FULL)
        row = await self.wait(operation)
        require((row['revision'] or {}).get('mode') == 'full', 'full revision classification mismatch')
        v2 = await self.snapshot(row, v1)
        self.passed('full', version=v2['id'])
        day, period = choose_scope(v2['snapshot'])
        instruction = partial_instruction(day, period)
        operation, response = await self.turn(conversation, 'partial', instruction)
        revision = response.get('revision') or {}
        require(revision.get('state') == 'accepted' and revision.get('mode') == 'partial' and
                revision.get('baseline_version_id') == v2['id'], 'partial acceptance/baseline mismatch')
        requested_scope = assert_requested_scope(v2['snapshot'], day, period, revision['scope'])
        row = await self.wait(operation)
        v3 = await self.snapshot(row, v2)
        assert_outside_scope(v2['snapshot'], v3['snapshot'], requested_scope)
        self.m.artifact('partial-diff', await self.request('GET', f'trips/{self.main_trip}/versions/{v3["id"]}/diff'))
        self.passed('partial', version=v3['id'], requested_scope=requested_scope, scope=revision['scope'])
        import httpx
        await self.client.aclose()
        self.client = httpx.AsyncClient(base_url=self.base_url + '/api/v1/', trust_env=False,
                                       follow_redirects=False, timeout=370)
        await self.unchanged(v3)
        self.passed('refresh')
        for label, text in [('saved_explanation', '当时为什么这样安排？请说明原规划保存的依据，不修改行程。'),
                            ('current_explanation', '当前最新预约规则是什么？请与原规划保存依据区分，不修改行程。')]:
            reserve = (1 + sum(len(d['items']) for d in v3['snapshot']['days'])
                       if label == 'current_explanation' else TURN_RESERVES[label])
            operation, response = await self.turn(conversation, label, text, reserve=reserve)
            row = await self.wait(operation)
            require(row['state'] == 'succeeded' and not row['run_id'] and not row['result_version_id'],
                    'explanation unexpectedly generated or failed')
            reply = response['assistant_message']['content']
            require(('原规划版本保存' if label == 'saved_explanation' else '与原规划版本依据分开') in reply
                    and 'https://' in reply, 'explanation did not distinguish cited saved/current evidence')
            await self.unchanged(v3)
            self.passed(label, operation=operation)
        for label, text in [('closed_clarification', CLOSED), ('accessibility_clarification', ACCESS)]:
            conv = await self.conversation(label)
            operation, response = await self.turn(conv, label, text)
            row = await self.wait(operation)
            reply = response['assistant_message']['content']
            require(row['state'] == 'succeeded' and not row['run_id'] and not row['result_version_id']
                    and any(word in reply for word in ('闭馆', '无障碍', '轮椅')),
                    'hard constraint did not clarify without publication')
            require(any(word in reply for word in ('请确认', '是否接受')),
                    'hard constraint missing explicit clarification question')
            if label == 'closed_clarification':
                require('https://' in reply and '2026-10-26' in reply,
                        'closure clarification missing dated source citation')
            await self.unchanged(v3)
            self.passed(label, operation=operation)
        day, period = choose_scope(v3['snapshot'])
        operation, response = await self.turn(conversation, 'partial_interruption', partial_instruction(day, period))
        require((response.get('revision') or {}).get('mode') == 'partial', 'failure test is not partial')
        assert_requested_scope(v3['snapshot'], day, period, response['revision']['scope'])
        row = await self.wait(operation, interruption=True)
        assert_injection(self.m.data.get('interruption'), row,
                            self.m.data.get('processes', {}).get('worker'))
        require(row['state'] in {'interrupted', 'timed_out'},
                'interruption raced publication or another failure; not covered, no automatic retry')
        await self.unchanged(v3)
        assert_sse_terminal(self.m.directory, row)
        detail = await self.request('GET', f'conversations/{conversation}')
        require(any(m.get('type') == 'GENERATION_FAILED' and '原' in m['content'] for m in detail['messages']),
                'failure message did not preserve access to original plan')
        self.passed('partial_interruption', state=row['state'], operation=operation,
                    excludes=['full_failure', 'invalid_revision', 'hard_crash_recovery'])

    async def cleanup(self):
        remaining = []
        deadline = time.time() + CLEANUP_SECONDS
        if self.budget is not None:
            deadline = min(deadline, self.budget.started + WALL_SECONDS - 60)
        for identifier in self.m.data['operations']:
            try:
                async with asyncio.timeout(max(0.01, deadline - time.time())):
                    row = await self.audit.operation(identifier)
                if row is None and self.m.data['operations'][identifier].get('request_started') and not any(
                        entry.get('operation_id') == identifier for entry in self.m.data.get('http', [])):
                    remaining.append({'operation_id': identifier, 'state': 'request_outcome_unknown'})
                    continue
                if row and row['state'] not in TERMINAL:
                    async with asyncio.timeout(max(0.01, deadline - time.time())):
                        await self.request('POST', f'operations/{identifier}/cancel')
                while row and not drained(row) and time.time() < deadline:
                    await asyncio.sleep(0.5)
                    async with asyncio.timeout(max(0.01, deadline - time.time())):
                        row = await self.audit.operation(identifier)
                if not drained(row):
                    remaining.append(row)
            except Exception as exc:  # noqa: BLE001 - Persist only exception type, never secrets.
                remaining.append({'operation_id': identifier, 'error_type': type(exc).__name__})
        self.m.data['cleanup'] = {'remaining': remaining, 'audit_objects_preserved': True,
                                  'safe_to_stop': not remaining}
        self.m.save()
        return not remaining


def semantic_schedule(snapshot):
    return [(day['day_number'], item['name'], item.get('start_time'), item.get('end_time'))
            for day in snapshot['days'] for item in day['items']]


def validate_evidence(snapshot):
    from src.infrastructure.llm.knowledge import PLACES, place_id
    found = set()
    for day in snapshot['days']:
        for item in day['items']:
            attraction = place_id(item['name'])
            if attraction not in PLACES:
                continue
            found.add(attraction)
            evidence = item.get('knowledge_evidence', [])
            require(bool(evidence), 'required attraction has no saved evidence')
            for row in evidence:
                require(row.get('attraction_id') == attraction and
                        all(row.get(k) for k in ('citation_id', 'source_id', 'version', 'url',
                                                'excerpt', 'fetched_at', 'temporal_status')),
                        'saved evidence ownership/provenance missing')
                require(row.get('retrieval_mode') in {'hybrid', 'vector'},
                        'keyword fallback cannot count as online vector success')
                require(row['url'].startswith('https://'), 'citation URL is not HTTPS')
    require(found == set(PLACES), 'published itinerary omitted one of the four attractions')


def choose_scope(snapshot):
    from datetime import time as daytime

    # Select a complete named period; never clip a crossing item or expand server scope.
    for day in snapshot['days']:
        try:
            intervals = [(daytime.fromisoformat(item['start_time']), daytime.fromisoformat(item['end_time']))
                         for item in day['items'] if item.get('type') not in {'hotel', 'accommodation', 'lodging'}]
        except (KeyError, TypeError, ValueError):
            continue
        if any(start.tzinfo is not None or end.tzinfo is not None or start >= end for start, end in intervals):
            continue
        for period, lower, upper in [('morning', daytime(6), daytime(12)),
                                     ('afternoon', daytime(12), daytime(18))]:
            targets = [(start, end) for start, end in intervals if start < upper and end > lower]
            if targets and all(start >= lower and end <= upper for start, end in targets):
                return day['day_number'], period
    raise Stop('no persisted morning/afternoon scope')


def partial_instruction(day, period):
    label = {'morning': '上午', 'afternoon': '下午'}[period]
    return f'只修改第{day}天{label}，改成稍晚开始、时长稍短的安排。'


def assert_injection(record, row, worker):
    # Terminal _finish clears run.owner_instance; compare saved pre-signal proof
    # against the manifest child identity instead of the released terminal lease.
    require(isinstance(record, dict) and record.get('state') == 'sent' and
            record.get('operation_id') == row['operation_id'] and record.get('run_id') == row['run_id'] and
            isinstance(worker, dict) and record.get('owner') == worker.get('owner') and
            bool(record.get('owner')) and record.get('pid') == worker.get('pid') and
            record.get('kind') == 'ARQ handle_sig' and isinstance(record.get('pid'), int) and
            record.get('supplier', {}).get('operation_id') == row['operation_id'] and
            record.get('supplier', {}).get('run_id') == row['run_id'] and
            record.get('supplier', {}).get('role') == 'worker' and
            record.get('supplier', {}).get('event') == 'supplier_started' and
            record.get('supplier', {}).get('kind') in {'chat', 'embedding'} and
            bool(record.get('supplier', {}).get('call_id')) and
            any(p.get('kind') == 'model' and p.get('owner') == record.get('owner')
                for p in record.get('permits', [])), 'no matching controlled injection evidence')


def pending_worker_supplier(events):
    ended = {event['call_id'] for event in events if event['event'] in {'supplier_ended', 'supplier_succeeded'}}
    return any(event['role'] == 'worker' and event['event'] == 'supplier_started'
               and event['call_id'] not in ended for event in events)


def assert_sse_terminal(directory, row):
    path = Path(directory) / (row['operation_id'] + '-sse.json')
    require(path.exists(), 'no observed SSE evidence')
    events = json.loads(path.read_text())
    succeeded = row['state'] == 'succeeded'
    require(any(event.get('run_id') == row['run_id'] and
                (event.get('stage') == ('completed' if succeeded else 'failed') or
                 event.get('operation_state') == row['state'] or
                 (not succeeded and event.get('failed') is True)) for event in events),
            'no matching terminal SSE evidence')


def provider_events(directory, operation=None):
    events = []
    for role in ('api', 'worker'):
        path = Path(directory) / f'{role}-supplier.jsonl'
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue  # Concurrent append; next poll reads the completed record.
                if operation is None or event.get('operation_id') == operation:
                    events.append(event)
    return events


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--execute', action='store_true')
    mode.add_argument('--preflight', action='store_true', help='read-only SQL/private Redis checks')
    mode.add_argument('--cleanup', action='store_true', help='recover exact manifest IDs; API/Worker must still run')
    p.add_argument('--output', type=Path)
    p.add_argument('--env-file', type=Path, default=Path('.env'))
    p.add_argument('--redis-url')
    p.add_argument('--redis-run-id', help='INFO server run_id of the fresh controller-owned Redis')
    p.add_argument('--base-url', default='http://127.0.0.1:28080')
    return p


def load_environment(args):
    from dotenv import dotenv_values
    require('src.infrastructure.config' not in sys.modules, 'configuration imported before isolation')
    values = {key: value for key, value in dotenv_values(args.env_file).items() if value is not None}
    # An explicit container DSN translation preserves the database/user and uses host.docker.internal.
    if os.getenv('ACCEPTANCE_DATABASE_HOST'):
        from sqlalchemy.engine import make_url
        original = make_url(values['DATABASE_URL'])
        require(os.environ['ACCEPTANCE_DATABASE_HOST'] == 'host.docker.internal', 'unsupported DB host translation')
        values['DATABASE_URL'] = original.set(host='host.docker.internal').render_as_string(hide_password=False)
    require(bool(args.redis_url and args.redis_run_id), 'private Redis URL and server run_id required')
    old = urlsplit(values.get('REDIS_URL', 'redis://localhost:6379/0'))
    new = urlsplit(args.redis_url)
    require((old.hostname, old.port or 6379) != (new.hostname, new.port or 6379),
            'Redis must be a different instance, not another logical database')
    require(new.scheme == 'redis' and new.path in {'', '/0'}, 'private Redis instance must use DB 0')
    values['REDIS_URL'] = args.redis_url
    defaults = {'MODEL_TIMEOUT_SECONDS': '120', 'PLANNING_PARSE_TIMEOUT_SECONDS': '150',
                'PLANNING_JOB_TIMEOUT_SECONDS': '300'}
    original_timeouts = {key: values.get(key, defaults[key]) for key in TIMEOUTS}
    original_timeouts['KNOWLEDGE_ENABLED'] = values.get('KNOWLEDGE_ENABLED', 'false')
    values['KNOWLEDGE_ENABLED'] = 'true'  # Explicit acceptance lane; source env file is untouched.
    values.update(TIMEOUTS)
    os.environ.update(values)
    return original_timeouts


@asynccontextmanager
async def bounded_redis(url):
    from redis.asyncio import from_url
    redis = from_url(url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3)
    try:
        async with asyncio.timeout(REDIS_CHECK_SECONDS):
            yield redis
    finally:
        async with asyncio.timeout(RESOURCE_CLOSE_SECONDS):
            await redis.aclose()


async def check_redis(args, *, fresh):
    async with bounded_redis(args.redis_url) as redis:
        require(await redis.ping(), 'private Redis unavailable')
        info = await redis.info('server')
        require(info['run_id'] == args.redis_run_id, 'private Redis identity mismatch')
        if fresh:
            require(await redis.dbsize() == 0, 'private Redis is not fresh/empty')
        return {'server_run_id': info['run_id'], 'redis_version': info['redis_version']}


async def execute(args):
    require(args.output is not None, '--output is required')
    validate_base_url(args.base_url)
    original = load_environment(args)
    from src.infrastructure.config import settings
    audit = Audit()
    admin_id = await audit.identity()
    if args.cleanup:
        manifest = Manifest.load(args.output)
        audit.manifest = manifest
        await audit.identity()
    else:
        manifest = Manifest.create(args.output, admin_id)
        manifest.data['token_version'] = audit.version
        audit.manifest = manifest
    manifest.data['config'] = {'original_timeouts': {k: original.get(k) for k in TIMEOUTS}, 'effective_timeouts': TIMEOUTS,
        'knowledge_enabled_original': original.get('KNOWLEDGE_ENABLED'),
        'knowledge_enabled': settings.knowledge_enabled, 'model': settings.llm_model,
        'embedding_model': settings.embedding_model, 'embedding_dimensions': settings.embedding_dimensions,
        'user_quota_limit': settings.model_user_daily_limit, 'global_quota_limit': settings.model_global_daily_limit,
        'config_fingerprint': digest({k: os.environ.get(k) for k in ('DATABASE_URL', 'JWT_SECRET', 'REDIS_URL')}),
        'isolation': ['maintenance.scan_once=noop before lifecycle', 'private readiness', 'fixed_unavailable map'],
        'token_method': 'production JWT service, 15 minute access, memory only',
        'not_covered': ['password login', 'auth refresh', 'browser secure-cookie', 'production TLS',
                        'shared Redis rate windows', 'global maintenance', 'full failure', 'hard crash']}
    manifest.save()
    processes = {}
    harness = Harness(manifest, audit, args.base_url, settings.allowed_origins[0])
    healthy_cleanup = False
    try:
        manifest.data['redis'] = await check_redis(args, fresh=not args.cleanup)
        manifest.data['source_fingerprint'] = source_fingerprint()
        manifest.data['quota_before'] = await audit.quota()
        manifest.data['capacity_before'] = await audit.capacity()
        require(settings.knowledge_enabled, 'knowledge must be enabled')
        manifest.save()
        if args.preflight:
            manifest.data['result'] = 'PREFLIGHT_ONLY'
            return
        if args.cleanup:
            healthy_cleanup = await harness.cleanup()
            manifest.data['result'] = 'CLEANUP_ONLY'
            return
        harness.budget = Budget(manifest.data['quota_before'], time.time())
        harness.budget.check(await audit.quota(), TURN_RESERVES['initial'], time.time())
        run_id = manifest.data['run_id']
        for role in ('api', 'worker'):
            child_env = dict(os.environ, ACCEPTANCE_DIR=str(args.output.resolve()),
                ACCEPTANCE_RUN_ID=run_id, ACCEPTANCE_ROLE=role,
                ACCEPTANCE_API_PORT=str(urlsplit(args.base_url).port),
                PLANNING_OWNER_INSTANCE=f'accept-{run_id[:24]}-{role}')
            manifest.data.setdefault('processes', {})[role] = {'owner': child_env['PLANNING_OWNER_INSTANCE'],
                                                             'state': 'intent'}
            manifest.save()
            try:
                proc = await asyncio.to_thread(subprocess.Popen, [sys.executable, '-m', 'evals.travel_knowledge.acceptance_bootstrap'],
                    env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as exc:
                manifest.data['processes'][role].update(state='spawn_failed', error_type=type(exc).__name__)
                raise
            processes[role] = proc
            manifest.data['processes'][role].update(pid=proc.pid, state='started')
            manifest.save()
        async def interrupt(row):
            proc = processes['worker']
            require(proc.poll() is None and row['run_owner'] == manifest.data['processes']['worker']['owner'],
                    'interruption target is not the owned Worker')
            proc.send_signal(signal.SIGUSR1)  # bootstrap invokes original ARQ handle_sig, no hard kill.
            return {'kind': 'ARQ handle_sig', 'pid': proc.pid}
        harness.interrupt = interrupt
        await services_ready(harness, processes)
        remaining = harness.budget.started + WALL_SECONDS - CLEANUP_SECONDS - time.time()
        async with asyncio.timeout(max(0, remaining)):
            await harness.scenarios()
        manifest.data['result'] = 'PASS'
    except BaseException as exc:  # noqa: BLE001 - Always preserve owned IDs and attempt normal cleanup.
        # Safe reasons are our literal assertions. Driver/HTTP/supplier text is never rendered.
        manifest.data['result'] = 'FAIL'
        manifest.data['stop_reason'] = str(exc) if isinstance(exc, Stop) else type(exc).__name__
        first = next((s for s in SCENARIOS if manifest.data['steps'][s]['status'] == 'NOT_COVERED'), None)
        if first:
            manifest.data['steps'][first] = {'status': 'FAIL', 'reason': manifest.data['stop_reason']}
    finally:
        if args.execute:
            try:
                healthy_cleanup = await harness.cleanup()
            except Exception as exc:  # noqa: BLE001 - Drain uncertainty must not bypass final reporting.
                manifest.data['cleanup'] = {'safe_to_stop': False, 'remaining': list(manifest.data['operations']),
                                            'error_type': type(exc).__name__}
                manifest.data['result'] = 'BLOCKED_CLEANUP'
        if processes and healthy_cleanup:
            for role, proc in reversed(list(processes.items())):
                try:
                    if proc.poll() is None:
                        proc.terminate()
                    await asyncio.wait_for(asyncio.to_thread(proc.wait, timeout=30), 31)
                except Exception as exc:  # noqa: BLE001 - One child's shutdown failure cannot strand the others/report.
                    manifest.data['result'] = 'FAIL'
                    manifest.data['processes'][role].update(state='shutdown_pending_no_hardkill',
                                                           error_type=type(exc).__name__)
                else:
                    manifest.data['processes'][role].update(state='exited', returncode=proc.returncode)
        elif processes:
            manifest.data['result'] = 'BLOCKED_CLEANUP'
            # Deliberately retain live children so normal cancellation/finally can finish.
        try:
            manifest.data['quota_after'] = await audit.quota()
        except Exception:  # noqa: BLE001 - Bounded diagnostic boundary; never expose driver text.
            manifest.data['quota_after'] = {'unavailable': True}
        try:
            manifest.data['provider_events'] = provider_events(manifest.directory)
        except Exception as exc:  # noqa: BLE001 - Retain a report when diagnostic capture fails.
            manifest.data['provider_events'] = []
            manifest.data['provider_capture_error'] = type(exc).__name__
            manifest.data['result'] = 'FAIL'
        starts = [e for e in manifest.data['provider_events'] if e['event'] == 'supplier_started']
        manifest.data['supplier_request_count'] = len(starts)
        if len(starts) > CALL_CEILING:
            manifest.data['result'] = 'FAIL'
            manifest.data['stop_reason'] = 'supplier count exceeded task ceiling'
        try:
            admission = json.loads((manifest.directory / 'call-budget.json').read_text())
        except (OSError, ValueError) as exc:
            admission = {'unavailable': True, 'error_type': type(exc).__name__}
            manifest.data['result'] = 'FAIL'
        manifest.data['budget_contract'] = {'max_turns': 9, 'expected_shape_reserves': TURN_RESERVES,
            'call_ceiling': CALL_CEILING, 'wall_seconds': WALL_SECONDS,
            'proof': 'shared fsynced admission slot before each unchanged normal quota consume; no refund; fail closed at 96',
            'admission': admission,
            'normal_quota_preserved': True, 'shared_counter_delta_may_include_other_users': True}
        manifest.save()
        write_report(manifest)
        from src.infrastructure.persistence.database import dispose_database
        for name, close in [('http', harness.client.aclose), ('database', dispose_database)]:
            try:
                async with asyncio.timeout(RESOURCE_CLOSE_SECONDS):
                    await close()
            except Exception as exc:  # noqa: BLE001 - Report shutdown failures after the durable primary result.
                manifest.data.setdefault('resource_close_errors', {})[name] = type(exc).__name__
                manifest.data['result'] = 'FAIL'
        manifest.save()
        write_report(manifest)
    require(manifest.data.get('result') == 'PASS', 'acceptance not passed; inspect durable report')


async def services_ready(harness, processes):
    from src.infrastructure.config import settings
    try:
        async with asyncio.timeout(READINESS_SECONDS):
            while True:
                require(all(proc.poll() is None for proc in processes.values()), 'owned child exited before readiness')
                try:
                    for route in ('health', 'health/ready'):
                        response = await harness.client.get(route, timeout=3)
                        require(response.status_code == 200 and
                                response.headers.get('x-acceptance-run') == harness.m.data['run_id'], 'owned API not ready')
                    marker = json.loads((harness.m.directory / 'worker-ready.json').read_text())
                    require(marker['pid'] == processes['worker'].pid, 'Worker readiness PID mismatch')
                    async with bounded_redis(settings.redis_url) as redis:
                        require(await redis.get('tripilot:worker:ready:' + marker['instance']) == marker['instance'],
                                'Worker heartbeat missing')
                    harness.m.artifact('worker-readiness', marker)
                    harness.m.artifact('usage-before', await harness.request('GET', 'usage/me'))
                    return
                except Exception:  # noqa: BLE001 - Retry readiness only within the enclosing wall deadline.
                    await asyncio.sleep(1)
    except TimeoutError:
        raise Stop('owned API/Worker readiness timeout') from None


def source_fingerprint():
    # Explicit roots only: never inspect eval holdout files, .env or operator home.
    paths = [*Path('src').rglob('*.py'), *Path('knowledge/xiamen').rglob('*.json'),
             Path('uv.lock'), Path(__file__), Path(__file__).with_name('acceptance_bootstrap.py')]
    hashes = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)}
    return {'files': hashes, 'sha256': digest(hashes)}


def write_report(manifest):
    data = manifest.data
    lines = ['# Fixed Xiamen API/ARQ acceptance', '', f'Result: {data.get("result", "NOT_COVERED")}',
             '', 'Map lane: fixed_unavailable. Dollar price: unknown. Audit records preserved.', '',
             '| Scenario | Assertion status |', '|---|---|']
    lines += [f'| {name} | {row["status"]} |' for name, row in data['steps'].items()]
    lines += ['', 'Exact IDs, HTTP outcomes, state observations, provider usage, quota counters,',
              'version hashes, cleanup residuals and limitations are in manifest.json and adjacent JSON.',
              'Observations may skip brief intermediate states. No claim of full-failure or login coverage.']
    (manifest.directory / 'report.md').write_text('\n'.join(lines) + '\n')


def main():
    args = parser().parse_args()
    if not (args.execute or args.preflight or args.cleanup):
        print(json.dumps({'mode': 'DRY_RUN', 'scenarios': SCENARIOS, 'max_paid_turns': 9,
            'charged_call_ceiling': CALL_CEILING, 'wall_seconds': WALL_SECONDS,
            'timeouts': TIMEOUTS, 'map_lane': 'fixed_unavailable',
            'requires': 'review API_ACCEPTANCE.md; explicit --execute; fresh private Redis'}, indent=2))
        return
    try:
        asyncio.run(execute(args))
    except Exception as exc:  # noqa: BLE001 - Persist only exception type, never secrets.
        print(str(exc) if isinstance(exc, Stop) else type(exc).__name__, file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
