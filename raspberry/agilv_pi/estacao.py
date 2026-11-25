"""Coordena a aquisição de sensores e a execução exclusiva de movimentos."""

import math
import threading
import time
from collections import deque
from contextlib import contextmanager

from .configuracao import DIMENSOES_TABULEIRO, DIRECOES
from .controle import ASSENTAR_TRACAO_S, Bloqueado, Controle, COMANDOS
from .hardware import Encoder, Garra, Mpu6050, PonteH, Ultrassons, abrir_gpio, distancias
from .navegacao.exploracao import Explorador
from .navegacao.missao import Navegador, TOLERANCIA_CM
from .navegacao.odometria import Odometria
from .navegacao.tabuleiro import APROXIMACAO_CM, MARGEM_CM, RUMOS, Tabuleiro, deslocar


class Estacao:
    def __init__(self, recursos, cfg, escala, sentido):
        if cfg["ponte_h"]["habilitacao"] is None or any(
            cfg["ultrassons"][lado]["trig"] is None for lado in DIRECOES
        ):
            raise ValueError("Complete a pinagem em agv.json antes de conectar o painel.")
        gpio, chip = abrir_gpio(recursos, cfg["gpiochip"])
        ponte = PonteH(gpio, chip, cfg["ponte_h"])
        recursos.callback(ponte.parar)
        garra = Garra(gpio, chip, cfg["garra"])
        recursos.callback(garra.desligar)
        self.encoder = Encoder(gpio, chip, recursos, cfg["encoder"])
        self.us = Ultrassons(gpio, chip, recursos, cfg["ultrassons"])
        self.imu = Mpu6050(gpio, recursos, cfg["imu"])
        self.stop = threading.Event()
        self.fim = threading.Event()
        self.lock = threading.RLock()
        self.controle = Controle(ponte, garra, self.us, cfg, self.stop.is_set)
        self.modo = "manual"
        self.acao = None
        self.aviso = ""
        self.worker = None
        self.dados = None
        self.falha = None
        arena = cfg.get("tabuleiro", {})
        self.escala = escala if escala is not None else arena.get("cm_por_pulso")
        sentido = sentido if sentido is not None else arena.get("sinal_giro", 1)
        self.tabuleiro = Tabuleiro(arena.get("divisoes", 8), arena.get("bloqueadas", []))
        self.dimensoes = tuple(arena.get(nome) for nome in DIMENSOES_TABULEIRO)
        self.pronto_exploracao = (self.escala is not None and 0 < self.escala <= 5
                                 and self.dimensoes[0] is not None)
        self.pronto_tabuleiro = (self.pronto_exploracao
                                and None not in self.dimensoes
                                and cfg["garra"]["aberta_us"] is not None
                                and cfg["garra"]["fechada_us"] is not None
                                and cfg["coleta"]["encaixe_min_cm"] is not None
                                and cfg["coleta"]["encaixe_max_cm"] is not None)
        self.referenciado = False
        self.marcha_missao = 0
        self.missao = dict(fase="pronto", origem=None, destino=None)
        self.fase_exploracao = "idle"
        self.livre, self.ocupado = set(), set()
        self.trilha = deque([(0, 0)], maxlen=2000)
        # Referência de giro medida com o chassi parado no início da sessão.
        amostras = []
        for _ in range(40):
            amostras.append(self.imu.ler()["giro_graus_s"][2])
            time.sleep(.02)
        self.odom = Odometria(self.escala, sentido, sum(amostras) / len(amostras))
        self.pose = self.odom.pose
        self.leitor = threading.Thread(target=self.amostrar, daemon=True)
        self.leitor.start()
        recursos.callback(self.encerrar)

    def atualizar_trilha(self):
        celula = tuple(round(coord / 15) for coord in self.pose[:2])
        if celula != self.trilha[-1]:
            self.trilha.append(celula)
        return celula

    def atualizar_mapa(self, us):
        x, y, ang = self.pose
        celula = self.atualizar_trilha()
        for lado, deslocamento in (("frente", 0), ("esquerda", 90), ("direita", -90)):
            eco = us[lado]
            if eco["estado"] != "ok" or eco["idade_s"] > .45:
                continue
            if lado == "frente" and self.controle.garra.posicao == "fechada":
                continue
            rad = math.radians(ang + deslocamento)
            def ponto(d):
                return round((x + d*math.cos(rad))/15), round((y + d*math.sin(rad))/15)
            for d in range(0, int(eco["cm"]), 6):
                livre = ponto(d)
                if livre != celula:
                    self.livre.add(livre)
                    self.ocupado.discard(livre)
            fim = ponto(eco["cm"])
            if fim != celula:
                self.ocupado.add(fim)
                self.livre.discard(fim)

    def amostrar(self):
        try:
            while not self.fim.is_set():
                agora = time.monotonic()
                imu, us = self.imu.ler(), distancias(self.us)
                atual = self.encoder.contar()
                with self.lock:
                    sinal = {"w": 1, "s": -1, "pegar": 1, "t w": 1,
                             "entregar": self.marcha_missao, "explorar": self.marcha_missao}.get(self.acao, 0)
                    self.odom.atualizar(agora, atual, imu["giro_graus_s"][2], sinal)
                    if self.acao == "explorar":
                        self.atualizar_trilha()
                    elif self.escala and self.modo != "missao":
                        self.atualizar_mapa(us)
                    self.dados = dict(us=us, ticks=atual, gyro=imu["giro_graus_s"][2],
                                      pose=list(self.pose) if self.escala else None)
                self.fim.wait(.05)
        except Exception as exc:
            with self.lock:
                self.falha = str(exc)
                self.stop.set()

    def estado(self):
        with self.lock:
            if self.falha or self.dados is None:
                raise RuntimeError(self.falha or "Aguardando sensores.")
            potencias = getattr(self.controle.ponte, "ultimas", {})
            if not isinstance(potencias, dict):
                potencias = {}
            return dict(**self.dados, mode=self.modo, busy=self.acao is not None,
                        claw=self.controle.garra.posicao, message=self.aviso,
                        power={
                            "esquerda": round(potencias.get("esquerda", 0.0) * 100, 1),
                            "direita": round(potencias.get("direita", 0.0) * 100, 1),
                            "nominal": round(self.controle.mov["potencia"] * 100, 1),
                        },
                        free=list(self.livre), walls=list(self.ocupado),
                        path=list(self.trilha) if self.escala else [], tabuleiro=self.estado_tabuleiro(),
                        exploracao={"pronto": self.pronto_exploracao, "fase": self.fase_exploracao},
                        phase=self.fase_exploracao if self.modo == "missao" else None)

    def estado_tabuleiro(self):
        eco = self.dados["us"]["frente"]
        casa_eco = None
        if (self.referenciado and self.pronto_tabuleiro and self.controle.garra.posicao == "aberta"
                and eco["estado"] == "ok" and eco["idade_s"] <= 0.45):
            cfg = self.controle.coleta
            encaixe = (cfg["encaixe_min_cm"] + cfg["encaixe_max_cm"]) / 2
            ponto = deslocar(self.pose[:2], self.pose[2], self.dimensoes[1] + eco["cm"] - encaixe)
            casa_eco = self.tabuleiro.casa(ponto)
        return dict(self.missao, pronto=self.pronto_tabuleiro, referenciado=self.referenciado,
                    divisoes=self.tabuleiro.divisoes, bloqueadas=sorted(self.tabuleiro.bloqueadas),
                    celula=self.tabuleiro.casa(self.pose[:2]) if self.referenciado else None,
                    casa_eco_frontal=casa_eco)

    def pose_recente(self):
        self.controle.conferir_parada()
        with self.lock:
            if self.falha or self.odom.instante is None or time.monotonic() - self.odom.instante > 0.25:
                raise Bloqueado("Odometria indisponível ou desatualizada.")
            return tuple(self.pose)

    @contextmanager
    def marcha(self):
        with self.lock:
            self.marcha_missao = 1
        try:
            yield
        finally:
            self.fim.wait(ASSENTAR_TRACAO_S)
            with self.lock:
                self.marcha_missao = 0

    def referenciar(self, casa, rumo):
        if rumo not in RUMOS:
            raise ValueError("Escolha o rumo E, N, O ou S.")
        x, y = self.tabuleiro.centro(casa)
        if not self.tabuleiro.segmento((x, y), (x, y), self.dimensoes[0] + MARGEM_CM):
            raise ValueError("O centro da casa inicial não tem espaço para o chassi.")
        self.reiniciar_mapa(x, y, RUMOS[rumo])
        self.referenciado = True
        self.missao = dict(fase="pronto", origem=None, destino=None)
        self.aviso = ""

    def reiniciar_mapa(self, x, y, rumo):
        self.odom.referenciar(x, y, rumo, time.monotonic(), self.encoder.contar())
        self.dados["pose"] = list(self.pose)
        self.livre.clear()
        self.ocupado.clear()
        self.trilha.clear()
        self.trilha.append((round(x / 15), round(y / 15)))

    def fase_missao(self, fase):
        with self.lock:
            self.missao["fase"] = fase

    def entregar(self, origem, destino):
        cfg = self.controle.coleta
        eco_encaixe = (cfg["encaixe_min_cm"] + cfg["encaixe_max_cm"]) / 2
        eco_inicial = self.controle.mov["folga_frente_cm"] + TOLERANCIA_CM + 1
        aproximacao = max(APROXIMACAO_CM, eco_inicial - eco_encaixe)
        if eco_encaixe + aproximacao + TOLERANCIA_CM > cfg["inicio_max_cm"]:
            raise Bloqueado("A faixa de coleta não comporta a folga frontal de navegação.")
        plano = self.tabuleiro.planejar(self.pose_recente()[:2], origem, destino, *self.dimensoes,
                                      aproximacao=aproximacao)
        self.fase_missao("indo_ao_bloco")
        navegador = Navegador(self.controle, self.tabuleiro, self.dimensoes, self.pose_recente, self.marcha)
        navegador.executar(plano, origem, destino, self.fase_missao)

    def explorar(self):
        def publicar(mapa):
            with self.lock:
                self.livre = mapa.livres.copy()
                self.ocupado = mapa.ocupadas.copy()

        explorador = Explorador(self.controle, self.dimensoes[0], self.pose_recente, self.marcha, publicar)
        fase = explorador.executar()
        self.controle.conferir_parada()
        with self.lock:
            self.fase_exploracao = fase

    def comando(self, cmd):
        with self.lock:
            if cmd == "stop":
                self.stop.set()
                return
            if self.falha or self.fim.is_set() or self.acao:
                raise ValueError(self.falha or "Controle ocupado.")
            if cmd in ("manual", "assistido", "missao", "tabuleiro"):
                self.modo = "assistido" if cmd == "tabuleiro" else cmd
                self.aviso = ""
                return
            argumentos = ()
            if self.modo == "missao":
                if cmd != "start":
                    raise ValueError("Use Iniciar exploração ou Parar no modo Missão.")
                if not self.pronto_exploracao or self.dados is None:
                    raise ValueError("Calibre o encoder e o raio do chassi antes da exploração.")
                if self.controle.garra.posicao == "fechada":
                    raise ValueError("Deixe a garra aberta e vazia antes da exploração.")
                self.reiniciar_mapa(0, 0, 0)
                self.livre.add((0, 0))
                self.referenciado = False
                self.fase_exploracao = "explorando"
                cmd = "explorar"
            elif self.modo == "assistido":
                partes = cmd.upper().split()
                if len(partes) != 3 or partes[0] not in ("REFERENCIA", "ENTREGAR"):
                    raise ValueError("Use referência de pose ou entrega por casas no modo Assistido.")
                if not self.pronto_tabuleiro or self.dados is None:
                    raise ValueError("Calibre odometria, dimensões e garra antes de usar o tabuleiro.")
                if partes[0] == "REFERENCIA":
                    self.referenciar(partes[1], partes[2])
                    return
                if not self.referenciado or self.controle.garra.posicao == "fechada":
                    raise ValueError("Referencie a pose e confirme que a garra está vazia e aberta.")
                origem, destino = map(self.tabuleiro.endereco, partes[1:])
                if origem == destino or {origem, destino} & self.tabuleiro.bloqueadas:
                    raise ValueError("Escolha casas livres e diferentes para o bloco e o destino.")
                cmd, argumentos = "entregar", (origem, destino)
                self.missao = dict(fase="planejando", origem=origem, destino=destino)
            else:
                if cmd not in (*COMANDOS, "abrir", "fechar", "soltar"):
                    raise ValueError("Comando indisponível no Raspberry.")
                if cmd in COMANDOS:
                    self.referenciado = False
            self.stop.clear()
            self.acao, self.aviso = cmd, ""
            self.worker = threading.Thread(target=self.executar, args=(cmd, *argumentos), daemon=True)
            self.worker.start()

    def executar(self, cmd, *argumentos):
        try:
            self.controle.conferir_parada()
            if cmd == "entregar":
                self.entregar(*argumentos)
            elif cmd == "explorar":
                self.explorar()
            elif cmd in ("abrir", "fechar", "soltar"):
                self.controle.garra.posicionar("aberta" if cmd in ("abrir", "soltar") else "fechada")
            else:
                self.controle.manual(cmd, protegido=False)
        except Exception as exc:
            with self.lock:
                self.aviso = str(exc)
                if cmd == "entregar":
                    self.referenciado = False
                    self.missao["fase"] = "cancelada" if self.stop.is_set() else "bloqueada"
                elif cmd == "explorar":
                    self.fase_exploracao = "cancelada" if self.stop.is_set() and not self.falha else "bloqueada"
        finally:
            try:
                self.controle.ponte.parar()
            finally:
                with self.lock:
                    self.acao = None

    def encerrar(self):
        with self.lock:
            self.fim.set()
            self.stop.set()
            worker = self.worker
        if worker:
            worker.join()
        self.leitor.join()
