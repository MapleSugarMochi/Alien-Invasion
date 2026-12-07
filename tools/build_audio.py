"""Reproducible synthesis of the original sound effects; the game does not need this tool to run."""
from array import array
import math
from pathlib import Path
import random
import wave

OUTPUT = Path(__file__).resolve().parents[1] / "assets/audio/sfx"
RATE = 44100
SPECS = {"bullet": (.05, 1100), "missile": (.18, 180), "explosion": (.35, 70),
         "arc": (.12, 1600), "pickup": (.15, 620), "hurt": (.15, 100),
         "lock": (.10, 900), "support": (.4, 90), "phase": (.5, 360)}


def main():
    """Synthesize every sound effect and write the WAV files into assets/audio/sfx."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(701)
    for name, (duration, frequency) in SPECS.items():
        samples = array("h")
        for index in range(round(RATE * duration)):
            t = index / RATE
            progress = t / duration
            envelope = min(1, t / .003) * (1 - progress) ** 1.7
            sweep = 1.6 * t / duration if name in ("pickup", "lock") else -.45 * t / duration
            tone = math.sin(2 * math.pi * frequency * (t + sweep * t / 2))
            noise = rng.uniform(-1, 1)
            blend = .8 if name in ("explosion", "support", "arc") else .12
            sample = .32 * envelope * ((1 - blend) * tone + blend * noise)
            samples.append(round(max(-.95, min(.95, sample)) * 32767))
        with wave.open(str(OUTPUT / f"{name}.wav"), "wb") as output:
            output.setparams((1, 2, RATE, len(samples), "NONE", "not compressed"))
            output.writeframes(samples.tobytes())
        print(f"{name}: {duration}s, 44100Hz mono PCM16")
    write(OUTPUT / "arc_loop.wav", arc_loop())
    print("arc_loop: 1.0s seamless loop, 44100Hz mono PCM16")


def arc_loop(duration=1.0, peak=.28):
    """Synthesize a seamless one-second electric hum with crackles for the arc beam.

    Every tone is a whole number of hertz and every random part wraps around
    the loop length, so the end joins the start without a click.
    """
    rng = random.Random(907)
    count = round(RATE * duration)
    noise = [rng.uniform(-1, 1) for _ in range(count)]
    # Circular high-pass filter: run twice so the start matches the wrapped end.
    hiss, previous, last = [0.0] * count, 0.0, 0.0
    for _ in range(2):
        for index in range(count):
            value = noise[index]
            last = .82 * (last + value - previous)
            previous = value
            hiss[index] = last
    pops = [(rng.uniform(0, duration), rng.uniform(.4, 1.0), rng.uniform(.002, .007)) for _ in range(26)]
    raw = []
    for index in range(count):
        t = index / RATE
        hum = (.45 * math.sin(2 * math.pi * 100 * t) + .25 * math.sin(2 * math.pi * 200 * t + .6)
               + .12 * math.sin(2 * math.pi * 300 * t + 1.1) + .15 * math.tanh(3 * math.sin(2 * math.pi * 50 * t)))
        wobble = .8 + .2 * math.sin(2 * math.pi * 7 * t)
        crackle = 0.0
        for at, strength, decay in pops:
            age = (t - at) % duration
            if age < decay * 6:
                crackle += strength * math.exp(-age / decay)
        raw.append(.55 * hum * wobble + hiss[index] * (.18 + .55 * min(1.0, crackle)))
    scale_to = peak / max(abs(value) for value in raw)
    return array("h", (round(value * scale_to * 32767) for value in raw))


def write(path, samples):
    """Write mono 16-bit PCM samples at RATE to a WAV file."""
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, RATE, len(samples), "NONE", "not compressed"))
        output.writeframes(samples.tobytes())


if __name__ == "__main__":
    main()
