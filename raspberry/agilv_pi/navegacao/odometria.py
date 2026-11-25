import math


def erro_angular(alvo, atual):
    return (alvo - atual + 180) % 360 - 180


class Odometria:
    """Integra o giro Z e os pulsos de um encoder incremental sem direção."""

    def __init__(self, escala, sentido, bias):
        self.escala, self.sentido, self.bias = escala, sentido, bias
        self.pose = [0.0, 0.0, 0.0]
        self.instante = None
        self.ticks = None

    def referenciar(self, x, y, rumo, agora, ticks):
        self.pose[:] = (x, y, rumo)
        self.instante, self.ticks = agora, ticks

    def atualizar(self, agora, ticks, giro, marcha):
        if self.instante is not None and agora <= self.instante:
            return
        if self.instante is not None:
            x, y, rumo = self.pose
            delta = (giro - self.bias) * self.sentido * (agora - self.instante)
            meio = math.radians(rumo + delta / 2)
            avanço = (ticks - self.ticks) * (self.escala or 0) * marcha
            self.pose[:] = (x + avanço * math.cos(meio), y + avanço * math.sin(meio),
                             (rumo + delta) % 360)
        self.instante, self.ticks = agora, ticks
