from vosk import Model, SetLogLevel

from . import shrink, teach, voice


def run():
    SetLogLevel(-1)
    print("1 of 3: live captions", flush=True)
    Model(lang="en-us")
    print("2 of 3: wake word", flush=True)
    teach.fetch()
    print("3 of 3: speech recognition, the biggest part", flush=True)
    voice.load()
    shrink.wait()
    print("Everything is ready.", flush=True)
