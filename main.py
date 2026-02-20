from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from rugby_cantabria_scraper import scrape_all_data
import uvicorn
import time
import os

app = FastAPI(
    title="API Rugby Cantabria",
    description="API para obtener calendario, resultados y clasificación",
    version="3.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── CACHÉ EN MEMORIA CON TTL ─────────────────────────────────────────────────
# Almacenamos los datos y el timestamp del último scraping.
# Si la caché es reciente (menos de 5 minutos), devolvemos datos cacheados
# en lugar de hacer un nuevo scraping completo. Esto evita la lentitud al
# refrescar la app repetidamente.

_cache = {
    "data": None,
    "timestamp": 0.0
}
CACHE_TTL_SEGUNDOS = 300  # 5 minutos

def obtener_datos_con_cache() -> dict:
    """
    Devuelve los datos del scraper desde caché si son recientes.
    Si han pasado más de CACHE_TTL_SEGUNDOS, vuelve a hacer scraping.
    """
    ahora = time.time()
    tiempo_transcurrido = ahora - _cache["timestamp"]

    if _cache["data"] is not None and tiempo_transcurrido < CACHE_TTL_SEGUNDOS:
        print(f"[CACHE] Usando datos en caché (hace {int(tiempo_transcurrido)}s)")
        return _cache["data"]

    print("[SCRAPE] Cache expirado o vacío. Haciendo scraping...")
    datos = scrape_all_data()
    _cache["data"] = datos
    _cache["timestamp"] = ahora
    return datos


# ─── ENDPOINTS ────────────────────────────────────────────────────────────────

@app.get("/calendario", summary="Obtener el calendario completo de partidos")
def obtener_calendario():
    """Devuelve todos los partidos (jugados y pendientes)."""
    try:
        data = obtener_datos_con_cache()
        return data.get("matches", [])
    except Exception as e:
        print(f"Error al obtener calendario: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/resultados", summary="Obtener resultados de partidos jugados")
def obtener_resultados():
    """Devuelve solo los partidos que ya tienen resultado."""
    try:
        data = obtener_datos_con_cache()
        matches = data.get("matches", [])

        # Un partido tiene resultado si su estado es 'Jugado' o 'Jugado+Incomparecencia'
        # o si el campo 'resultado' contiene un marcador numérico tipo "10-5"
        resultados = [
            m for m in matches
            if m.get("estado") in ("Jugado", "Jugado+Incomparecencia")
            or (m.get("resultado") and
                bool(__import__('re').search(r'\d+-\d+', m.get("resultado", ""))))
        ]
        return resultados
    except Exception as e:
        print(f"Error al obtener resultados: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/clasificacion", summary="Obtener la tabla de clasificación")
def obtener_clasificacion():
    """Devuelve la tabla de clasificación completa."""
    try:
        data = obtener_datos_con_cache()
        return data.get("classification", [])
    except Exception as e:
        print(f"Error al obtener clasificación: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/cache/limpiar", summary="Forzar actualización de datos (invalida la caché)")
def limpiar_cache():
    """Invalida la caché para forzar un nuevo scraping en la próxima petición."""
    _cache["data"] = None
    _cache["timestamp"] = 0.0
    return {"mensaje": "Caché limpiada. Los datos se actualizarán en la próxima petición."}


@app.get("/estado", summary="Ver estado de la caché")
def estado_cache():
    """Devuelve información sobre el estado actual de la caché."""
    ahora = time.time()
    if _cache["data"] is None:
        return {"cache_activa": False, "segundos_restantes": 0}
    tiempo_restante = max(0, CACHE_TTL_SEGUNDOS - (ahora - _cache["timestamp"]))
    return {
        "cache_activa": True,
        "segundos_restantes": int(tiempo_restante),
        "partidos_en_cache": len(_cache["data"].get("matches", [])),
        "clasificacion_en_cache": len(_cache["data"].get("classification", []))
    }


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
