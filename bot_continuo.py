import hashlib
import os
import time
import requests

GAME_ID = os.getenv("GAME_ID", "869879")
GAME_JSON_URL = os.getenv(
    "GAME_JSON_URL",
    "https://gameday.tujonron.com/live/game/869879.json?t=_h06rKu3aW_HHiwci9JYYQ&e=1798353305",
)
X_USERNAME = os.getenv("X_USERNAME", "leones_cbbc")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", "")
MEMORIA_FILE = os.getenv("MEMORIA_FILE", f"id_memoria_{GAME_ID}.txt")
INTERVALO_SEGUNDOS = int(os.getenv("INTERVALO_SEGUNDOS", "10"))
ENVIAR_HISTORICO_AL_INICIO = (
    os.getenv("ENVIAR_HISTORICO_AL_INICIO", "false").lower() == "true"
)

PALABRAS_IGNORAR = {
    "pitch",
    "ball",
    "strike",
    "foul",
    "out",
    "in play",
    "in play, out(s)",
    "in play, run(s)",
    "en juego",
    "en juego, out(s)",
    "en juego, carrera(s)",
}

ULTIMOS_TEXTOS_ENVIADOS = []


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
        "[Bot]: Error: Faltan TELEGRAM_BOT_TOKEN o CHAT_ID en variables de entorno.",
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
    print(f"[Bot]: Error sendMessage status {res.status_code}: {res.text}", flush=True)
    return False
  except Exception as e:
    print(f"[Bot]: Error enviando a Telegram: {e}", flush=True)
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
      res = requests.get(url, headers=headers, timeout=9)
      print(
          f"[Bot]: Consultando {url} -> status {res.status_code}, len {len(res.text)}",
          flush=True,
      )
      if res.status_code == 200:
        return res.json()
    except Exception as e:
      print(f"[Bot]: Error consultando {url}: {e}", flush=True)
      continue

  return None


def formatear_ordinal_es(num_inn):
  try:
    n = int(num_inn)
  except (TypeError, ValueError):
    return str(num_inn) if num_inn else ""

  sufijos = {
      1: "1er inning",
      2: "2do inning",
      3: "3er inning",
      4: "4to inning",
      5: "5to inning",
      6: "6to inning",
      7: "7mo inning",
      8: "8vo inning",
      9: "9no inning",
  }
  if n in sufijos:
    return sufijos[n]
  if n % 10 == 1 and n % 100 != 11:
    return f"{n}er inning"
  if n % 10 == 2 and n % 100 != 12:
    return f"{n}do inning"
  if n % 10 == 3 and n % 100 != 13:
    return f"{n}er inning"
  return f"{n}to inning"


def extraer_contexto_marcador(data):
  ctx = {
      "away_abbr": "VIS",
      "home_abbr": "LOC",
      "away_runs": "0",
      "home_runs": "0",
      "inning_num": "",
      "is_top": True,
      "outs": "",
  }
  if not isinstance(data, dict):
    return ctx

  game = data.get("game") if isinstance(data.get("game"), dict) else {}
  game_data = (
      game.get("gameData") if isinstance(game.get("gameData"), dict) else {}
  )
  live_data = (
      game.get("liveData") if isinstance(game.get("liveData"), dict) else {}
  )

  teams = (
      game_data.get("teams") if isinstance(game_data.get("teams"), dict) else {}
  )
  for side, key_abbr in [("away", "away_abbr"), ("home", "home_abbr")]:
    t_obj = teams.get(side)
    if isinstance(t_obj, dict):
      abbr = (
          t_obj.get("abbreviation")
          or t_obj.get("abbrev")
          or t_obj.get("teamCode")
          or t_obj.get("shortName")
          or ""
      )
      if abbr:
        ctx[key_abbr] = str(abbr).strip().upper()

  linescore = (
      live_data.get("linescore")
      if isinstance(live_data.get("linescore"), dict)
      else {}
  )
  if linescore:
    l_teams = (
        linescore.get("teams")
        if isinstance(linescore.get("teams"), dict)
        else {}
    )
    for side, key_runs in [("away", "away_runs"), ("home", "home_runs")]:
      s_obj = l_teams.get(side)
      if isinstance(s_obj, dict) and s_obj.get("runs") is not None:
        ctx[key_runs] = str(s_obj.get("runs"))

    if linescore.get("currentInning") is not None:
      ctx["inning_num"] = str(linescore.get("currentInning"))
    if linescore.get("isTopInning") is not None:
      ctx["is_top"] = bool(linescore.get("isTopInning"))
    if linescore.get("outs") is not None:
      ctx["outs"] = str(linescore.get("outs"))

  return ctx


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
    return None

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
        return val.strip()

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
      return val.strip()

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
            return val.strip()

  return None


def formatear_jugada_estilo_x(play_obj, ctx):
  texto = extraer_texto_jugada(play_obj)
  if not texto:
    return None, None, None

  about = play_obj.get("about") if isinstance(play_obj, dict) else {}
  inning = ""
  is_top = ctx.get("is_top", True)
  at_bat_idx = ""
  outs = ctx.get("outs", "")

  if isinstance(about, dict):
    if about.get("inning") is not None:
      inning = str(about.get("inning"))
    if about.get("isTopInning") is not None:
      is_top = bool(about.get("isTopInning"))
    if about.get("atBatIndex") is not None:
      at_bat_idx = str(about.get("atBatIndex"))

  count = play_obj.get("count") if isinstance(play_obj, dict) else {}
  if isinstance(count, dict) and count.get("outs") is not None:
    outs = str(count.get("outs"))

  inning_str = inning or ctx.get("inning_num", "")
  ordinal_txt = formatear_ordinal_es(inning_str) if inning_str else ""
  flecha = "⬆️" if is_top else "⬇️"

  away_abbr = ctx.get("away_abbr", "VIS")
  home_abbr = ctx.get("home_abbr", "LOC")
  away_runs = ctx.get("away_runs", "0")
  home_runs = ctx.get("home_runs", "0")

  encabezado = f"🦁⚾ Leones del Caracas (@{X_USERNAME})"

  partes_pie = [f"#{away_abbr} {away_runs}-{home_runs} #{home_abbr}"]
  if ordinal_txt:
    partes_pie.append(f"{ordinal_txt} {flecha}")
  if outs != "":
    out_label = "out" if str(outs) == "1" else "outs"
    partes_pie.append(f"{outs} {out_label}")

  pie = " | ".join(partes_pie)
  mensaje = f"{encabezado}\n\n{texto}\n\n{pie}"

  identificador = f"{GAME_ID}:{at_bat_idx}:{inning_str}:{texto}"
  return identificador, mensaje, texto


def ya_se_envio_recientemente(texto_jugada):
  limpio = " ".join(texto_jugada.lower().strip().split())
  return limpio in ULTIMOS_TEXTOS_ENVIADOS


def registrar_envio_reciente(texto_jugada):
  limpio = " ".join(texto_jugada.lower().strip().split())
  ULTIMOS_TEXTOS_ENVIADOS.append(limpio)
  if len(ULTIMOS_TEXTOS_ENVIADOS) > 15:
    ULTIMOS_TEXTOS_ENVIADOS.pop(0)


def verificar_actualizacion():
  data = obtener_json_partido()
  if not data:
    print(
        "[Bot]: Aviso: No se pudo obtener JSON válido del partido en este ciclo.",
        flush=True,
    )
    return

  jugadas = extraer_jugadas_gameday(data)
  if not jugadas:
    print(
        "[Bot]: Aviso: No se encontraron jugadas en liveData.plays.",
        flush=True,
    )
    return

  ctx = extraer_contexto_marcador(data)
  memoria = cargar_memoria()
  primer_arranque_sin_memoria = (len(memoria) == 0) and (
      not ENVIAR_HISTORICO_AL_INICIO
  )

  if primer_arranque_sin_memoria:
    sincronizadas = 0
    for _, play_obj in jugadas:
      identificador, _, texto_limpio = formatear_jugada_estilo_x(play_obj, ctx)
      if not identificador:
        continue
      ev_hash = generar_hash(identificador)
      if ev_hash not in memoria:
        guardar_hash(ev_hash)
        memoria.add(ev_hash)
        sincronizadas += 1
      if texto_limpio:
        registrar_envio_reciente(texto_limpio)
    print(
        f"[Bot]: Sincronización inicial completada ({sincronizadas} jugadas"
        " previas marcadas sin enviar). Solo se enviarán jugadas nuevas.",
        flush=True,
    )
    return

  enviados_en_ciclo = 0
  for _, play_obj in jugadas:
    identificador, mensaje, texto_limpio = formatear_jugada_estilo_x(
        play_obj, ctx
    )
    if not mensaje or not texto_limpio:
      continue

    ev_hash = generar_hash(identificador)
    if ev_hash in memoria or ya_se_envio_recientemente(texto_limpio):
      continue

    if enviar_a_telegram(mensaje):
      guardar_hash(ev_hash)
      memoria.add(ev_hash)
      registrar_envio_reciente(texto_limpio)
      enviados_en_ciclo += 1
      print(f"[Bot]: ¡Jugada enviada! Hash: {ev_hash}", flush=True)
      time.sleep(1.5)

  if enviados_en_ciclo == 0:
    print(
        f"[Bot]: Sin jugadas nuevas válidas ({len(jugadas)} jugadas revisadas).",
        flush=True,
    )


def main():
  print(
      f"[Bot]: Iniciando bot continuo LVBP para juego #{GAME_ID} (memoria:"
      f" {MEMORIA_FILE}, intervalo: {INTERVALO_SEGUNDOS}s)...",
      flush=True,
  )
  while True:
    try:
      verificar_actualizacion()
    except Exception as err:
      print(f"[Bot]: Error en el bucle principal: {err}", flush=True)
    print(
        f"[Bot]: Reiniciando ciclo en {INTERVALO_SEGUNDOS} segundos...", flush=True
    )
    time.sleep(INTERVALO_SEGUNDOS)


if __name__ == "__main__":
  main()
