"""
Catalogue des effets audio.

Deux familles d'effets coexistent.

- Les effets « numpy » (gain, balance, saturation, fondus...) traitent un
  bloc PCM float32 stéréo. Ils reçoivent les valeurs des paramètres au début
  et à la fin du bloc, ce qui permet de les animer par images clés sans
  craquement (rampe linéaire à l'intérieur du bloc).
- Les effets « FFmpeg » (égaliseur, compresseur, écho, réverbération...) sont
  décrits par une chaîne de filtres FFmpeg. Ces filtres ont une mémoire
  (queue d'écho, enveloppe du compresseur) : leurs réglages sont fixes sur
  toute la durée du clip.

Le moteur (audio_engine.py) applique la pile d'un clip dans l'ordre, en
regroupant les effets FFmpeg consécutifs dans un même graphe.
"""

import numpy as np

from src.processing.effect_types import AudioContext, EffectInfo, ParamDef

AUDIO_CATEGORIES: list[str] = [
    "Audio - Volume et dynamique",
    "Audio - Égaliseur et filtres",
    "Audio - Distorsion",
    "Audio - Espace et modulation",
    "Audio - Restauration et voix",
    "Audio - Stéréo",
]

VOLUME_MIN_DB = -60.0  # en dessous : silence


def db_to_gain(db) -> np.ndarray | float:
    """Décibels -> facteur linéaire (le minimum de l'échelle vaut le silence)."""
    db = np.asarray(db, dtype=np.float32)
    gain = np.power(10.0, db / 20.0, dtype=np.float32)
    gain = np.where(db <= VOLUME_MIN_DB, 0.0, gain).astype(np.float32)
    return float(gain) if gain.ndim == 0 else gain


def _ramp(v0: float, v1: float, n: int) -> np.ndarray:
    """Valeur par échantillon (colonne) qui passe de v0 à v1 sur le bloc."""
    if n <= 0:
        return np.zeros((0, 1), np.float32)
    if abs(float(v1) - float(v0)) < 1e-9:
        return np.full((n, 1), float(v0), np.float32)
    return np.linspace(float(v0), float(v1), n, dtype=np.float32)[:, None]


# Effets numpy (animables)

def _gain(pcm, p0, p1, ctx):
    g0, g1 = db_to_gain(p0["gain"]), db_to_gain(p1["gain"])
    if g0 == 1.0 and g1 == 1.0:
        return pcm
    return pcm * _ramp(g0, g1, len(pcm))


def balance_gains(balance) -> tuple:
    """Balance -100 (gauche) .. +100 (droite) -> gains (gauche, droite)."""
    b = np.asarray(balance, dtype=np.float32) / 100.0
    left = np.minimum(1.0, 1.0 - b)
    right = np.minimum(1.0, 1.0 + b)
    return left, right


def _balance(pcm, p0, p1, ctx):
    b0, b1 = float(p0["balance"]), float(p1["balance"])
    if b0 == 0 and b1 == 0:
        return pcm
    left, right = balance_gains(_ramp(b0, b1, len(pcm))[:, 0])
    out = pcm.copy()
    out[:, 0] *= left
    out[:, 1] *= right
    return out


def _fade(pcm, p0, p1, ctx):
    fade_in, fade_out = float(p0["fade_in"]), float(p0["fade_out"])
    if fade_in <= 0 and fade_out <= 0:
        return pcm
    t = ctx.time + np.arange(len(pcm), dtype=np.float32) / ctx.rate
    factor = np.ones(len(pcm), np.float32)
    if fade_in > 0:
        factor = np.minimum(factor, t / fade_in)
    if fade_out > 0:
        factor = np.minimum(factor, (ctx.duration - t) / fade_out)
    factor = np.clip(factor, 0.0, 1.0)
    if p0["curve"] == "smooth":
        factor = np.sin(factor * np.pi / 2.0)
    elif p0["curve"] == "exp":
        factor = factor * factor
    return pcm * factor[:, None]


def _shape(x: np.ndarray, mode: str) -> np.ndarray:
    if mode == "hard":
        return np.clip(x, -1.0, 1.0)
    if mode == "tube":
        # Courbe asymétrique : ajoute des harmoniques paires, comme un ampli à lampes
        bias = 0.25
        return np.tanh(x + bias) - np.tanh(bias)
    if mode == "fuzz":
        return np.sign(x) * (1.0 - np.exp(-np.abs(x) * 2.0))
    return np.tanh(x)


def _saturation(pcm, p0, p1, ctx):
    n = len(pcm)
    drive = db_to_gain(_ramp(p0["drive"], p1["drive"], n))
    wet = _shape(pcm * drive, p0["mode"])
    wet *= db_to_gain(_ramp(p0["output"], p1["output"], n))
    mix = _ramp(p0["mix"], p1["mix"], n) / 100.0
    return pcm * (1.0 - mix) + wet * mix


def _mono(pcm, p0, p1, ctx):
    a = _ramp(p0["amount"], p1["amount"], len(pcm)) / 100.0
    mid = pcm.mean(axis=1, keepdims=True)
    return pcm * (1.0 - a) + mid * a


def _channels(pcm, p0, p1, ctx):
    out = pcm
    if p0["swap"]:
        out = out[:, ::-1]
    phase = p0["invert"]
    if phase != "none":
        out = out.copy()
        if phase in ("left", "both"):
            out[:, 0] *= -1.0
        if phase in ("right", "both"):
            out[:, 1] *= -1.0
    return np.ascontiguousarray(out)


# Effets FFmpeg (réglages fixes)

def _lin(db: float) -> float:
    return float(10.0 ** (float(db) / 20.0))


def _eq3(p):
    out = []
    if p["bass"]:
        out.append(("bass", f"g={p['bass']}:f={p['bass_freq']}"))
    if p["mid"]:
        out.append(("equalizer", f"f={p['mid_freq']}:t=q:w=0.9:g={p['mid']}"))
    if p["treble"]:
        out.append(("treble", f"g={p['treble']}:f={p['treble_freq']}"))
    return out


def _param_eq(p):
    if not p["gain"]:
        return []
    return [("equalizer", f"f={p['freq']}:t=q:w={p['q']}:g={p['gain']}")]


def _lowpass(p):
    return [("lowpass", f"f={p['freq']}:p=2")] * (2 if p["steep"] else 1)


def _highpass(p):
    return [("highpass", f"f={p['freq']}:p=2")] * (2 if p["steep"] else 1)


def _bandpass(p):
    low = max(20.0, float(p["center"]) / (2.0 ** (float(p["width"]) / 2.0)))
    high = min(20000.0, float(p["center"]) * (2.0 ** (float(p["width"]) / 2.0)))
    return [("highpass", f"f={low:.1f}:p=2"), ("lowpass", f"f={high:.1f}:p=2")]


def _compressor(p):
    return [(
        "acompressor",
        f"threshold={max(0.000976563, _lin(p['threshold'])):.6f}:ratio={p['ratio']}"
        f":attack={p['attack']}:release={p['release']}"
        f":makeup={max(1.0, _lin(p['makeup'])):.4f}:knee=2.8",
    )]


def _limiter(p):
    return [(
        "alimiter",
        f"limit={max(0.0625, _lin(p['ceiling'])):.5f}:attack={p['attack']}"
        f":release={p['release']}:level=0",
    )]


def _gate(p):
    return [(
        "agate",
        f"threshold={max(0.0001, _lin(p['threshold'])):.6f}:ratio={p['ratio']}"
        f":attack={p['attack']}:release={p['release']}:range={max(0.0001, _lin(p['range'])):.6f}",
    )]


def _bitcrusher(p):
    return [(
        "acrusher",
        f"bits={p['bits']}:samples={p['downsample']}:mix={float(p['mix']) / 100.0:.3f}:mode=lin",
    )]


def _taps(base_ms: float, count: int, decay: float, wet: float, spread: tuple[float, ...] | None = None):
    """Retards et atténuations d'une série de réflexions, plus le gain de sortie qui évite de saturer."""
    delays, decays = [], []
    level = min(1.0, 2.0 * wet)
    total = 0.0
    for i in range(count):
        factor = spread[i] if spread else (i + 1)
        d = max(0.001, min(1.0, decay ** (i + 1) * level))
        total += d
        delays.append(f"{max(1.0, base_ms * factor):.1f}")
        decays.append(f"{d:.4f}")
    dry = 1.0 - 0.5 * max(0.0, wet - 0.5)  # au-delà de 50 %, le son direct baisse
    out_gain = 1.0 / (dry + 0.5 * total)
    return "|".join(delays), "|".join(decays), dry, min(1.0, out_gain)


def _echo(p):
    delays, decays, dry, out = _taps(
        float(p["delay"]), int(p["repeats"]), float(p["feedback"]) / 100.0, float(p["mix"]) / 100.0
    )
    return [("aecho", f"in_gain={dry:.3f}:out_gain={out:.3f}:delays={delays}:decays={decays}")]


_REVERB_SPREAD = (1.0, 1.37, 1.71, 2.13, 2.57, 3.11, 3.67, 4.29)


def _reverb(p):
    base = 15.0 + float(p["size"]) * 1.2  # 15 à 135 ms entre les premières réflexions
    decay = 0.35 + float(p["decay"]) / 100.0 * 0.6
    delays, decays, dry, out = _taps(
        base, len(_REVERB_SPREAD), decay, float(p["mix"]) / 100.0, _REVERB_SPREAD
    )
    chain = [("aecho", f"in_gain={dry:.3f}:out_gain={out:.3f}:delays={delays}:decays={decays}")]
    if float(p["damping"]) > 0:
        chain.append(("treble", f"g={-float(p['damping']) * 0.12:.2f}:f=4000"))
    return chain


def _chorus(p):
    depth = max(0.1, float(p["depth"]) / 50.0)
    speed = float(p["speed"])
    wet = float(p["mix"]) / 100.0
    return [(
        "chorus",
        f"{1.0 - 0.4 * wet:.3f}:0.9:45|55|65:{0.5 * wet:.3f}|{0.45 * wet:.3f}|{0.4 * wet:.3f}"
        f":{speed:.2f}|{speed * 1.3:.2f}|{speed * 0.7:.2f}:{2.0 * depth:.2f}|{2.3 * depth:.2f}|{1.7 * depth:.2f}",
    )]


def _flanger(p):
    return [(
        "flanger",
        f"delay={p['delay']}:depth={p['depth']}:regen={p['feedback']}"
        f":speed={p['speed']}:width={p['mix']}",
    )]


def _phaser(p):
    return [("aphaser", f"in_gain=0.6:out_gain=1:speed={p['speed']}:decay={float(p['depth']) / 100.0 * 0.9:.3f}:type=t")]


def _tremolo(p):
    return [("tremolo", f"f={p['speed']}:d={float(p['depth']) / 100.0:.3f}")]


def _vibrato(p):
    return [("vibrato", f"f={p['speed']}:d={float(p['depth']) / 100.0:.3f}")]


def _pitch(p):
    semis = float(p["semitones"]) + float(p["cents"]) / 100.0
    if abs(semis) < 1e-3:
        return []
    ratio = 2.0 ** (semis / 12.0)
    rate = 44100
    # On rejoue plus vite ou plus lentement (hauteur), puis on rétablit la durée
    chain = [("asetrate", f"r={int(round(rate * ratio))}"), ("aresample", f"{rate}")]
    tempo = 1.0 / ratio
    while tempo < 0.5:
        chain.append(("atempo", "0.5"))
        tempo /= 0.5
    while tempo > 2.0:
        chain.append(("atempo", "2.0"))
        tempo /= 2.0
    chain.append(("atempo", f"{tempo:.6f}"))
    return chain


def _denoise(p):
    return [("afftdn", f"nr={p['reduction']}:nf={p['floor']}:tn=1" if p["track"] else f"nr={p['reduction']}:nf={p['floor']}")]


def _deesser(p):
    return [("deesser", f"i={float(p['intensity']) / 100.0:.3f}:m=0.5:f={float(p['freq']) / 100.0:.3f}")]


def _stereo_width(p):
    return [("extrastereo", f"m={float(p['width']) / 100.0:.3f}:c=0")]


def _db(pid: str, label: str, default: float, lo: float, hi: float) -> ParamDef:
    return ParamDef(pid, label, "float", default, lo, hi, 0.5, 1, " dB")


def _ms(pid: str, label: str, default: float, lo: float, hi: float) -> ParamDef:
    return ParamDef(pid, label, "float", default, lo, hi, 1, 0, " ms")


def _hz(pid: str, label: str, default: float, lo: float, hi: float) -> ParamDef:
    return ParamDef(pid, label, "float", default, lo, hi, 10, 0, " Hz")


def _pct(pid: str, label: str, default: float, lo: float = 0, hi: float = 100) -> ParamDef:
    return ParamDef(pid, label, "float", default, lo, hi, 1, 0, " %")


_DYN, _EQ, _DIST, _SPACE, _VOICE, _STEREO = AUDIO_CATEGORIES


def _audio(effect_id, name, icon, category, description, params, process=None, filters=None, time_dependent=False):
    return EffectInfo(
        effect_id, name, icon, category, description, tuple(params),
        time_dependent=time_dependent, domain="audio",
        audio_process=process, audio_filters=filters,
    )


AUDIO_EFFECTS: list[EffectInfo] = [
    _audio(
        "audio_gain", "Gain", "♪", _DYN,
        "Augmente ou baisse le niveau sonore (s'anime par images clés).",
        [_db("gain", "Gain", 0.0, VOLUME_MIN_DB, 40.0)], process=_gain,
    ),
    _audio(
        "audio_fade", "Fondu audio", "◿", _DYN,
        "Fait monter le son au début du clip et le fait descendre à la fin.",
        [
            ParamDef("fade_in", "Entrée", "float", 1.0, 0, 30, 0.05, 2, " s"),
            ParamDef("fade_out", "Sortie", "float", 1.0, 0, 30, 0.05, 2, " s"),
            ParamDef("curve", "Courbe", "choice", "smooth", choices=(
                ("linear", "Linéaire"), ("smooth", "Puissance constante"), ("exp", "Exponentielle"),
            )),
        ],
        process=_fade, time_dependent=True,
    ),
    _audio(
        "audio_compressor", "Compresseur", "⊟", _DYN,
        "Réduit l'écart entre les sons forts et faibles, pour une voix plus régulière.",
        [
            _db("threshold", "Seuil", -18.0, -60.0, 0.0),
            ParamDef("ratio", "Ratio", "float", 4.0, 1, 20, 0.5, 1, " :1"),
            _ms("attack", "Attaque", 20.0, 0.1, 500),
            _ms("release", "Relâchement", 250.0, 10, 2000),
            _db("makeup", "Compensation", 3.0, 0.0, 24.0),
        ],
        filters=_compressor,
    ),
    _audio(
        "audio_limiter", "Limiteur", "⊤", _DYN,
        "Empêche le son de dépasser un plafond, pour éviter la saturation numérique.",
        [
            _db("ceiling", "Plafond", -1.0, -24.0, 0.0),
            _ms("attack", "Attaque", 5.0, 0.1, 80),
            _ms("release", "Relâchement", 50.0, 1, 1000),
        ],
        filters=_limiter,
    ),
    _audio(
        "audio_gate", "Porte de bruit", "⊓", _DYN,
        "Coupe le son quand il passe sous un seuil (souffle, bruit de fond entre les phrases).",
        [
            _db("threshold", "Seuil", -40.0, -80.0, 0.0),
            ParamDef("ratio", "Ratio", "float", 4.0, 1, 9000, 1, 0, " :1"),
            _ms("attack", "Attaque", 10.0, 0.1, 500),
            _ms("release", "Relâchement", 200.0, 10, 3000),
            _db("range", "Atténuation", -40.0, -80.0, 0.0),
        ],
        filters=_gate,
    ),
    _audio(
        "audio_eq3", "Égaliseur 3 bandes", "≋", _EQ,
        "Renforce ou atténue les graves, les médiums et les aigus.",
        [
            _db("bass", "Graves", 0.0, -24.0, 24.0),
            _hz("bass_freq", "Fréq. graves", 120.0, 30, 500),
            _db("mid", "Médiums", 0.0, -24.0, 24.0),
            _hz("mid_freq", "Fréq. médiums", 1000.0, 200, 5000),
            _db("treble", "Aigus", 0.0, -24.0, 24.0),
            _hz("treble_freq", "Fréq. aigus", 6000.0, 2000, 16000),
        ],
        filters=_eq3,
    ),
    _audio(
        "audio_param_eq", "Égaliseur paramétrique", "∿", _EQ,
        "Agit sur une seule bande de fréquences, réglable finement.",
        [
            _hz("freq", "Fréquence", 1000.0, 20, 20000),
            _db("gain", "Gain", 0.0, -24.0, 24.0),
            ParamDef("q", "Largeur (Q)", "float", 1.0, 0.1, 10, 0.1, 1),
        ],
        filters=_param_eq,
    ),
    _audio(
        "audio_lowpass", "Passe-bas", "⌒", _EQ,
        "Ne garde que les fréquences graves (son étouffé, à travers un mur).",
        [_hz("freq", "Fréquence", 2000.0, 50, 20000), ParamDef("steep", "Pente raide", "bool", False)],
        filters=_lowpass,
    ),
    _audio(
        "audio_highpass", "Passe-haut", "⌓", _EQ,
        "Retire les graves (souffle du vent, ronflement, bruits de manipulation).",
        [_hz("freq", "Fréquence", 100.0, 20, 8000), ParamDef("steep", "Pente raide", "bool", False)],
        filters=_highpass,
    ),
    _audio(
        "audio_bandpass", "Passe-bande", "⏜", _EQ,
        "Ne garde qu'une bande de fréquences (effet téléphone, radio).",
        [
            _hz("center", "Centre", 1500.0, 100, 10000),
            ParamDef("width", "Largeur", "float", 2.0, 0.3, 6, 0.1, 1, " oct."),
        ],
        filters=_bandpass,
    ),
    _audio(
        "audio_saturation", "Saturation", "⚡", _DIST,
        "Fait saturer le son pour le réchauffer ou le distordre (s'anime par images clés).",
        [
            _db("drive", "Attaque (drive)", 12.0, 0.0, 40.0),
            ParamDef("mode", "Type", "choice", "soft", choices=(
                ("soft", "Douce (bande)"), ("tube", "Lampe"), ("hard", "Dure (écrêtage)"), ("fuzz", "Fuzz"),
            )),
            _pct("mix", "Mélange", 100.0),
            _db("output", "Sortie", -6.0, -30.0, 12.0),
        ],
        process=_saturation,
    ),
    _audio(
        "audio_bitcrusher", "Bitcrusher", "▚", _DIST,
        "Réduit la résolution du son pour un rendu de vieille console de jeu.",
        [
            ParamDef("bits", "Bits", "float", 8.0, 1, 16, 1, 0),
            ParamDef("downsample", "Sous-échantillonnage", "float", 4.0, 1, 50, 1, 0, " x"),
            _pct("mix", "Mélange", 100.0),
        ],
        filters=_bitcrusher,
    ),
    _audio(
        "audio_echo", "Écho", "⟲", _SPACE,
        "Répète le son avec un retard qui s'atténue.",
        [
            _ms("delay", "Retard", 350.0, 20, 2000),
            _pct("feedback", "Atténuation", 50.0, 5, 90),
            ParamDef("repeats", "Répétitions", "int", 3, 1, 8),
            _pct("mix", "Mélange", 50.0),
        ],
        filters=_echo,
    ),
    _audio(
        "audio_reverb", "Réverbération", "◎", _SPACE,
        "Place le son dans une pièce, de la petite salle à la cathédrale.",
        [
            _pct("size", "Taille de la pièce", 40.0),
            _pct("decay", "Durée", 50.0),
            _pct("damping", "Amortissement", 30.0),
            _pct("mix", "Mélange", 35.0),
        ],
        filters=_reverb,
    ),
    _audio(
        "audio_chorus", "Chorus", "≈", _SPACE,
        "Double le son avec de légers décalages pour l'épaissir.",
        [
            ParamDef("speed", "Vitesse", "float", 0.5, 0.1, 5, 0.1, 1, " Hz"),
            _pct("depth", "Profondeur", 50.0),
            _pct("mix", "Mélange", 50.0),
        ],
        filters=_chorus,
    ),
    _audio(
        "audio_flanger", "Flanger", "≀", _SPACE,
        "Effet de balayage métallique (avion qui passe).",
        [
            _ms("delay", "Retard", 2.0, 0, 30),
            _ms("depth", "Profondeur", 4.0, 0, 10),
            ParamDef("feedback", "Réinjection", "float", 20.0, -95, 95, 1, 0, " %"),
            ParamDef("speed", "Vitesse", "float", 0.5, 0.1, 10, 0.1, 1, " Hz"),
            _pct("mix", "Mélange", 70.0),
        ],
        filters=_flanger,
    ),
    _audio(
        "audio_phaser", "Phaser", "⦚", _SPACE,
        "Balayage de phase doux et tourbillonnant.",
        [ParamDef("speed", "Vitesse", "float", 0.5, 0.1, 2, 0.1, 1, " Hz"), _pct("depth", "Profondeur", 50.0)],
        filters=_phaser,
    ),
    _audio(
        "audio_tremolo", "Trémolo", "∼", _SPACE,
        "Fait varier le volume de façon régulière.",
        [ParamDef("speed", "Vitesse", "float", 5.0, 0.1, 20, 0.1, 1, " Hz"), _pct("depth", "Profondeur", 50.0)],
        filters=_tremolo,
    ),
    _audio(
        "audio_vibrato", "Vibrato", "⌇", _SPACE,
        "Fait varier légèrement la hauteur du son.",
        [ParamDef("speed", "Vitesse", "float", 5.0, 0.1, 20, 0.1, 1, " Hz"), _pct("depth", "Profondeur", 50.0)],
        filters=_vibrato,
    ),
    _audio(
        "audio_pitch", "Hauteur (pitch)", "♯", _VOICE,
        "Rend la voix plus aiguë ou plus grave sans changer la durée.",
        [
            ParamDef("semitones", "Demi-tons", "int", 0, -12, 12),
            ParamDef("cents", "Centièmes", "int", 0, -100, 100),
        ],
        filters=_pitch,
    ),
    _audio(
        "audio_denoise", "Réduction de bruit", "⊘", _VOICE,
        "Atténue le souffle et le bruit de fond constant.",
        [
            ParamDef("reduction", "Réduction", "float", 12.0, 0.1, 60, 0.5, 1, " dB"),
            _db("floor", "Niveau du bruit", -50.0, -80.0, -20.0),
            ParamDef("track", "Suivre le bruit", "bool", True),
        ],
        filters=_denoise,
    ),
    _audio(
        "audio_deesser", "De-esser", "ʃ", _VOICE,
        "Adoucit les sifflantes trop présentes (s, ch) d'une voix.",
        [_pct("intensity", "Intensité", 50.0), _pct("freq", "Fréquence", 50.0)],
        filters=_deesser,
    ),
    _audio(
        "audio_balance", "Balance", "⇆", _STEREO,
        "Déplace le son vers la gauche ou la droite (s'anime par images clés).",
        [ParamDef("balance", "Balance", "float", 0.0, -100, 100, 1, 0)], process=_balance,
    ),
    _audio(
        "audio_width", "Largeur stéréo", "↔", _STEREO,
        "Élargit ou resserre l'image stéréo.",
        [_pct("width", "Largeur", 150.0, 0, 300)], filters=_stereo_width,
    ),
    _audio(
        "audio_mono", "Mono", "●", _STEREO,
        "Mélange les deux canaux (utile si le son n'est que d'un côté).",
        [_pct("amount", "Quantité", 100.0)], process=_mono,
    ),
    _audio(
        "audio_channels", "Canaux", "⇄", _STEREO,
        "Inverse les canaux gauche et droit ou la phase d'un canal.",
        [
            ParamDef("swap", "Inverser G / D", "bool", True),
            ParamDef("invert", "Inverser la phase", "choice", "none", choices=(
                ("none", "Aucun canal"), ("left", "Gauche"), ("right", "Droite"), ("both", "Les deux"),
            )),
        ],
        process=_channels,
    ),
]


def apply_audio_effect(effect_id: str, pcm: np.ndarray, params: dict | None = None, rate: int = 44100) -> np.ndarray:
    """Applique un effet numpy à un bloc (outil de test, sans état)."""
    info = next((e for e in AUDIO_EFFECTS if e.id == effect_id), None)
    if info is None or info.audio_process is None:
        return pcm
    values = info.defaults()
    values.update(params or {})
    return info.audio_process(pcm, values, values, AudioContext(0.0, len(pcm) / rate, rate))
