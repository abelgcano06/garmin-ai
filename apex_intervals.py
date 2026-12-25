"""
apex_intervals.py
=================
Manda una sesión del plan al Garmin del usuario pasando por Intervals.icu.

La API Personal de Garmin no permite subir workouts. Intervals.icu sí los pasa a
Garmin Connect si el usuario conectó Garmin ahí y activó "Upload planned workouts".

Clave de cada usuario (nunca una global: la sesión iría al calendario de otro):
    1. variable INTERVALS_API_KEY__<USER_ID>
    2. archivo data/users/<user_id>/intervals_api_key
"""

from __future__ import annotations

import os
import re
from datetime import date

import requests

from apex_tools import user_dir

API = "https://intervals.icu/api/v1/athlete/0/events"
TIMEOUT = 20
# En la sintaxis de Intervals "Z2" es una meta y los números son duraciones.
_NOMBRES = {"z2": "Base", "vo2": "VO max"}


class IntervalsError(RuntimeError):
    """Mensaje listo para mostrarse al usuario."""


def env_name(user_id: str) -> str:
    return "INTERVALS_API_KEY__" + re.sub(r"[^A-Za-z0-9]", "_", user_id).upper()


def _key(user_id: str) -> str:
    v = os.environ.get(env_name(user_id), "").strip()
    if v:
        return v
    try:
        with open(os.path.join(user_dir(user_id), "intervals_api_key"), encoding="utf-8") as f:
            v = f.read().strip()
    except OSError:
        v = ""
    if not v:
        raise IntervalsError(f"Falta la clave de Intervals.icu. Guárdala en Railway como {env_name(user_id)}.")
    return v


def _duracion(seg: int) -> str:
    m, s = divmod(int(seg), 60)
    return (f"{m}m" if m else "") + (f"{s}s" if s else "")


def _nombre(n: str) -> str:
    n = (n or "").strip()
    n = _NOMBRES.get(n.lower(), n)
    n = re.sub(r"\d+\s*(min|m|s|h)?\b", "", n)
    return re.sub(r"[^\w ]|_", " ", n).strip() or "Bloque"


def texto(pasos: list[dict]) -> str:
    """Pasos [{nombre, segundos, watts_min, watts_max}] → texto de Intervals.icu. Sin watts = libre."""
    if not pasos:
        raise IntervalsError("La sesión no tiene bloques.")
    lineas = []
    for p in pasos:
        seg, lo, hi = int(p["segundos"]), p.get("watts_min"), p.get("watts_max")
        if seg <= 0:
            raise IntervalsError("Cada bloque necesita una duración mayor a cero.")
        if lo and hi:
            if lo > hi:
                raise IntervalsError("En un bloque, los watts mínimos son mayores que los máximos.")
            meta = f"{int(lo)}-{int(hi)}w"
        else:
            meta = "freeride"
        lineas.append(f"- {_nombre(p.get('nombre', ''))} {_duracion(seg)} {meta}")
    return "\n".join(lineas)


def _pedir(metodo: str, url: str, key: str, **kw):
    try:
        r = requests.request(metodo, url, auth=("API_KEY", key), timeout=TIMEOUT, **kw)
    except requests.RequestException as e:
        raise IntervalsError(f"No pude conectar con Intervals.icu ({type(e).__name__}).") from e
    if r.status_code in (401, 403):
        raise IntervalsError("Intervals.icu no aceptó la clave. Revisa que esté completa y activa.")
    if r.status_code >= 400:
        raise IntervalsError(f"Intervals.icu respondió con error {r.status_code}.")
    return r.json() if r.content else {}


def enviar(user_id: str, fecha: str, nombre: str, pasos: list[dict]) -> dict:
    """Crea la sesión de ese día o reemplaza la que Apex ya había mandado. No toca otros eventos."""
    try:
        fecha = date.fromisoformat(fecha).isoformat()
    except ValueError as e:
        raise IntervalsError("La fecha debe ser AAAA-MM-DD.") from e
    cuerpo = {
        "category": "WORKOUT", "type": "Ride", "start_date_local": f"{fecha}T00:00:00",
        "name": nombre.strip()[:80] or "Sesión de Apex", "description": texto(pasos), "external_id": f"apex-{fecha}",
    }
    key = _key(user_id)
    dia = _pedir("GET", API, key, params={"oldest": fecha, "newest": fecha})
    previo = next((e for e in dia if e.get("external_id") == cuerpo["external_id"]), None) if isinstance(dia, list) else None
    if previo:
        r = _pedir("PUT", f"{API}/{previo['id']}", key, json=cuerpo)
    else:
        r = _pedir("POST", API, key, json=cuerpo)
    return {"ok": True, "accion": "actualizada" if previo else "creada", "fecha": fecha, "nombre": cuerpo["name"],
            "id": r.get("id"), "minutos": round(sum(int(p["segundos"]) for p in pasos) / 60),
            "siguiente": "Sincroniza el Edge con Garmin Connect para que aparezca en Entrenamientos."}
