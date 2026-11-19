"""Apresentação do painel. Só lê telemetria; ações passam pelo Dashboard."""
import math
from pathlib import Path

import pygame

from visualization.renderer import ArenaRenderer
from visualization.mission_panel import MissionPanel, REASONS
from visualization.theme import THEMES


STATES = {
    "IDLE": "Aguardando início", "SCANNING": "Varrendo o ambiente",
    "MAPPING": "Atualizando o mapa", "SELECTING_FRONTIER": "Selecionando fronteira",
    "PLANNING": "Planejando rota", "NAVIGATING": "Navegando",
    "AVOIDING": "Evitando obstáculo", "COMPLETED": "Exploração concluída",
    "ERROR": "Atenção necessária", "INITIALIZING": "Preparando missão",
    "SEARCHING_OBJECT": "Procurando objeto", "OBJECT_DETECTED": "Objeto detectado",
    "CHECKING_DESTINATION": "Verificando destino", "EXPLORING": "Explorando",
    "PLANNING_PUSHES": "Planejando empurrões", "APPROACHING_OBJECT": "Aproximando do objeto",
    "ALIGNING_FOR_PUSH": "Alinhando para empurrar", "EXECUTING_PUSH": "Empurrando objeto",
    "VERIFYING_OBJECT_POSITION": "Verificando posição", "REPLANNING": "Replanejando",
    "RECOVERING": "Recuperando observação", "REPOSITIONING": "Reposicionando",
    "MISSION_COMPLETED": "Entrega concluída", "MISSION_BLOCKED": "Missão bloqueada",
    "MISSION_FAILED": "Missão interrompida",
}
REASONS = {**REASONS, "waiting_for_start": "Tudo pronto para iniciar a exploração.",
           "waiting_for_mission": "Configure o objeto e o destino para iniciar.",
           "no_frontiers": "Não há novas fronteiras no mapa conhecido.",
           "no_reachable_frontiers": "Não há fronteiras alcançáveis com segurança.",
           "no_new_safe_frontier_viewpoints": "Não há novos pontos seguros de observação."}
SCENARIO_LABELS = {
    "empty": "Arena vazia", "static": "Arena estática", "complex": "Arena complexa",
    "room_simple": "Sala demonstrativa", "room_hidden": "Objeto oculto",
    "room_unknown_goal": "Destino desconhecido", "room_replan": "Obstáculo dinâmico",
    "room_impossible": "Entrega bloqueada", "room_negative": "Coordenadas negativas",
}
TABS = [("overview", "Visão geral"), ("mission", "Missão"), ("telemetry", "Telemetria"),
        ("environment", "Ambiente"), ("help", "Guia de uso")]


class Workbench:
    def __init__(self, engine, output, *, theme="dark", view="3d"):
        pygame.init()
        self.engine, self.output = engine, Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.window = pygame.display.set_mode((1440, 960), pygame.RESIZABLE)
        pygame.display.set_caption("AGILV — Laboratório de autonomia")
        self.font = pygame.font.SysFont("Segoe UI", 17)
        self.small = pygame.font.SysFont("Segoe UI", 14)
        self.micro = pygame.font.SysFont("Segoe UI", 12)
        self.large = pygame.font.SysFont("Segoe UI", 29, bold=True)
        self.heading = pygame.font.SysFont("Segoe UI", 18, bold=True)
        self.number = pygame.font.SysFont("Consolas", 29)
        self.mono = pygame.font.SysFont("Consolas", 15)
        self.theme = THEMES[theme]
        self.surface = self.window
        self.renderer = ArenaRenderer(self.surface, engine)
        self.renderer.isometric = view=="3d"
        self.mission_panel = MissionPanel(self)
        self.show_sensors = self.show_planning = True
        self.edit_kind, self.remove_mode = None, False
        self.scroll, self.running = 0, True
        self.active_tab = "overview"
        self.drag_camera = None
        self.message = "Pronto para começar. Escolha um modo e clique em Explorar."
        self.buttons = []
        self.layout()

    def text(self, text, x, y, color=None, font=None):
        self.surface.blit((font or self.font).render(str(text), True, color or self.theme.text), (x,y))

    def wrapped(self, text, x, y, width, color=None, font=None):
        font, line = font or self.small, ""
        for word in str(text).split():
            candidate = (line + " " + word).strip()
            if line and font.size(candidate)[0] > width:
                self.text(line,x,y,color,font)
                y += font.get_linesize()+3
                line = word
            else:
                line = candidate
        if line:
            self.text(line,x,y,color,font)
            y += font.get_linesize()+3
        return y

    def fit_text(self, text, rect, color=None, font=None):
        font = font or self.small
        text = str(text)
        while text and font.size(text)[0] > rect.w:
            text = text[:-2] + "…" if len(text)>2 else ""
        self.text(text,rect.x,rect.y,color,font)

    def card(self, rect, title=None, subtitle=None):
        pygame.draw.rect(self.surface,self.theme.panel,rect,border_radius=12)
        pygame.draw.rect(self.surface,self.theme.border,rect,1,border_radius=12)
        if title:
            self.text(title,rect.x+20,rect.y+17,font=self.heading)
        if subtitle:
            self.fit_text(subtitle,pygame.Rect(rect.x+20,rect.y+44,rect.w-40,22),self.theme.muted)

    def button(self, rect, label, key, selected=False, primary=False):
        theme = self.theme
        hover = rect.collidepoint(self.content_position(pygame.mouse.get_pos()))
        filled = selected or primary
        pygame.draw.rect(self.surface,theme.accent if filled else theme.hover if hover else theme.control,
                         rect,border_radius=7)
        pygame.draw.rect(self.surface,theme.accent if filled else theme.border,rect,1,border_radius=7)
        image = self.small.render(label,True,theme.on_accent if filled else theme.text)
        clip = self.surface.get_clip()
        self.surface.set_clip(clip.clip(rect.inflate(-10,-4)))
        self.surface.blit(image,image.get_rect(center=rect.center))
        self.surface.set_clip(clip)
        self.buttons.append((rect,label,key))

    def flow(self, rect, controls, y=None):
        x, y = rect.x+20, rect.y+76 if y is None else y
        for label,key,selected in controls:
            width = min(rect.w-40,max(84,self.small.size(label)[0]+26))
            if x+width > rect.right-20:
                x,y = rect.x+20,y+44
            self.button(pygame.Rect(x,y,width,34),label,key,selected)
            x += width+8
        return y+48

    def layout(self):
        width = max(420,self.window.get_width())
        margin, gap = 24,16
        inner = width-margin*2
        self.narrow = width < 900
        self.toolbar_rect = pygame.Rect(margin,148,inner,118 if width<860 else 68)
        self.metrics_y = self.toolbar_rect.bottom+16
        self.body_y = self.metrics_y+(180 if width<720 else 96)+16
        self.operation_rect = self.toolbar_rect
        self.truth_rect = self.map_rect = pygame.Rect(0,0,0,0)
        self.mission_rect = pygame.Rect(0,0,0,0)
        self.environment_rect = pygame.Rect(0,0,0,0)
        self.telemetry_rect = pygame.Rect(margin,self.body_y,inner,740)
        top = self.body_y
        if self.active_tab == "mission":
            self.mission_rect = pygame.Rect(margin,top,inner,self.mission_panel.required_height(inner))
            top = self.mission_rect.bottom+gap
        if self.active_tab == "environment":
            rows = 0
            for _,controls in self.environment_groups():
                used, count = 0, 1
                for label,_,_ in controls:
                    bw = min(inner-40,max(84,self.small.size(label)[0]+26))
                    if used and used+bw>inner-40:
                        count += 1
                        used = 0
                    used += bw+8
                rows += count
            self.environment_rect = pygame.Rect(margin,top,inner,96+31*4+44*rows)
            top = self.environment_rect.bottom+gap
        if self.active_tab in ("overview","mission","environment"):
            if not self.narrow:
                cw = (inner-gap)//2
                side = min(474,cw-40,max(300,self.window.get_height()-self.body_y-256))
                self.truth_rect = pygame.Rect(margin,top,cw,side+122)
                self.map_rect = pygame.Rect(margin+cw+gap,top,inner-cw-gap,side+122)
            else:
                side = min(500,inner-40)
                self.truth_rect = pygame.Rect(margin,top,inner,side+158)
                self.map_rect = pygame.Rect(margin,self.truth_rect.bottom+gap,inner,side+142)
            self.renderer.left = pygame.Rect(self.truth_rect.centerx-side//2, self.truth_rect.y+70,side,side)
            if self.renderer.isometric:
                self.renderer.left = pygame.Rect(self.truth_rect.x+20,self.truth_rect.y+70,self.truth_rect.w-40,side)
            self.renderer.right = pygame.Rect(self.map_rect.centerx-side//2,self.map_rect.y+70,side,side)
            self.sensor_strip = pygame.Rect(margin,self.map_rect.bottom+gap,inner,132 if width<720 else 76)
            bottom = self.sensor_strip.bottom
        elif self.active_tab == "telemetry":
            count = len(self.engine.robot.config.sensors)
            sensor_height = max(344,78+count*60)
            bottom = self.body_y + (492+632+360+sensor_height+16+110 if self.narrow else 246+316+max(344,sensor_height)+16+110)
        else:
            bottom = self.body_y + (1560 if self.narrow else 780)
        self.content_bottom = bottom+28
        height = max(self.window.get_height(), self.content_bottom+48)
        if self.surface is self.window or self.surface.get_size() != (width,height):
            self.surface = pygame.Surface((width,height))
        self.renderer.surface, self.renderer.theme = self.surface,self.theme
        self.scroll = max(0,min(self.scroll,self.max_scroll))

    @property
    def max_scroll(self):
        return max(0,self.surface.get_height()-self.window.get_height())

    def state(self):
        e = self.engine
        if e.paused:
            return "Simulação pausada"
        if e.manual_mode:
            return "Controle manual"
        return STATES.get(e.robot.mission.state.value if e.robot.mission.active else e.robot.controller.state.value,
                          e.robot.controller.state.value)

    def draw_header(self):
        t,w = self.theme,self.surface.get_width()
        self.text("AGILV",24,18,font=self.large)
        if w >= 650:
            self.text("/",131,25,t.muted)
            self.text("Laboratório de autonomia",153,25,font=self.heading)
        self.text("SIMULADOR LOCAL   /   DADOS SIMULADOS",25,59,t.muted,self.micro)
        self.button(pygame.Rect(w-165,24,141,34),"Tema: "+t.label,"theme")
        pygame.draw.line(self.surface,t.border,(24,83),(w-24,83))
        x = 24
        for key,label in TABS:
            bw = self.small.size(label)[0]+32
            if self.narrow:
                bw = (w-48)//len(TABS)
                label = {"overview":"Início","environment":"Arena","telemetry":"Dados","help":"Guia"}.get(key,label)
            self.button(pygame.Rect(x,96,bw,34),label,("tab",key),self.active_tab==key)
            x += bw+ (0 if self.narrow else 8)

    def draw_toolbar(self):
        e,t,r = self.engine,self.theme,self.toolbar_rect
        self.card(r)
        self.button(pygame.Rect(r.x+16,r.y+16,112,36),"Explorar",pygame.K_e,primary=True)
        self.button(pygame.Rect(r.x+136,r.y+16,112,36),"Continuar" if e.paused else "Pausar",pygame.K_SPACE,e.paused)
        self.button(pygame.Rect(r.x+256,r.y+16,88,36),"Reiniciar",pygame.K_r)
        x,y = r.x+364,r.y+16
        if r.w < 800:
            x,y = r.x+16,r.y+66
        self.button(pygame.Rect(x,y,34,36),"−",pygame.K_MINUS)
        self.text(f"{e.speed:g}×",x+46,y+7,font=self.mono)
        self.button(pygame.Rect(x+90,y,34,36),"+",pygame.K_PLUS)
        if r.w >= 1100:
            self.button(pygame.Rect(x+146,y,146,36),{"classic":"Modo: Clássico","unknown":"Sala desconhecida","mission":"Modo: Missão"}[e.mode],("tab","environment"))
            self.button(pygame.Rect(x+300,y,100,36),"Manual · M",pygame.K_m,e.manual_mode)
        if r.w >= 1100:
            self.fit_text(self.state(),pygame.Rect(r.right-300,y+7,276,24),t.muted)
        elif r.w >= 650:
            self.fit_text(self.state(),pygame.Rect(x+150,y+7,r.right-x-170,24),t.muted)

    def draw_metrics(self):
        e,t = self.engine,self.engine.telemetry()
        values = [("VELOCIDADE LINEAR",f"{t['linear_m_s']:.3f}","m/s · estimada"),
                  ("MAPA CONHECIDO",f"{t['explored_percent']:.1f}%",f"{t['known_cells']} células classificadas"),
                  ("DISTÂNCIA PERCORRIDA",f"{t['distance_m']:.2f}","m · odometria"),
                  ("TEMPO SIMULADO",f"{e.time:05.1f}","s · passo fixo de 20 ms")]
        columns = 2 if self.surface.get_width()<720 else 4
        cw = (self.surface.get_width()-48-(columns-1)*12)//columns
        for i,(label,value,unit) in enumerate(values):
            r = pygame.Rect(24+(i%columns)*(cw+12),self.metrics_y+(i//columns)*90,cw,84)
            self.card(r)
            self.text(label,r.x+16,r.y+10,self.theme.muted,self.micro)
            self.text(value,r.x+16,r.y+29,font=self.number)
            self.fit_text(unit,pygame.Rect(r.x+16,r.y+61,r.w-32,18),self.theme.muted,self.micro)

    def draw_views(self):
        t = self.theme
        self.card(self.truth_rect,"Ambiente simulado",SCENARIO_LABELS.get(self.engine.scenario,self.engine.scenario)+" · referencial global")
        self.card(self.map_rect,"Percepção do robô","Mapa de ocupação · pose estimada")
        r = self.truth_rect
        if r.w>=440:
            self.button(pygame.Rect(r.right-159,r.y+18,60,30),"2D",("view",False),not self.renderer.isometric)
            self.button(pygame.Rect(r.right-91,r.y+18,71,30),"3D",("view",True),self.renderer.isometric)
            if r.w>=620:
                self.button(pygame.Rect(r.right-254,r.y+18,87,30),"Sensores",pygame.K_v,self.show_sensors)
        else:
            self.button(pygame.Rect(r.right-82,r.y+40,62,28),"2D / 3D","view")
        if self.map_rect.w>=440:
            self.button(pygame.Rect(self.map_rect.right-110,self.map_rect.y+18,90,30),"Plano",pygame.K_p,self.show_planning)
        self.renderer.draw(self.show_sensors,self.show_planning)
        y = self.renderer.left.bottom+12
        self.fit_text("Arraste para orbitar · roda para zoom · H para centralizar" if self.renderer.isometric
                      else "Vista superior · use a seção Ambiente para editar",
                      pygame.Rect(r.x+20,y,r.w-40,22),t.muted,self.micro)
        space = 220 if self.renderer.isometric and r.w>=440 else 40
        self.fit_text("Alturas ilustrativas · física planar" if self.renderer.isometric else SCENARIO_LABELS.get(self.engine.scenario,self.engine.scenario),
                      pygame.Rect(r.x+20,y+20,r.w-space,22),t.muted,self.micro)
        if self.renderer.isometric and r.w>=440:
            self.button(pygame.Rect(r.right-198,y+15,94,24),"Focar AGV","focus_camera")
            self.button(pygame.Rect(r.right-96,y+15,76,24),"Redefinir",pygame.K_h)
        r = self.map_rect
        y = self.renderer.right.bottom+12
        x = r.x+20
        for label,color in [("Desconhecido",t.unknown),("Livre",t.free),("Ocupado",t.occupied)]:
            pygame.draw.rect(self.surface,color,(x,y+3,10,10))
            pygame.draw.rect(self.surface,t.muted,(x,y+3,10,10),1)
            self.text(label,x+16,y,t.muted,self.micro)
            x += self.micro.size(label)[0]+34
        self.fit_text("Contínua: trajetória  /  Tracejada: plano  /  alvo: destino",
                      pygame.Rect(r.x+20,y+20,r.w-40,22),t.muted,self.micro)

    def draw_sensor_strip(self):
        e,t,r = self.engine,self.theme,self.sensor_strip
        self.card(r)
        self.text("ULTRASSOM",r.x+18,r.y+15,t.muted,self.micro)
        self.text("Leituras simuladas",r.x+18,r.y+37,font=self.small)
        specs = e.robot.config.sensors
        start_x = r.x+190 if r.w>=700 else r.x+18
        start_y = r.y+18 if r.w>=700 else r.y+70
        cw = max(1,(r.right-start_x-16)//max(1,len(specs)))
        names = {"front":"Frente","left":"Esquerda","right":"Direita","rear":"Traseiro"}
        for i,spec in enumerate(specs):
            x = start_x+i*cw
            reading = e.robot.readings.get(spec.name)
            distance = reading.distance if reading else None
            status = reading.status.value if reading else "pending"
            value = "—" if distance is None else f"{distance*100:.1f} cm"
            label = names.get(spec.name,spec.name)
            if status in ("pending","invalid","no_echo"):
                value = {"pending":"Aguardando","invalid":"Inválido","no_echo":"Sem eco"}[status]
            self.fit_text(label,pygame.Rect(x,start_y,cw-14,20),t.muted,self.micro)
            self.fit_text(value,pygame.Rect(x,start_y+19,cw-14,24),font=self.mono)
            if distance is not None and status in ("hit","movable"):
                bw = max(5,cw-26)
                pygame.draw.rect(self.surface,t.control,(x,start_y+47,bw,3),border_radius=1)
                pygame.draw.rect(self.surface,t.text,(x,start_y+47,max(1,round(bw*min(1,distance/spec.maximum))),3))

    def draw_environment(self):
        r = self.environment_rect
        self.card(r,"Ambiente e operação","Escolha o modo, prepare a sala e salve seus experimentos.")
        y = r.y+76
        for label,controls in self.environment_groups():
            self.text(label,r.x+20,y,self.theme.muted,self.micro)
            y = self.flow(r,controls,y+23)+4

    def environment_groups(self):
        e = self.engine
        return [
            ("01  MODO DE OPERAÇÃO",[("Clássico · F1",("mission_action",("mode","classic")),e.mode=="classic"),
              ("Sala desconhecida · F2",("mission_action",("mode","unknown")),e.mode=="unknown"),
              ("Missão de entrega · F3",("mission_action",("mode","mission")),e.mode=="mission"),
              ("Controle manual · M",pygame.K_m,e.manual_mode)]),
            ("02  CENÁRIO",[(SCENARIO_LABELS[name],("scenario",name),e.scenario==name) for name in ("empty","static","complex")]+
             [("Próxima sala · F4",pygame.K_F4,False)]),
            ("03  EDITAR NA VISTA 2D",[("Cursor","select",not(self.edit_kind or self.remove_mode or self.mission_panel.place or self.mission_panel.add_block)),
              ("Retângulo · B",pygame.K_b,self.edit_kind=="rectangle"),
              ("Círculo · C",pygame.K_c,self.edit_kind=="circle"),("Bloco · N",pygame.K_n,self.mission_panel.add_block),
              ("Colocar AGV · O",pygame.K_o,self.mission_panel.place),("Remover","remove",self.remove_mode),
              (f"Orientação: {math.degrees(self.mission_panel.angle)%360:.0f}°",("mission_action",("angle",None)),False),
              ("Nova origem · J",pygame.K_j,False)]),
            ("04  ARQUIVOS",[("Salvar cenário · F5",pygame.K_F5,False),("Carregar · F9",pygame.K_F9,False),
              ("Mapa JSON · S",pygame.K_s,False),("Telemetria CSV · T",pygame.K_t,False)])]

    def data_card(self,rect,title,rows,note=None):
        self.card(rect,title)
        y = rect.y+58
        for label,value in rows:
            self.text(label,rect.x+20,y,self.theme.muted,self.small)
            self.fit_text(value,pygame.Rect(rect.x+20,y+22,rect.w-40,25),font=self.mono)
            y += 60
        if note:
            self.wrapped(note,rect.x+20,y,rect.w-40,self.theme.muted,self.small)

    def sparkline(self,rect,key,label,unit):
        self.card(rect,label,"Últimos 60 s de tempo simulado")
        records = [r for r in self.engine.records if r['time_s']>=self.engine.time-60]
        graph = pygame.Rect(rect.x+24,rect.y+89,rect.w-48,100)
        for j in range(3):
            y = graph.y+j*graph.h//2
            pygame.draw.line(self.surface,self.theme.border,(graph.x,y),(graph.right,y))
        if len(records)<2:
            self.text("O gráfico aparece ao iniciar a simulação.",graph.x,graph.centery-8,self.theme.muted,self.small)
            return
        values = [r[key] for r in records]
        low,high = min(0,min(values)),max(values)
        if high-low<0.001:
            high = low+0.001
        first,last = records[0]['time_s'],records[-1]['time_s']
        points = [(graph.x+(r['time_s']-first)/max(last-first,0.001)*graph.w,
                   graph.bottom-(r[key]-low)/(high-low)*graph.h) for r in records]
        pygame.draw.lines(self.surface,self.theme.text,False,points,2)
        self.text(f"{high:.3f} {unit}",graph.x,graph.y-21,self.theme.muted,self.micro)
        self.text(f"{low:.3f}",graph.x,graph.bottom+6,self.theme.muted,self.micro)
        self.text(f"{last-first:.0f} s",graph.right-35,graph.bottom+6,self.theme.muted,self.micro)

    def draw_telemetry(self):
        e,t = self.engine,self.engine.telemetry()
        inner = self.surface.get_width()-48
        cw = inner if self.narrow else (inner-16)//2
        def slot(col,y,height):
            return pygame.Rect(24 if self.narrow else 24+col*(cw+16),y,cw,height)
        y = self.body_y
        self.sparkline(slot(0,y,230),"linear_m_s","Velocidade linear","m/s")
        y2 = y+246 if self.narrow else y
        self.sparkline(slot(1,y2,230),"position_error_m","Erro de localização","m")
        y = y2+246
        reference = "global" if e.mode=="classic" else "local da partida"
        self.data_card(slot(0,y,300),"Localização",[
            ("Pose estimada · "+reference,f"X {t['estimated_x_m']:.3f}  Y {t['estimated_y_m']:.3f} m  θ {math.degrees(t['estimated_theta_rad']):.1f}°"),
            ("Pose verdadeira · global",f"X {t['true_x_m']:.3f}  Y {t['true_y_m']:.3f} m  θ {math.degrees(t['true_theta_rad']):.1f}°"),
            ("Erro comparado no mesmo referencial",f"{t['position_error_m']*1000:.1f} mm")],
            "A verdade física serve à comparação visual. Não corrige a odometria.")
        y2 = y+316 if self.narrow else y
        self.data_card(slot(1,y2,300),"Tração e encoders",[
            ("Velocidade angular estimada",f"{t['angular_rad_s']:.3f} rad/s"),
            ("Rodas · esquerda / direita",f"{t['left_rad_s']:.2f} / {t['right_rad_s']:.2f} rad/s"),
            ("Encoders · esquerda / direita",f"{t['left_ticks']} / {t['right_ticks']} pulsos")])
        y = y2+316
        self.data_card(slot(0,y,344),"Navegação e segurança",[
            ("Estado atual",self.state()),("Meta / replanejamentos",f"{t['goal']} / {t['replans']}"),
            ("Parada de segurança", "ATIVA · translação bloqueada" if t['emergency_stop'] else "Inativa"),
            ("Contatos físicos / metas alcançadas",f"{t['collisions']} / {t['goals_reached']}")])
        y2 = y+360 if self.narrow else y
        rows = []
        names = {"front":"Frente","left":"Esquerda","right":"Direita","rear":"Traseiro"}
        statuses = {"pending":"aguardando","hit":"eco válido","movable":"objeto móvel",
                    "no_echo":"sem eco","invalid":"inválido"}
        for spec in e.robot.config.sensors:
            reading = e.robot.readings.get(spec.name)
            status = reading.status.value if reading else "pending"
            value = f"{reading.distance:.3f} m" if reading and reading.distance is not None else "—"
            age = f" · idade {max(0,e.time-reading.timestamp):.2f} s" if reading else ""
            rows.append((names.get(spec.name,spec.name)+" · "+statuses.get(status,status),value+age))
        self.data_card(slot(1,y2,max(344,78+len(rows)*60)),"Sensores de distância",rows)
        y = y2+max(360,94+len(rows)*60)
        self.card(pygame.Rect(24,y,inner,110),"Como interpretar o mapa")
        self.wrapped("O percentual indica células classificadas / células alocadas. No mapa expansível, a base cresce com a exploração; o percentual pode diminuir. Não representa a cobertura total da sala.",
                     44,y+52,inner-40,self.theme.muted)

    def draw_help(self):
        inner = self.surface.get_width()-48
        cw = inner if self.narrow else (inner-16)//2
        groups = [
            ("01  Comece por aqui",[("Ambiente","Escolha Clássico ou Sala desconhecida e um cenário."),
                ("Explorar · E","Inicia o mapeamento a partir da pose atual."),
                ("Pausar · Espaço","Congela física, sensores e relógio."),
                ("Reiniciar · R","Restaura o cenário e zera o experimento.")]),
            ("02  Entregue um objeto",[("Missão","Escolha a cor e a forma do alvo."),
                ("Destino X / Y","Use células de 15 cm; valores negativos são aceitos."),
                ("Iniciar · G","O robô procura o alvo por observações da câmera."),
                ("Cancelar · U","Interrompe a missão e comanda parada.")]),
            ("03  Visualização e controle",[("2D / 3D · D","Alterna a vista do ambiente verdadeiro."),
                ("Câmera 3D","Arraste para orbitar; roda: zoom; botão central: mover; H: redefinir."),
                ("Manual · M / setas","Avançar, recuar e girar; respeita a segurança."),
                ("V / P / + / −","Sensores, planejamento e escala do tempo.")]),
            ("04  Experimentos e limites",[("S / T","Exportam mapa JSON e telemetria CSV."),
                ("F5 / F9","Salvam e carregam o cenário em outputs/."),
                ("Simulação planar","Volumes e alturas 3D são ilustrativos."),
                ("Hardware","Não há conexão com o robô físico nesta interface.")])]
        for i,(title,rows) in enumerate(groups):
            col,row = (0,i) if self.narrow else (i%2,i//2)
            r = pygame.Rect(24+col*(cw+16),self.body_y+row*390,cw,374)
            self.card(r,title)
            y = r.y+62
            for label,value in rows:
                self.text(label,r.x+20,y,font=self.small)
                y = self.wrapped(value,r.x+20,y+24,r.w-40,self.theme.muted)+17

    def draw_footer(self):
        # Fixed status line remains visible while the document scrolls.
        footer = pygame.Rect(0,self.window.get_height()-40,self.window.get_width(),40)
        pygame.draw.rect(self.window,self.theme.panel,footer)
        pygame.draw.line(self.window,self.theme.border,footer.topleft,footer.topright)
        text = self.message
        while self.small.size(text)[0] > footer.w-135 and len(text)>2:
            text = text[:-2]+"…"
        self.window.blit(self.small.render(text,True,self.theme.muted),(24,footer.y+11))
        self.window.blit(self.micro.render("SIMULAÇÃO",True,self.theme.muted),(footer.right-103,footer.y+13))
        if self.max_scroll:
            h = self.window.get_height()-self.sticky_height-44
            thumb_h = max(18,h*h/(self.surface.get_height()-self.sticky_height))
            y = self.sticky_height+(h-thumb_h)*self.scroll/self.max_scroll
            pygame.draw.rect(self.window,self.theme.muted,(self.window.get_width()-7,y,3,thumb_h),border_radius=1)

    @property
    def sticky_height(self):
        return self.toolbar_rect.bottom+12

    def draw(self):
        self.layout()
        self.buttons = []
        self.mission_panel.widgets = []
        self.surface.fill(self.theme.background)
        self.draw_header()
        self.draw_toolbar()
        self.draw_metrics()
        if self.active_tab in ("overview","mission","environment"):
            # Preview must be updated before rendering the map.
            self.mission_panel.update_preview()
            if self.active_tab=="mission":
                self.mission_panel.draw()
            elif self.active_tab=="environment":
                self.draw_environment()
            self.draw_views()
            self.draw_sensor_strip()
        elif self.active_tab=="telemetry":
            self.draw_telemetry()
        else:
            self.draw_help()
        self.window.fill(self.theme.background)
        self.window.blit(self.surface,(0,-self.scroll))
        self.window.blit(self.surface,(0,0),pygame.Rect(0,0,self.surface.get_width(),self.sticky_height))
        self.draw_footer()
        pygame.display.flip()
