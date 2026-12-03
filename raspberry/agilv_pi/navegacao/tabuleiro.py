"""Mapa métrico de uma arena quadrada e planejamento da coleta à entrega."""

import heapq
import math
from dataclasses import dataclass


TAMANHO_CM = 150.0
MARGEM_CM = 4.0
APROXIMACAO_CM = 8.0
RUMOS = {"E": 0, "N": 90, "O": 180, "S": 270}


def vetor(rumo):
    rad = math.radians(rumo)
    return math.cos(rad), math.sin(rad)


def rumo_ate(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def rumo_cardinal(rumo):
    return (round(rumo / 90) * 90) % 360


def deslocar(ponto, rumo, distancia):
    x, y = vetor(rumo)
    return ponto[0] + x * distancia, ponto[1] + y * distancia


def distancia_ao_segmento(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    tamanho2 = dx * dx + dy * dy
    if not tamanho2:
        return math.dist(p, a)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / tamanho2
    t = max(0, min(1, t))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def cruza_retangulo(a, b, limites):
    entrada, saida = 0.0, 1.0
    for inicio, fim, (minimo, maximo) in zip(a, b, limites):
        delta = fim - inicio
        if not delta:
            if not minimo <= inicio <= maximo:
                return False
            continue
        t1, t2 = sorted(((minimo - inicio) / delta, (maximo - inicio) / delta))
        entrada, saida = max(entrada, t1), min(saida, t2)
        if entrada > saida:
            return False
    return True


@dataclass(frozen=True)
class Plano:
    ate_coleta: list
    rumo_coleta: float
    ponto_coleta: tuple
    ate_entrega: list
    rumo_entrega: float
    ponto_entrega: tuple


class Tabuleiro:
    def __init__(self, divisoes=8, bloqueadas=(), *, rotas_cardinais=False):
        self.divisoes = divisoes
        self.lado = TAMANHO_CM / divisoes
        self.rotas_cardinais = rotas_cardinais
        self.bloqueadas = frozenset(self.endereco(casa) for casa in bloqueadas)
        self.centros = [self.centro(casa) for casa in self.casas() if casa not in self.bloqueadas]
        self.obstaculos = tuple(self.centro(casa) for casa in sorted(self.bloqueadas))

    def casas(self):
        for linha in range(self.divisoes):
            for coluna in range(self.divisoes):
                yield f"{chr(65 + coluna)}{linha + 1}"

    def endereco(self, valor):
        casa = valor.strip().upper() if isinstance(valor, str) else ""
        if (len(casa) != 2 or casa[0] not in "ABCDEFGH"[:self.divisoes]
                or casa[1] not in "12345678"[:self.divisoes]):
            raise ValueError(f"Casa inválida: use A1 até {chr(64 + self.divisoes)}{self.divisoes}.")
        return casa

    def centro(self, casa):
        letra, numero = self.endereco(casa)
        return (ord(letra) - 65 + 0.5) * self.lado, (int(numero) - 0.5) * self.lado

    def casa(self, ponto):
        x, y = ponto
        if 0 <= x < TAMANHO_CM and 0 <= y < TAMANHO_CM:
            return f"{chr(65 + int(x // self.lado))}{int(y // self.lado) + 1}"
        return None

    def segmento(self, a, b, raio, alvo=None, raio_alvo=0):
        if any(not raio <= valor <= TAMANHO_CM - raio for p in (a, b) for valor in p):
            return False
        if alvo is not None and distancia_ao_segmento(alvo, a, b) < raio + raio_alvo:
            return False
        meia = self.lado / 2 + raio
        return not any(cruza_retangulo(a, b, ((x - meia, x + meia), (y - meia, y + meia)))
                       for x, y in self.obstaculos)

    def rota(self, inicio, fim, raio, alvo=None, raio_alvo=0):
        def livre(a, b):
            if self.rotas_cardinais and not any(abs(x - y) < 1e-6 for x, y in zip(a, b)):
                return False
            return self.segmento(a, b, raio, alvo, raio_alvo)

        if livre(inicio, fim):
            return [fim]
        if not livre(inicio, inicio) or not livre(fim, fim):
            return None
        candidatos = self.centros
        if self.rotas_cardinais:
            eixos = [sorted({inicio[i], fim[i], *(p[i] for p in self.centros)}) for i in range(2)]
            candidatos = [(x, y) for x in eixos[0] for y in eixos[1]]
        nos = tuple(p for p in dict.fromkeys((fim, *candidatos)) if p != inicio and livre(p, p))
        fila, custos, pais = [(0.0, inicio)], {inicio: 0.0}, {}
        while fila:
            custo, ponto = heapq.heappop(fila)
            if ponto == fim:
                caminho = []
                while ponto != inicio:
                    caminho.append(ponto)
                    ponto = pais[ponto]
                return caminho[::-1]
            if custo != custos[ponto]:
                continue
            for prox in nos:
                novo = custo + math.dist(ponto, prox)
                if novo < custos.get(prox, math.inf) and livre(ponto, prox):
                    custos[prox], pais[prox] = novo, ponto
                    heapq.heappush(fila, (novo, prox))
        return None

    def encaixes(self, casa, alcance, aproximacao=APROXIMACAO_CM):
        centro = self.centro(casa)
        for rumo in range(0, 360, 90 if self.rotas_cardinais else 45):
            final = deslocar(centro, rumo, -alcance)
            apoio = deslocar(final, rumo, -aproximacao)
            yield rumo, apoio, final

    def planejar(self, inicio, origem, destino, chassi, alcance, bloco, aproximacao=APROXIMACAO_CM):
        if origem == destino or origem in self.bloqueadas or destino in self.bloqueadas:
            raise ValueError("Escolha casas livres e diferentes para o bloco e o destino.")
        alvo, entrega = self.centro(origem), self.centro(destino)
        raio = chassi + MARGEM_CM
        carga = max(chassi, alcance + bloco) + MARGEM_CM
        if not self.segmento(alvo, alvo, bloco) or not self.segmento(entrega, entrega, bloco + MARGEM_CM):
            raise ValueError("O bloco precisa caber nas casas indicadas com a folga de entrega.")
        coletas = sorted(self.encaixes(origem, alcance, aproximacao), key=lambda p: math.dist(inicio, p[1]))
        apoios_entrega = (p for distancia in (8, 16, 24, 32)
                          for p in self.encaixes(destino, alcance, distancia))
        entregas_viaveis = []
        for rumo_final, apoio_final, final in apoios_entrega:
            bloco_antes = deslocar(apoio_final, rumo_final, alcance)
            if (self.segmento(apoio_final, apoio_final, carga)
                    and self.segmento(apoio_final, final, raio)
                    and self.segmento(bloco_antes, entrega, bloco + MARGEM_CM)):
                entregas_viaveis.append((rumo_final, apoio_final, final))
        for rumo, apoio, coleta in coletas:
            if not self.segmento(apoio, coleta, raio) or not self.segmento(coleta, coleta, carga):
                continue
            ate_coleta = self.rota(inicio, apoio, raio, alvo, bloco)
            if ate_coleta is None:
                continue
            entregas = sorted(entregas_viaveis, key=lambda p: math.dist(coleta, p[1]))
            for rumo_final, apoio_final, final in entregas:
                ate_entrega = self.rota(coleta, apoio_final, carga)
                if ate_entrega is not None:
                    return Plano(ate_coleta, rumo, coleta, ate_entrega, rumo_final, final)
        raise ValueError("Nenhuma rota cabe no perímetro e nas folgas configuradas.")
