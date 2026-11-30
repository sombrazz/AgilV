"""Auto-calibração de cm_por_pulso usando o ultrassom frontal e o giroscópio."""

import json
import math
import time
from pathlib import Path

from .controle import Bloqueado
from .navegacao.odometria import erro_angular


AMOSTRAS_US = 9
DIST_MIN_INICIO_CM = 55.0
DIST_MAX_INICIO_CM = 220.0
PARADA_ALVO_MIN_CM = 24.0
PARADA_SEGURANCA_CM = 21.0
CURSO_ALVO_MAX_CM = 75.0
CURSO_MIN_VALIDO_CM = 20.0
PULSOS_MIN_VALIDOS = 3
ESCALA_MIN_CM = 0.05
ESCALA_MAX_CM = 25.0
PRAZO_LEITURA_S = 3.2
PRAZO_MOVIMENTO_S = 14.0
ASSENTAR_S = 0.45


def salvar_calibracao_encoder(caminho, *, cm_por_pulso):
    """Persiste tabuleiro.cm_por_pulso no arquivo JSON de configuração."""
    escala = round(float(cm_por_pulso), 4)
    if not (ESCALA_MIN_CM <= escala <= ESCALA_MAX_CM):
        raise ValueError(
            f"cm_por_pulso deve ficar entre {ESCALA_MIN_CM} e {ESCALA_MAX_CM} cm."
        )
    arq = Path(caminho)
    dados = json.loads(arq.read_text(encoding="utf-8-sig"))
    tab = dados.setdefault("tabuleiro", {})
    tab["cm_por_pulso"] = escala
    arq.write_text(json.dumps(dados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dados


class CalibradorEncoder:
    """Mede deslocamento real por ultrassom e calibra cm_por_pulso automaticamente."""

    def __init__(self):
        self.limpar()

    def limpar(self):
        self.ativa = False
        self.etapa = "inativa"
        self.progresso = 0
        self.instrucao = ""
        self.d0_cm = None
        self.d_atual_cm = None
        self.d1_cm = None
        self.variacao_cm = None
        self.pulsos = 0
        self.resultado_escala = None

    def estado(self, escala_atual=None):
        return {
            "ativa": self.ativa,
            "etapa": self.etapa,
            "progresso": self.progresso,
            "instrucao": self.instrucao,
            "d0_cm": self.d0_cm,
            "d_atual_cm": self.d_atual_cm,
            "d1_cm": self.d1_cm,
            "variacao_cm": self.variacao_cm,
            "pulsos": self.pulsos,
            "cm_por_pulso": (
                self.resultado_escala if self.resultado_escala is not None else escala_atual
            ),
        }

    def _medir_estavel(self, ultrassons, conferir_parada, dormir, relogio):
        prazo = relogio() + PRAZO_LEITURA_S
        ultimo_instante = -1.0
        valores = []
        ultimo_estado = None

        while relogio() < prazo and len(valores) < AMOSTRAS_US:
            conferir_parada()
            frente = ultrassons.atual().get("frente")
            if frente is not None and frente.instante > ultimo_instante:
                ultimo_instante = frente.instante
                ultimo_estado = frente.estado
                if frente.estado == "ok" and frente.cm is not None:
                    valores.append(float(frente.cm))
            if len(valores) < AMOSTRAS_US:
                dormir(0.03)

        if len(valores) < AMOSTRAS_US:
            if ultimo_estado == "fora de alcance":
                raise Bloqueado(
                    "Parede fora de alcance do ultrassom frontal. "
                    "Aponte o AGV entre 60 e 180 cm de uma parede plana."
                )
            if ultimo_estado == "muito perto":
                raise Bloqueado(
                    "Obstáculo muito perto da garra (< 2 cm). Afaste o AGV da parede."
                )
            raise Bloqueado(
                "Ultrassom frontal não entregou leituras estáveis suficientes."
            )

        vals = sorted(valores)
        dispersao = vals[-2] - vals[1]
        if dispersao > 2.5:
            raise Bloqueado(
                f"Eco frontal instável (variação de {dispersao:.1f} cm). "
                "Aponte o AGV perpendicularmente para uma parede plana."
            )
        return vals[len(vals) // 2]

    def executar(
        self,
        controle,
        encoder,
        marcha_ctx,
        ler_rumo,
        ler_gyro,
        corrigir_reta,
        *,
        dormir=time.sleep,
        relogio=time.monotonic,
    ):
        self.ativa = True
        self.etapa = "preparando"
        self.progresso = 5
        self.instrucao = "Abrindo a garra e estabilizando o chassi..."
        self.d0_cm = None
        self.d_atual_cm = None
        self.d1_cm = None
        self.variacao_cm = 0.0
        self.pulsos = 0
        self.resultado_escala = None

        try:
            controle.ponte.parar()
            if (
                controle.garra.posicao != "aberta"
                and controle.garra.cfg.get("aberta_us") is not None
            ):
                controle.garra.posicionar("aberta")
                dormir(0.25)

            controle.conferir_parada()
            self.etapa = "medindo_inicio"
            self.progresso = 12
            self.instrucao = "Medindo distância inicial (d₀) pelo ultrassom frontal..."
            d0 = self._medir_estavel(
                controle.ultrassons, controle.conferir_parada, dormir, relogio
            )
            if d0 < DIST_MIN_INICIO_CM:
                raise Bloqueado(
                    f"Parede muito próxima ({d0:.1f} cm). "
                    "Posicione o AGV entre 60 e 180 cm da parede."
                )
            if d0 > DIST_MAX_INICIO_CM:
                raise Bloqueado(
                    f"Parede muito distante ({d0:.1f} cm). "
                    "Posicione o AGV entre 60 e 180 cm de uma parede plana."
                )

            self.d0_cm = round(d0, 1)
            self.d_atual_cm = round(d0, 1)
            alvo_cm = max(PARADA_ALVO_MIN_CM, d0 - CURSO_ALVO_MAX_CM)

            ticks0 = int(encoder.contar())
            rumo0 = float(ler_rumo())

            self.etapa = "movendo"
            self.progresso = 20
            potencia = float(controle.coleta.get("potencia") or controle.mov["potencia"])

            with marcha_ctx(1):
                inicio_mov = relogio()
                prazo_mov = inicio_mov + PRAZO_MOVIMENTO_S
                ultimo_cm = d0
                try:
                    while relogio() < prazo_mov:
                        controle.conferir_parada()
                        frente = controle.ultrassons.atual().get("frente")
                        agora = relogio()
                        if frente is None or (agora - frente.instante) > 0.60:
                            raise Bloqueado(
                                "Ultrassom frontal sem leitura recente durante a calibração."
                            )
                        if frente.estado == "muito perto":
                            break
                        if frente.estado == "ok" and frente.cm is not None:
                            ultimo_cm = float(frente.cm)
                            self.d_atual_cm = round(ultimo_cm, 1)
                            self.variacao_cm = round(max(0.0, d0 - ultimo_cm), 1)
                            self.pulsos = max(0, int(encoder.contar()) - ticks0)
                            frac = min(
                                1.0,
                                max(0.0, (d0 - ultimo_cm) / max(1.0, d0 - alvo_cm)),
                            )
                            self.progresso = 20 + round(frac * 62)
                            self.instrucao = (
                                f"Avançando reto: {self.variacao_cm:.1f} cm percorridos"
                                f" · {self.pulsos} pulsos..."
                            )
                            if ultimo_cm <= alvo_cm or ultimo_cm <= PARADA_SEGURANCA_CM:
                                break

                        erro_rumo = erro_angular(rumo0, float(ler_rumo()))
                        if abs(erro_rumo) > 18.0:
                            raise Bloqueado(
                                f"Desvio angular excessivo ({abs(erro_rumo):.0f}°). "
                                "Verifique se há obstáculos ou cabo prendendo."
                            )
                        if (agora - inicio_mov) >= 2.6 and (d0 - ultimo_cm) < 3.5:
                            pulsos_lidos = max(0, int(encoder.contar()) - ticks0)
                            raise Bloqueado(
                                f"Sem avanço real pelo ultrassom (Δd < 3,5 cm; "
                                f"{pulsos_lidos} pulsos). Apoie o AGV no chão destravado."
                            )

                        esq, dir_ = corrigir_reta(1, potencia, erro_rumo, float(ler_gyro()))
                        controle.dirigir_potencias(esq, dir_)
                        dormir(0.03)
                finally:
                    controle.ponte.parar()

            self.etapa = "medindo_fim"
            self.progresso = 86
            self.instrucao = "Parando e medindo distância final (d₁)..."
            fim_assentar = relogio() + ASSENTAR_S
            while relogio() < fim_assentar:
                controle.conferir_parada()
                dormir(min(0.05, max(0.005, fim_assentar - relogio())))

            d1 = self._medir_estavel(
                controle.ultrassons, controle.conferir_parada, dormir, relogio
            )
            ticks1 = int(encoder.contar())
            rumo1 = float(ler_rumo())

            delta_theta = abs(erro_angular(rumo0, rumo1))
            delta_perp = d0 - d1
            dist_real = delta_perp / max(0.95, math.cos(math.radians(delta_theta)))
            delta_ticks = ticks1 - ticks0

            self.d1_cm = round(d1, 1)
            self.d_atual_cm = round(d1, 1)
            self.variacao_cm = round(max(0.0, dist_real), 1)
            self.pulsos = max(0, delta_ticks)

            if dist_real < CURSO_MIN_VALIDO_CM:
                raise Bloqueado(
                    f"Deslocamento curto ({dist_real:.1f} cm). "
                    "Inicie mais longe da parede (≥ 70 cm)."
                )
            if delta_ticks <= 0:
                raise Bloqueado(
                    f"O AGV avançou {dist_real:.1f} cm pelo ultrassom, "
                    "mas o encoder contou 0 pulsos! Verifique o sensor no GPIO 13."
                )
            if delta_ticks < PULSOS_MIN_VALIDOS:
                raise Bloqueado(
                    f"Apenas {delta_ticks} pulso(s) em {dist_real:.1f} cm. "
                    "Afaste mais o AGV ou verifique o disco do encoder."
                )

            escala = round(dist_real / delta_ticks, 4)
            if not (ESCALA_MIN_CM <= escala <= ESCALA_MAX_CM):
                raise Bloqueado(
                    f"Escala fora da faixa válida ({escala:.2f} cm/pulso em "
                    f"{dist_real:.1f} cm / {delta_ticks} pulsos). "
                    "Verifique se o encoder perdeu pulsos."
                )

            self.resultado_escala = escala
            self.etapa = "concluida"
            self.progresso = 100
            self.instrucao = (
                f"Calibração salva! {dist_real:.1f} cm ÷ {delta_ticks} pulsos"
                f" = {escala:.3f} cm/pulso."
            )
            return {
                "cm_por_pulso": escala,
                "distancia_cm": round(dist_real, 1),
                "pulsos": delta_ticks,
                "d0_cm": round(d0, 1),
                "d1_cm": round(d1, 1),
            }
        except Exception as exc:
            if "Parada solicitada" in str(exc):
                self.etapa = "inativa"
                self.progresso = 0
                self.instrucao = "Calibração do encoder cancelada."
            else:
                self.etapa = "erro"
                self.instrucao = str(exc)
            raise
        finally:
            controle.ponte.parar()
            self.ativa = False
