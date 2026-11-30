"""API local do AgilV com hospedagem opcional do painel web."""

import argparse
import functools
import json
import sys
from contextlib import ExitStack
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .configuracao import PADRAO, RAIZ, carregar
from .estacao import Estacao


class Handler(SimpleHTTPRequestHandler):
    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def resposta(self, status, obj):
        body = json.dumps(obj, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def list_directory(self, path):
        self.send_error(404)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if self.path == "/api/saude":
            return self.resposta(200, {
                "ok": True,
                "robot": "AgilV",
                "hardware": self.server.estacao is not None,
                "version": 1,
            })
        if self.path != "/api/estado":
            return super().do_GET()
        if self.server.estacao is None:
            return self.resposta(503, {
                "error": "GPIO desabilitado. Inicie o painel com --hardware.",
            })
        try:
            self.resposta(200, self.server.estacao.estado())
        except RuntimeError as exc:
            self.resposta(503, {"error": str(exc)})

    def do_POST(self):
        rota = self.path.split("?", 1)[0]
        if self.server.estacao is None:
            return self.resposta(503, {
                "error": "GPIO desabilitado. Inicie o painel com --hardware.",
            })
        if rota == "/api/visao":
            try:
                tamanho = int(self.headers.get("Content-Length", 0))
                if not 0 < tamanho <= 16384:
                    raise ValueError("Tamanho inválido.")
                dados = json.loads(self.rfile.read(tamanho))
                if not isinstance(dados, dict):
                    raise ValueError("Dados de visão inválidos.")
                self.server.estacao.atualizar_visao(dados, self.client_address[0])
            except (ValueError, KeyError, TypeError) as exc:
                return self.resposta(400, {"error": str(exc)})
            return self.resposta(200, {"ok": True})
        if rota != "/api/comando":
            return self.resposta(404, {"error": "Rota indisponível."})
        try:
            tamanho = int(self.headers.get("Content-Length", 0))
            if not 0 < tamanho <= 128:
                raise ValueError("Tamanho inválido.")
            cmd = json.loads(self.rfile.read(tamanho))["command"]
            if not isinstance(cmd, str):
                raise ValueError("Comando inválido.")
            registrar = getattr(type(self.server.estacao), "registrar_cliente", None)
            if callable(registrar):
                self.server.estacao.registrar_cliente(self.client_address[0])
            self.server.estacao.comando(cmd)
        except (ValueError, KeyError, TypeError) as exc:
            return self.resposta(409, {"error": str(exc)})
        self.resposta(200, {"ok": True})


class HandlerApi(Handler):
    def send_head(self):
        self.send_error(404)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", action="store_true", help="Ativa o controle por GPIO.")
    cli.add_argument("--api-only", action="store_true", help="Executa apenas a API, sem arquivos do site.")
    cli.add_argument("--bind", default="127.0.0.1")
    cli.add_argument("--porta", type=int, default=8080)
    cli.add_argument("--config", default=PADRAO)
    cli.add_argument("--cm-por-pulso", type=float)
    cli.add_argument("--sinal-giro", choices=(-1, 1), type=int)
    cli.add_argument("--site", type=Path, default=RAIZ / "site" / "out")
    args = cli.parse_args(argv)
    if args.cm_por_pulso is not None and not 0 < args.cm_por_pulso < 100:
        cli.error("cm-por-pulso deve estar entre 0 e 100.")
    if args.api_only:
        handler = HandlerApi
    else:
        if not (args.site/"index.html").is_file():
            cli.error("Exporte a interface com npm run build ou use --api-only.")
        handler = functools.partial(Handler, directory=str(args.site))
    with ExitStack() as recursos:
        servidor = ThreadingHTTPServer((args.bind, args.porta), handler)
        recursos.callback(servidor.server_close)
        servidor.estacao = None
        if args.hardware:
            try:
                servidor.estacao = Estacao(recursos, carregar(args.config), args.cm_por_pulso, args.sinal_giro)
            except Exception as exc:
                print(f"GPIO indisponível: {exc}", file=sys.stderr, flush=True)
                if not args.api_only:
                    print("A interface continua disponível para simulação.", file=sys.stderr, flush=True)
        servico, rota = ("API AgilV", "/api/saude") if args.api_only else ("AgilV", "/")
        print(f"{servico} em http://{args.bind}:{servidor.server_port}{rota}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
