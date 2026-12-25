import pytest

import apex_intervals as I

PASOS = [
    {"nombre": "Calentamiento", "segundos": 900, "watts_min": 100, "watts_max": 176},
    {"nombre": "VO2", "segundos": 90, "watts_min": 277, "watts_max": 297},
    {"nombre": "Z2", "segundos": 600, "watts_min": 140, "watts_max": 189},
    {"nombre": "Prueba 20 min", "segundos": 1200, "watts_min": 240, "watts_max": 290},
    {"nombre": "Libre", "segundos": 3600},
]


class Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code, self.content = data, code, b"x"

    def json(self):
        return self._d


@pytest.fixture
def api(monkeypatch):
    calls, dia = [], []

    def req(metodo, url, **kw):
        calls.append((metodo, url, kw))
        return Resp(dia if metodo == "GET" else {"id": 7})
    monkeypatch.setattr(I.requests, "request", req)
    monkeypatch.setenv(I.env_name("abel_x"), "k")
    return calls, dia


def test_texto():
    assert I.texto(PASOS).split("\n") == [
        "- Calentamiento 15m 100-176w", "- VO max 1m30s 277-297w", "- Base 10m 140-189w",
        "- Prueba 20m 240-290w", "- Libre 60m freeride"]


def test_crea_y_autentica(api):
    calls, _ = api
    r = I.enviar("abel_x", "2026-12-29", "Sweet spot", PASOS)
    assert r["accion"] == "creada" and [c[0] for c in calls] == ["GET", "POST"]
    assert calls[1][2]["auth"] == ("API_KEY", "k") and calls[1][2]["json"]["external_id"] == "apex-2026-12-29"


def test_reemplaza_solo_la_de_apex(api):
    calls, dia = api
    dia += [{"id": 1, "external_id": None}, {"id": 2, "external_id": "apex-2026-12-29"}]
    assert I.enviar("abel_x", "2026-12-29", "Z2", PASOS)["accion"] == "actualizada"
    assert calls[1][0] == "PUT" and calls[1][1].endswith("/2")


def test_errores(api, monkeypatch):
    with pytest.raises(I.IntervalsError, match="INTERVALS_API_KEY__OTRO"):
        I.enviar("otro", "2026-12-29", "x", PASOS)
    with pytest.raises(I.IntervalsError, match="AAAA-MM-DD"):
        I.enviar("abel_x", "mañana", "x", PASOS)
    with pytest.raises(I.IntervalsError):
        I.enviar("abel_x", "2026-12-29", "x", [])
    monkeypatch.setattr(I.requests, "request", lambda *a, **k: Resp({}, 403))
    with pytest.raises(I.IntervalsError, match="clave"):
        I.enviar("abel_x", "2026-12-29", "x", PASOS)
