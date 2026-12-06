import os
import json
import requests
from datetime import datetime, timezone, timedelta

API_KEY = (os.environ.get("ODDS_API_KEY") or "").strip()
API_BASE = "https://api.the-odds-api.com/v4/sports"

# Capital de referencia = saldo real (5.000 Betano + 5.000 BetJam). La UI recalcula con tus saldos.
PRESUPUESTO_CLP = 10000

# Presupuesto de creditos (plan gratuito ~500/mes; costo = mercados x regiones por deporte).
REGIONES = "eu,uk"        # 2 regiones x 1 mercado = 2 creditos por deporte
MAX_DEPORTES = 2          # 4 creditos por corrida x 3 corridas/dia = ~360/mes
RESERVA_CREDITOS = 150    # si quedan menos, no se consulta (queda reserva para escaneos manuales)

UMBRAL_SUREBET = 0.996
UMBRAL_BONO = 1.15

# Deportes de 2 resultados primero: necesitan solo 2 patas (Betano + BetJam).
GRUPOS_2_VIAS = ["Tennis", "Basketball", "Mixed Martial Arts", "American Football", "Baseball", "Ice Hockey"]

CABECERAS = {"User-Agent": "Mozilla/5.0 (compatible; RadarArbitrajeChile/4.0)"}


def redondear_500(valor):
    return max(500, int(round(valor / 500.0) * 500))


def a_int(valor):
    try:
        return int(float(valor))
    except (TypeError, ValueError):
        return None


def pedir(url, params):
    """Devuelve (datos, creditos_restantes, error). 'error' es None si todo salio bien."""
    try:
        r = requests.get(url, params=params, headers=CABECERAS, timeout=20)
    except requests.RequestException as e:
        return None, None, f"Error red: {str(e)[:100]}"
    creditos = r.headers.get("x-requests-remaining")
    if r.status_code != 200:
        detalle = " ".join(r.text.split())[:100] or "sin cuerpo"
        return None, creditos, f"HTTP {r.status_code}: {detalle}"
    try:
        return r.json(), creditos, None
    except ValueError:
        return None, creditos, f"HTTP 200 con respuesta no JSON ({len(r.text)} bytes)"


def elegir_deportes(lista):
    candidatos = [s for s in lista if s.get("active", True) and not s.get("has_outrights")]

    def prioridad(s):
        g = s.get("group")
        return GRUPOS_2_VIAS.index(g) if g in GRUPOS_2_VIAS else len(GRUPOS_2_VIAS)

    candidatos.sort(key=prioridad)  # orden estable: respeta el orden original dentro de cada grupo
    return [s["key"] for s in candidatos[:MAX_DEPORTES]]


def ya_empezo(commence):
    try:
        inicio = datetime.fromisoformat(str(commence).replace("Z", "+00:00"))
    except ValueError:
        return False
    return inicio <= datetime.now(timezone.utc)


def consultar_cuotas():
    surebets = []
    matched = []
    creditos_restantes = "N/A"
    diagnostico_api = "OK"
    eventos_totales = []

    if not API_KEY:
        diagnostico_api = "ERROR: Falta ODDS_API_KEY"
    else:
        # /sports es gratuito y devuelve igualmente el saldo de creditos.
        deportes, cr, err = pedir(f"{API_BASE}/", {"apiKey": API_KEY})
        if cr is not None:
            creditos_restantes = cr
        if err:
            diagnostico_api = f"Error deportes {err}"
        elif not isinstance(deportes, list):
            diagnostico_api = "Error deportes: respuesta inesperada"
        else:
            restante = a_int(creditos_restantes)
            if restante is not None and restante < RESERVA_CREDITOS:
                diagnostico_api = f"PAUSA: quedan {restante} creditos (reserva {RESERVA_CREDITOS})"
            else:
                claves = elegir_deportes(deportes)
                errores = []
                for clave in claves:
                    datos, cr, err = pedir(
                        f"{API_BASE}/{clave}/odds/",
                        {
                            "apiKey": API_KEY,
                            "regions": REGIONES,
                            "markets": "h2h",
                            "oddsFormat": "decimal",
                        },
                    )
                    if cr is not None:
                        creditos_restantes = cr
                    if err:
                        errores.append(f"{clave}: {err}")
                    elif isinstance(datos, list):
                        eventos_totales.extend(datos)
                if errores and not eventos_totales:
                    diagnostico_api = "Error odds · " + "; ".join(errores)[:200]
                else:
                    diagnostico_api = f"OK · {len(claves)} ligas · {len(eventos_totales)} partidos"
                    if errores:
                        diagnostico_api += " · Errores: " + "; ".join(errores)[:150]

    for ev in eventos_totales:
        commence = ev.get("commence_time")
        if ya_empezo(commence):
            continue  # en vivo: las cuotas cambian en segundos, no sirven para arbitraje

        deporte = ev.get("sport_title", ev.get("sport_key", "Deporte"))
        home = ev.get("home_team")
        away = ev.get("away_team")
        mejores = {}

        for bookie in ev.get("bookmakers", []):
            casa = bookie.get("title")
            for m in bookie.get("markets", []):
                if m.get("key") != "h2h":
                    continue
                for out in m.get("outcomes", []):
                    nombre = out.get("name")
                    try:
                        precio = float(out.get("price", 0))
                    except (TypeError, ValueError):
                        continue
                    if precio <= 1.0:
                        continue
                    if nombre not in mejores or precio > mejores[nombre]["cuota"]:
                        mejores[nombre] = {"cuota": precio, "casa": casa}

        if len(mejores) < 2 or len(mejores) > 3:
            continue

        inv_sum = sum(1.0 / v["cuota"] for v in mejores.values())
        if inv_sum > UMBRAL_BONO:
            continue

        detalles = []
        total_real = 0
        for resultado, info in mejores.items():
            stake = redondear_500((PRESUPUESTO_CLP * (1.0 / info["cuota"])) / inv_sum)
            total_real += stake
            detalles.append({
                "resultado": resultado,
                "casa": info["casa"],
                "cuota": info["cuota"],
                "apuesta_clp": stake,
                "retorno_clp": int(stake * info["cuota"])
            })
        min_retorno = min(d["retorno_clp"] for d in detalles)
        neto = min_retorno - total_real
        roi = round(((1.0 / inv_sum) - 1.0) * 100, 2)

        registro = {
            "id": ev.get("id"),
            "deporte": deporte,
            "evento": f"{home} vs {away}",
            "fecha_utc": commence,
            "rentabilidad_pct": roi,
            "inversion_clp": total_real,
            "ganancia_neta_clp": neto,
            "apuestas": detalles
        }

        # Surebet pura solo si hay ganancia REAL despues de redondear a multiplos de $500.
        if inv_sum < UMBRAL_SUREBET and neto > 0:
            registro["tipo"] = "SUREBET"
            surebets.append(registro)
        else:
            registro["tipo"] = "MATCHED_BETTING"
            matched.append(registro)

    matched_top = sorted(matched, key=lambda x: x["rentabilidad_pct"], reverse=True)[:15]
    todas = sorted(surebets, key=lambda x: x["rentabilidad_pct"], reverse=True) + matched_top

    tz_chile = timezone(timedelta(hours=-3))
    salida = {
        "actualizado_chile": datetime.now(tz_chile).strftime("%Y-%m-%d %H:%M:%S"),
        "creditos_api_restantes": f"{creditos_restantes} | {diagnostico_api}",
        "presupuesto_base_clp": PRESUPUESTO_CLP,
        "total_oportunidades": len(todas),
        "oportunidades": todas
    }
    with open("oportunidades.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    consultar_cuotas()
