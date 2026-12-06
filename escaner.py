import os
import json
import requests
from datetime import datetime, timezone, timedelta

API_KEY = os.environ.get("ODDS_API_KEY")
PRESUPUESTO_CLP = 90000

def redondear_500(valor):
    return max(500, int(round(valor / 500.0) * 500))

def consultar_cuotas():
    surebets = []
    matched = []
    creditos_restantes = "N/A"
    diagnostico_api = "OK"
    
    if not API_KEY:
        diagnostico_api = "ERROR: Secreto ODDS_API_KEY vacio o no configurado en este repo"
        eventos = []
    else:
        url = "https://the-odds-api.com"
        params = {
            "apiKey": API_KEY.strip(),
            "regions": "eu,uk",
            "markets": "h2h",
            "oddsFormat": "decimal"
        }
        try:
            resp = requests.get(url, params=params, timeout=20)
            creditos_restantes = resp.headers.get("x-requests-remaining", "N/A")
            if resp.status_code != 200:
                diagnostico_api = f"HTTP {resp.status_code}: {resp.text[:120]}"
                eventos = []
            else:
                eventos = resp.json()
                diagnostico_api = f"HTTP 200 · {len(eventos)} partidos recibidos"
        except Exception as e:
            diagnostico_api = f"Excepcion: {str(e)[:120]}"
            eventos = []

    for ev in eventos:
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
                    "cuota": info["casa"],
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

        elif inv_sum <= 1.12:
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
