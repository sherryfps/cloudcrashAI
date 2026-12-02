"""Rejected transactions and concurrent operations must preserve valid state."""
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import app


def create(client, **kwargs):
    response = client.post('/api/simulation/create', json={'controller': 'fixed', **kwargs})
    assert response.status_code == 200, response.text
    return response.json()['session_id']


def settings(client, session_id):
    response = client.get('/api/system/settings', params={'session_id': session_id})
    assert response.status_code == 200
    return response.json()


def test_invalid_settings_are_atomic_including_speed_controller_and_horizon():
    with TestClient(app) as client:
        session_id = create(client)
        before = settings(client, session_id)
        for changes in (
            {'min_replicas': 9, 'max_replicas': 8, 'playback_speed': 5, 'controller': 'ai'},
            {'controller': 'invented', 'cpu_scale_up_threshold': 85},
            {'cpu_scale_down_threshold': 90, 'cpu_scale_up_threshold': 75},
            {'cost_budget_per_tick': 1, 'playback_speed': 2},
            {'initial_servers': 5, 'cost_budget_per_tick': 16},
            {'forecast_horizon_steps': 12, 'controller': 'threshold'},
        ):
            rejected = client.put('/api/system/settings', json={'session_id': session_id, **changes})
            assert rejected.status_code == 400, rejected.text
            assert settings(client, session_id) == before
        invalid_create = client.post('/api/simulation/create', json={'initial_servers': 12})
        assert invalid_create.status_code == 400


def test_initial_count_applies_at_reset_and_rejects_mid_run():
    with TestClient(app) as client:
        session_id = create(client)
        changed = client.put('/api/system/settings', json={'session_id': session_id, 'initial_servers': 4})
        assert changed.status_code == 200, changed.text
        snapshot = client.get('/api/simulation/status', params={'session_id': session_id}).json()
        assert len(snapshot['servers']) == 4 and snapshot['tick'] == 0
        client.post('/api/simulation/step', json={'session_id': session_id})
        rejected = client.put('/api/system/settings', json={'session_id': session_id, 'initial_servers': 5})
        assert rejected.status_code == 400
        assert settings(client, session_id)['initial_servers'] == 4
        client.post('/api/simulation/reset', json={'session_id': session_id})
        assert client.put('/api/system/settings', json={'session_id': session_id, 'initial_servers': 5}).status_code == 200


def test_concurrent_steps_are_serialized_and_sessions_stay_independent():
    with TestClient(app) as client:
        first, second = create(client, seed=7), create(client, seed=7)

        def step(session_id):
            response = client.post('/api/simulation/step', json={'session_id': session_id})
            assert response.status_code == 200, response.text
            return session_id, response.json()['tick']

        with ThreadPoolExecutor(max_workers=6) as pool:
            outputs = list(pool.map(step, [first, second] * 8))
        for session_id in (first, second):
            assert sorted(tick for sid, tick in outputs if sid == session_id) == list(range(1, 9))
            snapshot = client.get('/api/simulation/status', params={'session_id': session_id}).json()
            assert snapshot['tick'] == 8
            assert snapshot['totals']['request_conservation_error'] == 0
        first_points = client.get('/api/infrastructure/metrics', params={'session_id': first}).json()['points']
        second_points = client.get('/api/infrastructure/metrics', params={'session_id': second}).json()['points']
        assert first_points == second_points
