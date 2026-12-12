import hashlib
import os
import time
import requests

GAME_JSON_URL = os.getenv(
    "GAME_JSON_URL",
    "https://gameday.tujonron.com/live/game/869918.json?t=eUcLSyONuT-PzKfdLtMgEw&e=1797064505",
)
GAME_ID = os.getenv("GAME_ID", "869918")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", "")
MEMORIA_FILE = "id_memoria.txt"
INTERVALO_SEGUNDOS = 20

PALABRAS_IGNORAR = {
    "pitch",
    "ball",
    "strike",
    "foul",
    "out",
    "in play",
    "in play, out(s)",
    "in play, run(s)",
}


def cargar_memoria():
  if not os.path.exists(MEMORIA_FILE):
    return set()
  with open(MEMORIA_FILE, "r", encoding="utf-8") as f:
    return {line.strip() for line in f if line.strip()}


def guardar_hash(h):
  with open(MEMORIA_FILE, "a", encoding="utf-8") as f:
    f.write(h + "\n")


def generar_hash(texto_base):
  return hashlib.md5(texto_base.encode("utf-8")).hexdigest()


def es_texto_trivial(texto):
  limpio = " ".join(str(texto).lower().strip().split())
  if not limpio or len(limpio) < 10:
    return True
  if limpio in PALABRAS_IGNORAR:
    return True
  return False


def enviar_a_telegram(mensaje):
  if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
    print(
        "Error: Faltan TELEGRAM_BOT_TOKEN o CHAT_ID en variables de entorno.",
        flush=True,
    )
    return False

  url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
  try:
    res = requests.post(
        url,
        data={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": mensaje[:4096],
            "disable_web_page_preview": True,
        },
        timeout=15,
    )
    if res.status_code == 200:
      return True
    print(f"Error sendMessage status {res.status_code}: {res.text}", flush=True)
    return False
  except Exception as e:
    print(f"Error enviando a Telegram: {e}", flush=True)
    return False


def obtener_json_partido():
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
          " (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
      ),
      "Referer": "https://gameday.tujonron.com/",
      "Accept": "application/json, text/plain, */*",
  }

  urls_a_probar = [GAME_JSON_URL]
  sin_query = GAME_JSON_URL.split("?")[0]
  if sin_query not in urls_a_probar:
    urls_a_probar.append(sin_query)

  for url in urls_a_probar:
    try:
      res = requests.get(url, headers=headers, timeout=12)
      print(
          f"Consultando {url} -> status {res.status_code}, len {len(res.text)}",
          flush=True,
      )
      if res.status_code == 200:
        return res.json()
    except Exception as e:
      print(f"Error consultando {url}: {e}", flush=True)
      continue

  return None


def extraer_jugadas_gameday(data):
  jugadas = []
  if not isinstance(data, dict):
    return jugadas

  game = data.get("game")
  if isinstance(game, dict):
    live_data = game.get("liveData")
    if isinstance(live_data, dict):
      plays = live_data.get("plays")
      if isinstance(plays, dict):
        all_plays = plays.get("allPlays")
        if isinstance(all_plays, list):
          for idx, p in enumerate(all_plays):
            jugadas.append((f"allPlays[{idx}]", p))
        current_play = plays.get("currentPlay")
        if isinstance(current_play, dict):
          jugadas.append(("currentPlay", current_play))

  return jugadas


def extraer_texto_jugada(play_obj):
  if not isinstance(play_obj, dict):
    return None, ""

  # 1. Buscar en result.description / result.desc / result.text
  result = play_obj.get("result")
  if isinstance(result, dict):
    for k in [
        "description_es",
        "desc_es",
        "description",
        "desc",
        "text",
        "summary",
    ]:
      val = result.get(k)
      if isinstance(val, str) and not es_texto_trivial(val):
        return val.strip(), str(result.get("rbi", "") or "")

  # 2. Buscar en el nivel superior de la jugada
  for k in [
      "description_es",
      "desc_es",
      "description",
      "desc",
      "text",
      "summary",
  ]:
    val = play_obj.get(k)
    if isinstance(val, str) and not es_texto_trivial(val):
      return val.strip(), ""

  # 3. Revisar playEvents por si trae descripciones de eventos/cambios
  play_events = play_obj.get("playEvents")
  if isinstance(play_events, list):
    for ev in reversed(play_events):
      if not isinstance(ev, dict):
        continue
      details = ev.get("details")
      if isinstance(details, dict):
        for k in ["description_es", "desc_es", "description", "desc", "text"]:
          val = details.get(k)
          if isinstance(val, str) and not es_texto_trivial(val):
            return val.strip(), ""

  return None, ""


def formatear_jugada(ruta, play_obj):
  texto, _ = extraer_texto_jugada(play_obj)
  if not texto:
    return None, None

  about = play_obj.get("about") if isinstance(play_obj, dict) else {}
  inning = ""
  half = ""
  if isinstance(about, dict):
    inning = about.get("inning") or ""
    half = about.get("halfInning") or about.get("isTopInning") or ""

  at_bat_idx = ""
  if isinstance(about, dict):
    at_bat_idx = about.get("atBatIndex") or ""

  identificador = f"{ruta}:{at_bat_idx}:{texto}"
  encabezado = f"🦁⚾ Leones del Caracas (Juego #{GAME_ID})"
  if inning:
    encabezado += f" | Inn {inning}"
  if half:
    encabezado += f" ({half})"

  mensaje = f"{encabezado}\n\n{texto}"
  return identificador, mensaje


def verificar_actualizacion():
  data = obtener_json_partido()
  if not data:
    print(
        "Aviso: No se pudo obtener JSON válido del partido en este ciclo.",
        flush=True,
    )
    return

  jugadas = extraer_jugadas_gameday(data)
  if not jugadas:
    game_keys = (
        list(data["game"].keys())
        if isinstance(data, dict) and isinstance(data.get("game"), dict)
        else []
    )
    live_keys = (
        list(data["game"]["liveData"].keys())
        if isinstance(data, dict)
        and isinstance(data.get("game"), dict)
        and isinstance(data["game"].get("liveData"), dict)
        else []
    )
    print(
        f"Aviso: No se encontraron jugadas en liveData.plays. game={game_keys},"
        f" liveData={live_keys}",
        flush=True,
    )
    return

  ultima_ruta, ultima_jugada = jugadas[-1]
  if isinstance(ultima_jugada, dict):
    print(
        f"Muestra última jugada ({ultima_ruta}):"
        f" claves={list(ultima_jugada.keys())}"
        f" result={str(ultima_jugada.get('result'))[:180]}",
        flush=True,
    )

  memoria = cargar_memoria()
  enviados_en_ciclo = 0

  for ruta, play_obj in jugadas:
    identificador, mensaje = formatear_jugada(ruta, play_obj)
    if not mensaje:
      continue

    ev_hash = generar_hash(identificador)
    if ev_hash in memoria:
      continue

    if enviar_a_telegram(mensaje):
      guardar_hash(ev_hash)
      memoria.add(ev_hash)
      enviados_en_ciclo += 1
      print(f"[Bot]: ¡Jugada enviada! Hash: {ev_hash}", flush=True)
      time.sleep(1.5)

  if enviados_en_ciclo == 0:
    print(
        f"Sin jugadas nuevas válidas ({len(jugadas)} jugadas revisadas).",
        flush=True,
    )


def main():
  print("Iniciando bot continuo de jugadas LVBP...", flush=True)
  while True:
    try:
      verificar_actualizacion()
    except Exception as err:
      print(f"Error en el bucle principal: {err}", flush=True)
    print(
        f"Reiniciando ciclo en {INTERVALO_SEGUNDOS} segundos...", flush=True
    )
    time.sleep(INTERVALO_SEGUNDOS)


if __name__ == "__main__":
  main()
