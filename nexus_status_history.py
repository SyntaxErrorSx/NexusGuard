"""Small, privacy-safe incident history for the public NexusGuard status page."""
import threading, time
from datetime import datetime, timezone
from nexus_storage import atomic_json, read_json

FILE = 'ng_status_history.json'
_LOCK = threading.RLock()


def _load():
    data = read_json(FILE, {'state': 'unknown', 'outage_started': None, 'events': [], 'last_sample': 0})
    if not isinstance(data, dict):
        data = {}
    return {'state': data.get('state', 'unknown'), 'outage_started': data.get('outage_started'),
            'events': data.get('events', []) if isinstance(data.get('events'), list) else [],
            'last_sample': float(data.get('last_sample') or 0)}


def _stamp(ts=None):
    return datetime.fromtimestamp(ts or time.time(), timezone.utc).isoformat()


def record(snapshot):
    now = time.time()
    online = bool(snapshot.get('online'))
    state = 'online' if online else 'outage'
    ping = snapshot.get('latency_ms')
    with _LOCK:
        data = _load(); events = data['events']; previous = data['state']
        if state != previous:
            if state == 'outage':
                data['outage_started'] = now
                events.append({'type': 'outage', 'severity': 'major', 'title': 'Interrupción detectada',
                               'detail': 'NexusGuard dejó de responder desde el panel público.', 'started_at': _stamp(now), 'ended_at': None})
            else:
                started = data.get('outage_started')
                duration = max(0, int(now - started)) if started else None
                events.append({'type': 'recovery', 'severity': 'resolved', 'title': 'Servicio restablecido',
                               'detail': 'La conexión con NexusGuard volvió a estar disponible.', 'started_at': _stamp(started) if started else None,
                               'ended_at': _stamp(now), 'duration_seconds': duration})
                data['outage_started'] = None
            data['state'] = state
        # Capture at most one latency sample every five minutes. A sample above
        # 800ms is shown as degradation, not misrepresented as a full outage.
        if online and isinstance(ping, (int, float)) and now - data['last_sample'] >= 300:
            if ping >= 800:
                events.append({'type': 'latency', 'severity': 'warning', 'title': 'Demora elevada',
                               'detail': f'Latencia del Gateway: {round(ping)} ms.', 'started_at': _stamp(now), 'ended_at': _stamp(now)})
            data['last_sample'] = now
        data['events'] = events[-50:]
        atomic_json(FILE, data)
        return list(reversed(data['events']))[:15]


def snapshot():
    with _LOCK:
        return list(reversed(_load()['events']))[:15]
