"""Movimentos curtos e aproximação assistida de um bloco já alinhado."""

import time


IDADE_MAX_S = 0.45
INTERVALO_S = 0.02
ASSENTAR_TRACAO_S = 0.10
COMANDOS = {
    "w": (1, 1),
    "a": (-1, 1),
    "s": (-1, -1),
    "d": (1, -1),
}


class Bloqueado(RuntimeError):
    pass


def verificar(leitura, lado, folga, agora, *, exigir_distancia=False):
    if leitura is None or agora - leitura.instante > IDADE_MAX_S:
        raise Bloqueado(f"{lado}: sem leitura recente.")
    if leitura.estado == "fora de alcance" and not exigir_distancia:
        return
    if leitura.estado != "ok":
        raise Bloqueado(f"{lado}: {leitura.estado}.")
    if leitura.cm < folga:
        raise Bloqueado(f"{lado}: {leitura.cm:.1f} cm, abaixo da folga de {folga:g} cm.")


class Controle:
    def __init__(self, ponte, garra, ultrassons, cfg, interrompido=None):
        self.ponte, self.garra, self.ultrassons = ponte, garra, ultrassons
        self.mov, self.coleta = cfg["movimento"], cfg["coleta"]
        self.interrompido = interrompido

    def conferir_parada(self):
        if self.interrompido is not None and self.interrompido():
            raise Bloqueado("Parada solicitada.")

    def manual(self, comando, *, transporte=False, protegido=True):
        if transporte and self.garra.posicao != "fechada":
            raise Bloqueado("Feche a garra antes de usar o comando de transporte.")
        duracao = self.mov["passo_s"]
        potencia = self.mov["potencia"]
        if transporte or comando == "s":
            duracao = min(duracao, 0.20)
        esq, dir_ = COMANDOS[comando]
        if not protegido:
            self._passo_livre(esq * potencia, dir_ * potencia, duracao)
            return
        limites = self._limites_laterais()
        if not transporte and comando != "s":
            limites["frente"] = self.mov["folga_frente_cm"]
        self._passo(esq * potencia, dir_ * potencia, duracao, limites)

    def dirigir_livre(self, comando):
        potencia = self.mov["potencia"]
        esq, dir_ = COMANDOS[comando]
        self.ponte.dirigir(esq * potencia, dir_ * potencia)

    def dirigir_potencias(self, esquerda, direita):
        self.ponte.dirigir(esquerda, direita)

    def passo_navegacao(self, comando, duracao, transportando, supervisionar):
        esq, direita = COMANDOS[comando]
        limites = {}
        if comando == "w" and not transportando:
            limites["frente"] = self.mov["folga_frente_cm"]
        potencia = self.coleta["potencia"]
        self._passo(esq * potencia, direita * potencia, duracao, limites, supervisionar=supervisionar)

    def pegar(self, *, supervisionar=None, confirmar_encaixe=None):
        cfg = self.coleta
        minimo, maximo = cfg["encaixe_min_cm"], cfg["encaixe_max_cm"]
        if minimo is None or maximo is None:
            raise Bloqueado("Preencha coleta.encaixe_min_cm e coleta.encaixe_max_cm.")
        if self.garra.cfg["aberta_us"] is None or self.garra.cfg["fechada_us"] is None:
            raise Bloqueado("Calibre a abertura e o fechamento da garra.")
        if self.garra.posicao == "fechada":
            raise Bloqueado("Abra a garra antes de iniciar outra coleta.")
        self.ponte.parar()
        self.garra.posicionar("aberta")
        limite = time.monotonic() + cfg["limite_s"]
        parada = time.monotonic()
        confirmacoes = 0
        limites = self._limites_laterais()
        limites["frente"] = minimo

        while time.monotonic() < limite:
            if supervisionar is not None:
                supervisionar()
            frente = self._frente_nova(parada, limite)
            verificar(frente, "frente", minimo, time.monotonic(), exigir_distancia=True)
            if frente.cm > cfg["inicio_max_cm"]:
                raise Bloqueado("Bloco fora da distância inicial de coleta.")
            if frente.cm <= maximo:
                confirmacoes += 1
                if confirmacoes == 3:
                    self.conferir_parada()
                    if confirmar_encaixe is not None:
                        confirmar_encaixe()
                    self.garra.posicionar("fechada")
                    return frente.cm
                parada = frente.instante
                continue
            confirmacoes = 0
            duracao = min(cfg["passo_s"], limite - time.monotonic())
            if duracao < INTERVALO_S:
                break
            self._passo(cfg["potencia"], cfg["potencia"], duracao, limites, chegar_cm=maximo,
                        supervisionar=supervisionar)
            parada = time.monotonic() + ASSENTAR_TRACAO_S

        raise Bloqueado("Tempo de coleta esgotado.")

    def _limites_laterais(self):
        folga = self.mov["folga_lateral_cm"]
        return {"esquerda": folga, "direita": folga}

    def _frente_nova(self, depois, limite):
        prazo = min(limite, time.monotonic() + IDADE_MAX_S)
        while time.monotonic() < prazo:
            self.conferir_parada()
            frente = self.ultrassons.atual().get("frente")
            if frente is not None and frente.instante > depois:
                return frente
            time.sleep(INTERVALO_S)
        raise Bloqueado("Frente: o ultrassom não entregou uma nova leitura a tempo.")

    def _liberado(self, limites, chegar_cm):
        self.conferir_parada()
        leituras = self.ultrassons.atual()
        agora = time.monotonic()
        for lado, folga in limites.items():
            verificar(
                leituras.get(lado), lado, folga, agora,
                exigir_distancia=chegar_cm is not None and lado == "frente",
            )
        return chegar_cm is None or leituras["frente"].cm > chegar_cm

    def _passo(self, esq, dir_, duracao, limites, *, chegar_cm=None, supervisionar=None):
        if supervisionar is not None and supervisionar() is False:
            return
        if not self._liberado(limites, chegar_cm):
            return
        try:
            fim = time.monotonic() + duracao
            self.ponte.pulso(esq, dir_, duracao)
            while (restante := fim - time.monotonic()) > 0:
                if supervisionar is not None and supervisionar() is False:
                    break
                if not self._liberado(limites, chegar_cm):
                    break
                time.sleep(min(INTERVALO_S, restante))
        finally:
            self.ponte.parar()

    def _passo_livre(self, esq, dir_, duracao):
        try:
            self.ponte.pulso(esq, dir_, duracao)
            time.sleep(duracao)
        finally:
            self.ponte.parar()
