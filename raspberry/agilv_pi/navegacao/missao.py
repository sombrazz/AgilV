"""Executa a coleta e a entrega com posição medida no tabuleiro."""

import math
import time

from ..controle import ASSENTAR_TRACAO_S, Bloqueado, verificar
from .localizacao_paredes import TOLERANCIA_PAREDES_CM
from .odometria import erro_angular
from .tabuleiro import deslocar, rumo_ate, rumo_cardinal, vetor


TOLERANCIA_CM = 2.5
TOLERANCIA_GRAUS = 4.0
ERRO_ENCAIXE_CM = 5.0
TOLERANCIA_AVANCO_PAREDES_CM = 1.0


class Navegador:
    def __init__(self, controle, tabuleiro, dimensoes, ler_pose, marcha, escala=0, *, localizar=None):
        self.controle, self.tabuleiro = controle, tabuleiro
        self.chassi, self.alcance, self.bloco = dimensoes
        self.raio_carga = max(self.chassi, self.alcance + self.bloco)
        self.ler_pose, self.marcha = ler_pose, marcha
        self.localizar = localizar
        self.tolerancia = (TOLERANCIA_PAREDES_CM if localizar is not None
                           else max(TOLERANCIA_CM, (escala or 0) * 0.65))

    def executar(self, plano, origem, destino, fase):
        self.controle.conferir_parada()
        if self.controle.garra.posicao != "aberta":
            self.controle.garra.posicionar("aberta")
        partida = self.ler_pose()[:2]
        for ponto in plano.ate_coleta:
            self.percorrer(ponto, partida=partida)
            partida = ponto
        self.girar(plano.rumo_coleta)
        fase("coletando")
        self.coletar(plano.ponto_coleta, plano.rumo_coleta, origem)
        fase("transportando")
        partida = plano.ponto_coleta
        for ponto in plano.ate_entrega:
            self.percorrer(ponto, transportando=True, partida=partida)
            partida = ponto
        self.girar(plano.rumo_entrega, transportando=True)
        self.andar(plano.ponto_entrega, transportando=True, rumo=plano.rumo_entrega)
        x, y, rumo = self.ler_pose()
        carga = deslocar((x, y), rumo, self.alcance)
        if self.tabuleiro.casa(carga) != destino:
            raise Bloqueado("A posição estimada do bloco ficou fora da casa de entrega.")
        fase("soltando")
        self.controle.conferir_parada()
        self.controle.garra.posicionar("aberta")
        fase("entregue")

    def percorrer(self, alvo, *, transportando=False, partida=None):
        inicio = self.ler_pose()[:2]
        if self.localizar is not None and partida is not None:
            inicio = partida
        trechos = max(1, math.ceil(math.dist(inicio, alvo) / 20))
        for i in range(1, trechos + 1):
            ponto = tuple(a + (b - a) * i / trechos for a, b in zip(inicio, alvo))
            self.andar(ponto, transportando=transportando, partida=inicio if self.localizar is not None else None)

    def girar(self, rumo, *, transportando=False):
        raio = self.raio_carga if transportando else self.chassi
        prazo = time.monotonic() + 12
        girou = False
        while time.monotonic() < prazo:
            x, y, atual = self.ler_pose()
            erro = erro_angular(rumo, atual)
            if abs(erro) <= TOLERANCIA_GRAUS:
                if self.localizar is not None:
                    self.localizar(rumo, depois=time.monotonic() if girou else None)
                return
            sinal = 1 if erro > 0 else -1

            def supervisionar():
                px, py, angulo = self.ler_pose()
                if not self.tabuleiro.segmento((px, py), (px, py), raio + 1):
                    raise Bloqueado("Sem folga para girar na posição estimada.")
                return sinal * erro_angular(rumo, angulo) > TOLERANCIA_GRAUS

            self.controle.passo_navegacao("a" if sinal > 0 else "d", 0.075,
                                          transportando, supervisionar)
            girou = True
            time.sleep(ASSENTAR_TRACAO_S)
        raise Bloqueado("O giroscópio não confirmou o alinhamento no prazo.")

    def andar(self, alvo, *, transportando=False, rumo=None, partida=None):
        x, y, _ = self.ler_pose()
        tolerancia_avanco = TOLERANCIA_AVANCO_PAREDES_CM if self.localizar is not None else self.tolerancia
        if math.dist((x, y), alvo) <= tolerancia_avanco:
            return
        encaixe = transportando and rumo is not None
        if rumo is None:
            rumo = rumo_ate(partida or (x, y), alvo)
            if self.localizar is not None:
                rumo = rumo_cardinal(rumo)
            self.girar(rumo, transportando=transportando)
        ux, uy = vetor(rumo)

        def supervisionar():
            px, py, angulo = (self.localizar(rumo) if self.localizar is not None
                              else self.ler_pose())
            dx, dy = alvo[0] - px, alvo[1] - py
            restante = dx * ux + dy * uy
            if abs(dx * uy - dy * ux) > self.tolerancia or abs(erro_angular(rumo, angulo)) > 7:
                raise Bloqueado("O chassi desviou do trecho planejado.")
            if restante < -tolerancia_avanco:
                raise Bloqueado("A odometria indica que o chassi passou do ponto planejado.")
            p = px, py
            raio = self.raio_carga if transportando and not encaixe else self.chassi
            if not self.tabuleiro.segmento(p, alvo, raio + 1):
                raise Bloqueado("O trecho perdeu a folga no mapa da arena.")
            if encaixe:
                carga = deslocar(p, angulo, self.alcance)
                carga_final = deslocar(alvo, rumo, self.alcance)
                if not self.tabuleiro.segmento(carga, carga_final, self.bloco + 1):
                    raise Bloqueado("O bloco perdeu a folga no mapa da arena.")
            if self.localizar is not None:
                return abs(restante) > tolerancia_avanco
            return math.dist(p, alvo) > self.tolerancia

        inicio = time.monotonic()
        prazo = inicio + 18
        prazo_progresso = inicio + 2
        referencia = x, y
        while time.monotonic() < prazo:
            if not supervisionar():
                if self.localizar is not None:
                    self.localizar(rumo, depois=time.monotonic())
                    if supervisionar():
                        continue
                return
            if self.localizar is not None:
                px, py, _ = self.ler_pose()
                agora = time.monotonic()
                if (px - referencia[0]) * ux + (py - referencia[1]) * uy >= 1.0:
                    referencia, prazo_progresso = (px, py), agora + 2
                elif agora >= prazo_progresso:
                    raise Bloqueado("Os ecos não confirmaram que o AGV avançou.")
            with self.marcha():
                self.controle.passo_navegacao("w", 0.085, transportando, supervisionar)
        sensor = "O ultrassom" if self.localizar is not None else "O encoder"
        raise Bloqueado(f"{sensor} não confirmou o deslocamento no prazo.")

    def coletar(self, alvo, rumo, origem):
        if self.localizar is not None:
            self.coletar_por_posicao(alvo, rumo, origem)
            return
        x, y, _ = self.ler_pose()
        ux, uy = vetor(rumo)
        dx, dy = alvo[0] - x, alvo[1] - y
        cfg = self.controle.coleta
        frente = self.controle.ultrassons.atual().get("frente")
        verificar(frente, "frente", cfg["encaixe_min_cm"], time.monotonic(), exigir_distancia=True)
        esperado = dx * ux + dy * uy + (cfg["encaixe_min_cm"] + cfg["encaixe_max_cm"]) / 2
        if abs(frente.cm - esperado) > ERRO_ENCAIXE_CM:
            raise Bloqueado(f"O eco frontal não corresponde à posição de coleta em {origem}.")

        def supervisionar():
            px, py, angulo = self.ler_pose()
            desloc_x, desloc_y = alvo[0] - px, alvo[1] - py
            if (abs(desloc_x * uy - desloc_y * ux) > self.tolerancia
                    or desloc_x * ux + desloc_y * uy < -ERRO_ENCAIXE_CM
                    or abs(erro_angular(rumo, angulo)) > 7
                    or not self.tabuleiro.segmento((px, py), alvo, self.chassi + 1)):
                raise Bloqueado("O chassi saiu da aproximação prevista para a coleta.")

        def confirmar_encaixe():
            supervisionar()
            px, py, angulo = self.ler_pose()
            if (math.dist((px, py), alvo) > ERRO_ENCAIXE_CM
                    or self.tabuleiro.casa(deslocar((px, py), angulo, self.alcance)) != origem
                    or not self.tabuleiro.segmento((px, py), (px, py), self.raio_carga + 1)):
                raise Bloqueado("O encaixe ficou fora da posição prevista para a coleta.")

        with self.marcha():
            self.controle.pegar(supervisionar=supervisionar, confirmar_encaixe=confirmar_encaixe)

    def coletar_por_posicao(self, alvo, rumo, origem):
        self.andar(alvo, rumo=rumo)
        x, y, angulo = self.localizar(rumo, depois=time.monotonic())
        garra = deslocar((x, y), angulo, self.alcance)
        centro_cubo = self.tabuleiro.centro(origem)
        meia_aresta = self.bloco / math.sqrt(2)
        if (math.dist(garra, centro_cubo) > meia_aresta
                or not self.tabuleiro.segmento((x, y), (x, y), self.raio_carga + 1)):
            raise Bloqueado(f"A posição da garra não confirmou o encaixe na casa {origem}.")
        self.controle.conferir_parada()
        self.controle.garra.posicionar("fechada")
        self.localizar(rumo, depois=time.monotonic())
