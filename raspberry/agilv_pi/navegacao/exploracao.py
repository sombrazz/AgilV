"""Exploração de fronteiras usando apenas ecos frontais e a pose estimada."""

import math
import time
from collections import deque

from ..controle import IDADE_MAX_S, verificar
from .missao import Navegador
from .tabuleiro import cruza_retangulo, deslocar, rumo_ate


CELULA_CM = 15
RUMOS = (0, 90, 180, 270)
LIMITE_CELULAS = 64
LIMITE_S = 180


class LimiteExploracao(Exception):
    pass


class MapaExploracao:
    def __init__(self):
        self.livres = {(0, 0)}
        self.ocupadas = set()
        self.passagens = {}

    @staticmethod
    def celula(ponto):
        return tuple(round(coord / CELULA_CM) for coord in ponto[:2])

    @staticmethod
    def centro(celula):
        return tuple(coord * CELULA_CM for coord in celula)

    def observar(self, pose, leitura):
        if leitura.estado not in ("ok", "fora de alcance", "muito perto"):
            return
        alcance = 400 if leitura.estado == "fora de alcance" else leitura.cm
        fim = self.celula(deslocar(pose[:2], pose[2], alcance))
        for distancia in range(0, int(alcance), 5):
            casa = self.celula(deslocar(pose[:2], pose[2], distancia))
            if casa != fim and casa not in self.ocupadas:
                self.livres.add(casa)
        if leitura.estado != "fora de alcance" and fim != self.celula(pose):
            self.ocupadas.add(fim)
            self.livres.discard(fim)

    def segmento(self, inicio, fim, raio):
        margem = CELULA_CM / 2 + raio
        return not any(cruza_retangulo(inicio, fim, ((x - margem, x + margem), (y - margem, y + margem)))
                       for x, y in map(self.centro, self.ocupadas))

    def proximo_passo(self, inicio, raio):
        fila = deque([(inicio, None)])
        vistos = {inicio}
        while fila:
            atual, primeiro = fila.popleft()
            if atual not in self.passagens:
                return primeiro
            for vizinho in self.passagens[atual]:
                if vizinho not in vistos and self.segmento(self.centro(atual), self.centro(vizinho), raio):
                    vistos.add(vizinho)
                    fila.append((vizinho, vizinho if primeiro is None else primeiro))
        return None


class Explorador:
    def __init__(self, controle, raio, ler_pose, marcha, publicar_mapa, escala=0):
        self.controle, self.raio = controle, raio
        self.publicar_mapa = publicar_mapa
        self.mapa = MapaExploracao()
        self.prazo = time.monotonic() + LIMITE_S

        def pose():
            if time.monotonic() >= self.prazo:
                raise LimiteExploracao
            return ler_pose()

        self.ler_pose = pose
        self.navegador = Navegador(controle, self.mapa, (raio, 0, 0), pose, marcha, escala=escala)

    def medir_frente(self):
        agora = time.monotonic()
        leitura = self.controle._frente_nova(agora, min(self.prazo, agora + IDADE_MAX_S))
        pose = self.ler_pose()
        self.mapa.observar(pose, leitura)
        self.publicar_mapa(self.mapa)
        return leitura

    def folga(self, alvo):
        return math.dist(self.ler_pose()[:2], alvo) + max(self.raio, self.controle.mov["folga_frente_cm"]) + 3

    def sondar(self, celula):
        origem = self.mapa.centro(celula)
        passagens = []
        inicial = round(self.ler_pose()[2] / 90) % 4
        for rumo in RUMOS[inicial:] + RUMOS[:inicial]:
            self.navegador.girar(rumo)
            leitura = self.medir_frente()
            vizinha = self.mapa.celula(deslocar(origem, rumo, CELULA_CM))
            alvo = self.mapa.centro(vizinha)
            if leitura.estado == "fora de alcance" or (leitura.estado == "ok" and leitura.cm >= self.folga(alvo)):
                passagens.append(vizinha)
        self.mapa.passagens[celula] = passagens

    def executar(self):
        try:
            while len(self.mapa.passagens) < LIMITE_CELULAS:
                pose = self.ler_pose()
                atual = self.mapa.celula(pose)
                if atual not in self.mapa.passagens:
                    self.sondar(atual)
                proxima = self.mapa.proximo_passo(atual, self.raio + 3)
                if proxima is None:
                    return "sem_passagens"
                alvo = self.mapa.centro(proxima)
                rumo = rumo_ate(self.ler_pose()[:2], alvo)
                self.navegador.girar(rumo)
                leitura = self.medir_frente()
                verificar(leitura, "frente", self.folga(alvo), time.monotonic())
                self.navegador.andar(alvo, rumo=rumo)
            return "limite_exploracao"
        except LimiteExploracao:
            return "limite_exploracao"
