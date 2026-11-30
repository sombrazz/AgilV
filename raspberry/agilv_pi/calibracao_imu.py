"""Auto-calibrador guiado do MPU-6050 e controle PD de linha reta."""

import json
import time
from pathlib import Path


KP_RETA = 0.022
KD_RETA = 0.0035
DIFF_MAX = 0.55

AMOSTRAS_REPOUSO = 40
OSCILACAO_MAX_GRAUS_S = 6.0
ANGULO_MIN_GRAUS = 55.0
REPOUSO_POS_GIRO_S = 0.65
PRAZO_ETAPA_S = 25.0


def correcao_reta(marcha, potencia, erro_graus, giro_z_graus_s):
    """Calcula potências (esquerda, direita) para manter o rumo em linha reta."""
    base = round(marcha * potencia, 3)
    if abs(erro_graus) < 0.5 and abs(giro_z_graus_s) < 1.5:
        return base, base

    meio = DIFF_MAX / 2.0
    u = max(-meio, min(meio, KP_RETA * erro_graus - KD_RETA * giro_z_graus_s)) * potencia
    esq = marcha * potencia - u
    dir_ = marcha * potencia + u

    maior = max(esq, dir_)
    if maior > 1.0:
        excesso = maior - 1.0
        esq -= excesso
        dir_ -= excesso

    menor = min(esq, dir_)
    if menor < -1.0:
        falta = -1.0 - menor
        esq += falta
        dir_ += falta

    esq = round(max(-1.0, min(1.0, esq)), 3)
    dir_ = round(max(-1.0, min(1.0, dir_)), 3)
    return esq, dir_


def salvar_calibracao_imu(
    caminho,
    *,
    eixo_giro=None,
    bias_giro=None,
    bias_acel=None,
    sinal_giro=None,
    estabilizar_reto=None,
):
    """Persiste a calibração do MPU-6050 no arquivo de configuração JSON."""
    arq = Path(caminho)
    dados = json.loads(arq.read_text(encoding="utf-8-sig"))
    imu = dados.setdefault("imu", {})
    tab = dados.setdefault("tabuleiro", {})
    if eixo_giro is not None:
        imu["eixo_giro"] = int(eixo_giro)
    if bias_giro is not None:
        imu["bias_giro"] = [round(float(v), 5) for v in bias_giro]
    if bias_acel is not None:
        imu["bias_acel"] = [round(float(v), 5) for v in bias_acel]
    if estabilizar_reto is not None:
        imu["estabilizar_reto"] = bool(estabilizar_reto)
    if sinal_giro is not None:
        tab["sinal_giro"] = int(sinal_giro)
    arq.write_text(json.dumps(dados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dados


class CalibradorImu:
    """Máquina de estados para auto-calibração guiada (estilo drone) do MPU-6050."""

    def __init__(self):
        self.ativa = False
        self.modo = "completo"
        self.etapa = "inativa"
        self.progresso = 0
        self.instrucao = ""
        self.angulo_detectado = 0.0
        self.resultado = None
        self._prazo = 0.0
        self._giros = []
        self._acels = []
        self._bias_giro = [0.0, 0.0, 0.0]
        self._bias_acel = [0.0, 0.0, 0.0]
        self._angulos = [0.0, 0.0, 0.0]
        self._ultimo_t = 0.0
        self._parado_desde = None

    def iniciar(self, agora, modo="completo"):
        self.ativa = True
        self.modo = modo
        self.etapa = "repouso"
        self.progresso = 0
        self.angulo_detectado = 0.0
        self.resultado = None
        self._prazo = agora + PRAZO_ETAPA_S
        self._giros = []
        self._acels = []
        self._angulos = [0.0, 0.0, 0.0]
        self._ultimo_t = agora
        self._parado_desde = None
        if modo == "rapido":
            self.instrucao = "Mantenha o AGV imóvel em superfície plana por 2 segundos..."
        else:
            self.instrucao = "Passo 1/2: Deixe o AGV imóvel em superfície plana e não toque nele."

    def cancelar(self):
        self.ativa = False
        self.etapa = "inativa"
        self.progresso = 0
        self.instrucao = ""

    def amostra(self, agora, leitura_bruta, eixo_atual=2, sinal_atual=1):
        if not self.ativa:
            return None
        if agora > self._prazo:
            self.ativa = False
            self.etapa = "erro"
            self.instrucao = "Tempo esgotado na calibração. Tente novamente."
            return None

        if self.etapa == "repouso":
            self._giros.append(list(leitura_bruta["giro_graus_s"]))
            self._acels.append(list(leitura_bruta["acel_g"]))
            if len(self._giros) > AMOSTRAS_REPOUSO:
                self._giros = self._giros[-AMOSTRAS_REPOUSO:]
                self._acels = self._acels[-AMOSTRAS_REPOUSO:]

            if len(self._giros) >= 8:
                for i in range(3):
                    vals = [g[i] for g in self._giros]
                    if max(vals) - min(vals) > OSCILACAO_MAX_GRAUS_S:
                        self._giros.clear()
                        self._acels.clear()
                        self.progresso = 0
                        self.instrucao = "Movimento detectado! Deixe o AGV totalmente parado..."
                        return None

            self.progresso = min(99, round(len(self._giros) / AMOSTRAS_REPOUSO * 100))
            if len(self._giros) < AMOSTRAS_REPOUSO:
                return None

            n = len(self._giros)
            self._bias_giro = [sum(g[i] for g in self._giros) / n for i in range(3)]
            media_acel = [sum(a[i] for a in self._acels) / n for i in range(3)]
            eixo_grav = max((0, 1, 2), key=lambda i: abs(media_acel[i]))
            grav = 1.0 if media_acel[eixo_grav] >= 0 else -1.0
            self._bias_acel = [
                media_acel[i] - (grav if i == eixo_grav else 0.0) for i in range(3)
            ]

            if self.modo == "rapido":
                self.ativa = False
                self.etapa = "concluida"
                self.progresso = 100
                self.resultado = {
                    "eixo_giro": eixo_atual,
                    "sinal_giro": sinal_atual,
                    "bias_giro": list(self._bias_giro),
                    "bias_acel": list(self._bias_acel),
                }
                self.instrucao = "Zero do sensor calibrado e salvo com sucesso!"
                return self.resultado

            self.etapa = "girar_esquerda"
            self._prazo = agora + PRAZO_ETAPA_S
            self._angulos = [0.0, 0.0, 0.0]
            self._ultimo_t = agora
            self._parado_desde = None
            self.progresso = 0
            self.instrucao = (
                "Passo 2/2: Gire o AGV ~90° para a ESQUERDA (anti-horário visto de cima) e pare."
            )
            return None

        if self.etapa == "girar_esquerda":
            dt = max(0.0, min(0.25, agora - self._ultimo_t))
            self._ultimo_t = agora
            taxas = [leitura_bruta["giro_graus_s"][i] - self._bias_giro[i] for i in range(3)]
            for i in range(3):
                self._angulos[i] += taxas[i] * dt
            eixo_dom = max((0, 1, 2), key=lambda i: abs(self._angulos[i]))
            ang_dom = self._angulos[eixo_dom]
            self.angulo_detectado = round(abs(ang_dom), 1)
            self.progresso = min(99, round(min(1.0, abs(ang_dom) / 80.0) * 100))

            if abs(ang_dom) >= ANGULO_MIN_GRAUS:
                if max(abs(v) for v in taxas) < 4.0:
                    if self._parado_desde is None:
                        self._parado_desde = agora
                    elif agora - self._parado_desde >= REPOUSO_POS_GIRO_S:
                        sinal = 1 if ang_dom > 0 else -1
                        self.ativa = False
                        self.etapa = "concluida"
                        self.progresso = 100
                        nome_eixo = "XYZ"[eixo_dom]
                        self.instrucao = (
                            f"Calibração concluída! Eixo {nome_eixo} "
                            f"(sinal {sinal:+d}, {abs(ang_dom):.0f}° lidos) salvo."
                        )
                        self.resultado = {
                            "eixo_giro": eixo_dom,
                            "sinal_giro": sinal,
                            "bias_giro": list(self._bias_giro),
                            "bias_acel": list(self._bias_acel),
                        }
                        return self.resultado
                else:
                    self._parado_desde = None
                    self.instrucao = (
                        f"Giro detectado ({abs(ang_dom):.0f}°). "
                        "Pare o AGV na nova posição para finalizar..."
                    )
        return None


def executar_cli_calibracao(imu, caminho_config, rapido=False):
    """Executa o assistente interativo de calibração do MPU-6050 via terminal."""
    cal = CalibradorImu()
    modo = "rapido" if rapido else "completo"
    cal.iniciar(time.monotonic(), modo)
    ultima_msg = ""
    while cal.ativa:
        agora = time.monotonic()
        bruto = imu.ler()
        res = cal.amostra(agora, bruto)
        if cal.instrucao != ultima_msg:
            print(f"\n{cal.instrucao}", flush=True)
            ultima_msg = cal.instrucao
        print(
            f"\r[{cal.etapa}] {cal.progresso:3d}%  ângulo={cal.angulo_detectado:5.1f}°",
            end="",
            flush=True,
        )
        if res is not None:
            salvar_calibracao_imu(
                caminho_config,
                eixo_giro=res["eixo_giro"],
                bias_giro=res["bias_giro"],
                bias_acel=res["bias_acel"],
                sinal_giro=res["sinal_giro"] if not rapido else None,
            )
            print(f"\n{cal.instrucao}", flush=True)
            return 0
        time.sleep(0.05)
    print(f"\n{cal.instrucao}", flush=True)
    return 1
