import signal

from agilv_pi.painel import main


def interromper(_sinal, _pilha):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interromper)
    try:
        main()
    except KeyboardInterrupt:
        pass
