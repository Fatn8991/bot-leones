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
  limpio = " ".join(texto.lower().strip().split())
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


def extraer_eventos(data):
  eventos = []
  claves_candidatas = [
      "plays",
      "play_by_play",
      "playByPlay",
      "events",
      "actions",
      "log",
      "items",
      "feed",
      "pbp",
      "innings",
  ]

  def buscar_en_estructura(obj, ruta=""):
    if isinstance(obj, dict):
      for k, v in obj.items():
        k_lower = str(k).lower()
        if isinstance(v, list) and v and any(c in k_lower for c in claves_candidatas):
          for idx, elem in enumerate(v):
            eventos.append((f"{ruta}.{k}[{idx}]", elem))
        elif isinstance(v, (dict, list)):
          buscar_en_estructura(v, f"{ruta}.{k}")
    elif isinstance(obj, list):
      for idx, elem in enumerate(obj):
        if isinstance(elem, (dict, list)):
          buscar_en_estructura(elem, f"{ruta}[{idx}]")

  buscar_en_estructura(data, "root")
  return eventos


def formatear_evento(ruta, elem):
  if isinstance(elem, str):
    texto = elem.strip()
    if es_texto_trivial(texto):
      return None, None
    return texto, f"🦁⚾ Leones del Caracas (Juego #{GAME_ID})\n\n{texto}"

  if not isinstance(elem, dict):
    return None, None

  posibles_textos = [
      "description_es",
      "desc_es",
      "play_es",
      "text_es",
      "description",
      "desc",
      "text",
      "play",
      "summary",
      "message",
      "title",
      "detail",
      "comment",
      "label",
  ]
  texto_principal = ""
  for clave in posibles_textos:
    val = elem.get(clave)
    if isinstance(val, str) and not es_texto_trivial(val):
      texto_principal = val.strip()
      break

  if not texto_principal:
    # Buscar strings más largos dentro del diccionario que no sean triviales
    candidatos_largos = []
    for v in elem.values():
      if isinstance(v, str) and not es_texto_trivial(v):
        candidatos_largos.append(v.strip())
    if candidatos_largos:
      texto_principal = max(candidatos_largos, key=len)

  if not texto_principal or es_texto_trivial(texto_principal):
    return None, None

  inning = (
      elem.get("inning")
      or elem.get("half")
      or elem.get("inning_half")
      or elem.get("inn")
      or ""
  )
  marcador = (
      elem.get("score")
      or elem.get("scoreText")
      or elem.get("marcador")
      or ""
  )
  identificador = (
      elem.get("id")
      or elem.get("play_id")
      or elem.get("event_id")
      or elem.get("seq")
      or elem.get("sequence")
      or f"{ruta}:{texto_principal}"
  )

  encabezado = f"🦁⚾ Leones del Caracas (Juego #{GAME_ID})"
  if inning:
    encabezado += f" | {inning}"
  if marcador:
    encabezado += f" | {marcador}"

  mensaje = f"{encabezado}\n\n{texto_principal}"
  return str(identificador), mensaje


def verificar_actualizacion():
  data = obtener_json_partido()
  if not data:
    print(
        "Aviso: No se pudo obtener JSON válido del partido en este ciclo.",
        flush=True,
    )
    return

  if isinstance(data, dict):
    print(f"Claves raíz del JSON: {list(data.keys())}", flush=True)
    if isinstance(data.get("game"), dict):
      print(f"Claves dentro de game: {list(data['game'].keys())}", flush=True)

  eventos = extraer_eventos(data)
  if not eventos:
    print(
        "Aviso: No se detectaron listas de jugadas con las claves esperadas."
        " Muestra parcial:",
        str(data)[:300],
        flush=True,
    )
    return

  ultimo_ruta, ultimo_elem = eventos[-1]
  if isinstance(ultimo_elem, dict):
    print(
        f"Muestra último evento ({ultimo_ruta}) claves={list(ultimo_elem.keys())} "
        f"vals={str(ultimo_elem)[:260]}",
        flush=True,
    )

  memoria = cargar_memoria()
  enviados_en_ciclo = 0

  for ruta, elem in eventos:
    identificador, mensaje = formatear_evento(ruta, elem)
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
        f"Sin jugadas nuevas válidas ({len(eventos)} eventos revisados).",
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
