import os
import json
import requests
from datetime import datetime, timezone, timedelta

API_KEY = (os.environ.get("ODDS_API_KEY") or "").strip()
PRESUPUESTO_CLP = 90000

def redondear_500(valor):
    return max(500, int(round(valor / 500.0) * 500))

def consultar_cuotas():
    surebets = []
    matched = []
    creditos_restantes = "N/A"
    diagnostico_api = "OK"
    eventos_totales = []

    if not API_KEY:
        diagnostico_api = "ERROR: Falta ODDS_API_KEY"
    else:
        try:
            r_sports = requests.get(
                "https://the-odds-api.com",
                params={"apiKey": API_KEY},
                timeout=15
            )
            creditos_restantes = r_sports.headers.get("x-requests-remaining", "N/A")
            if r_sports.status_code != 200 or not r_sports.text.strip():
                diagnostico_api = f"Error deportes HTTP {r_sports.status_code}"
            else:
                activos = [s["key"] for s in r_sports.json() if not s.get("has_outrights")][:4]
                for sport_key in activos:
                    r_odds = requests.get(
                        f"https://the-odds-api.com{sport_key}/odds/",
                        params={
                            "apiKey": API_KEY,
                            "regions": "eu,uk,us",
                            "markets": "h2h",
                            "oddsFormat": "decimal"
                        },
                        timeout=15
                    )
                    creditos_restantes = r_odds.headers.get("x-requests-remaining", creditos_restantes)
                    if r_odds.status_code == 200 and r_odds.text.strip():
                        eventos_totales.extend(r_odds.json())
                diagnostico_api = f"OK · {len(activos)} ligas · {len(eventos_totales)} partidos"
        except Exception as e:
            diagnostico_api = f"Error red: {str(e)[:100]}"

    for ev in eventos_totales:
        deporte = ev.get("sport_title", ev.get("sport_key", "Deporte"))
        home = ev.get("home_team")
        away = ev.get("away_team")
        commence = ev.get("commence_time")
        mejores = {}

        for bookie in ev.get("bookmakers", []):
            casa = bookie.get("title")
            for m in bookie.get("markets", []):
                if m.get("key") != "h2h":
                    continue
                for out in m.get("outcomes", []):
                    nombre = out.get("name")
                    precio = float(out.get("price", 0))
                    if nombre not in mejores or precio > mejores[nombre]["cuota"]:
                        mejores[nombre] = {"cuota": precio, "casa": casa}

        if len(mejores) < 2:
            continue

        inv_sum = sum(1.0 / v["cuota"] for v in mejores.values())

        if inv_sum < 0.996:
            roi = ((1.0 / inv_sum) - 1.0) * 100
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
            ganancia = min_retorno - total_real
            if ganancia > 0:
                surebets.append({
                    "tipo": "SUREBET",
                    "deporte": deporte,
                    "evento": f"{home} vs {away}",
                    "fecha_utc": commence,
                    "rentabilidad_pct": round(roi, 2),
                    "inversion_clp": total_real,
                    "ganancia_neta_clp": ganancia,
                    "apuestas": detalles
                })

        elif inv_sum <= 1.15:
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
            diferencia = min_retorno - total_real
            matched.append({
                "tipo": "MATCHED_BETTING",
                "deporte": deporte,
                "evento": f"{home} vs {away}",
                "fecha_utc": commence,
                "rentabilidad_pct": round(((1.0 / inv_sum) - 1.0) * 100, 2),
                "inversion_clp": total_real,
                "ganancia_neta_clp": diferencia,
                "apuestas": detalles
            })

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
