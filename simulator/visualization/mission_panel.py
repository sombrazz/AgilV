"""Mission widgets and operator inputs. No robot decision logic lives here."""
import math
import pygame
from robotics.frames import operator_to_metric,metric_to_operator
from robotics.models import Pose
from perception.observations import COLORS,SHAPES
from simulation.blocks import Block
from simulation.scenarios import MISSION_SCENARIOS
from visualization.theme import DARK
from visualization.mission_form import MissionForm

REASONS = {
    "delivery_verified_by_three_camera_frames":"Entrega confirmada por três observações novas da câmera.",
    "drive_overload_localization_uncertain":"Acionamento sobrecarregado: posição incerta. Pare e redefina o referencial.",
    "destination_unknown_or_blocked":"Destino ainda desconhecido ou bloqueado; procurando outra observação.",
    "no_push_route_or_support_access":"Não há rota de empurrão com acesso seguro ao apoio.",
    "object_not_found_no_search_frontiers":"Objeto não encontrado e busca segura esgotada.",
    "mission_time_budget_exhausted":"Limite de tempo da missão atingido.",
    "block_observation_stale":"Bloco fora de observação; recuperando a câmera.",
    "block_stuck_or_no_visual_progress":"Bloco sem progresso visual; interrompendo o empurrão.",
    "new_obstacle_or_unknown_push_cell":"Nova evidência bloqueou o próximo empurrão.",
    "cannot_reacquire_block":"Não foi possível observar o bloco novamente.",
    "searching_visual_match":"Explorando para encontrar cor e forma solicitadas.",
    "searching_block_and_support_states":"Buscando uma sequência de empurrões e posições de apoio.",
    "moving_to_reachable_support_pose":"Navegando até o apoio atrás do bloco.",
    "controlled_contact_with_observed_block":"Empurrando por contato, com acompanhamento visual.",
    "continuing_push_line":"Continuando a sequência de empurrões.",
    "release_contact_before_changing_direction":"Afastando-se antes de mudar o lado do empurrão.",
    "checking_push_from_fresh_camera_frames":"Robô parado; verificando a posição observada do bloco.",
}


class MissionPanel(MissionForm):
    def __init__(self,dashboard):
        self.dashboard = dashboard
        self.color_index = self.shape_index = 0
        self.values = {"x":"4","y":"0"}
        if dashboard.engine.robot.mission.request:
            request = dashboard.engine.robot.mission.request
            self.values = {"x":str(request.x),"y":str(request.y)}
            self.color_index,self.shape_index = COLORS.index(request.color),SHAPES.index(request.shape)
        self.focus = None
        self.place = self.add_block = False
        self.angle = 0.0
        self.widgets = []

    @property
    def engine(self):
        return self.dashboard.engine

    def button(self,rect,label,action,selected=False):
        d = self.dashboard
        theme = getattr(d, "theme", DARK)
        hovered = rect.collidepoint(d.content_position(pygame.mouse.get_pos()))
        background = theme.accent if selected else theme.hover if hovered else theme.control
        foreground = theme.on_accent if selected else theme.text
        pygame.draw.rect(d.surface, background, rect, border_radius=5)
        pygame.draw.rect(d.surface, theme.border, rect, 1, border_radius=5)
        previous_clip = d.surface.get_clip()
        d.surface.set_clip(previous_clip.clip(rect.inflate(-8, -4)))
        d.text(label, rect.x + 9, rect.centery - d.small.get_height() // 2,
               foreground, d.small)
        d.surface.set_clip(previous_clip)
        self.widgets.append((rect,action))

    def destination(self):
        return int(self.values["x"]),int(self.values["y"])
    def action(self,action):
        kind,value = action
        e,d = self.engine,self.dashboard
        if kind == "mode":
            if value != "classic" and e.mode == "classic" and not e.world.blocks:
                e.select_scenario("room_simple")
            elif value == "classic" and e.scenario in MISSION_SCENARIOS:
                e.select_scenario("static")
            e.set_mode(value)
            self.focus = None
            d.message = "Modo alterado; mapa e referencial reiniciados."
        elif kind == "color":
            self.color_index = (self.color_index+1)%len(COLORS)
        elif kind == "shape":
            self.shape_index = (self.shape_index+1)%len(SHAPES)
        elif kind == "input":
            self.focus = value
        elif kind == "start":
            self.focus = None
            e.start_mission(COLORS[self.color_index],SHAPES[self.shape_index],*self.destination())
            e.paused = False
            d.message = "Missão iniciada. Acompanhe a descoberta do alvo no mapa estimado."
        elif kind == "cancel":
            e.cancel_mission()
            d.message = "Missão cancelada. Comando de parada enviado."
        elif kind == "place":
            self.place,self.add_block = not self.place,False
            d.message = "Clique na arena verdadeira para colocar o AGV. [ / ] ajustam a orientação."
        elif kind == "angle":
            self.angle += math.pi/12

    def click(self,event):
        if event.button != 1:
            return False
        for rect,action in self.widgets:
            if rect.collidepoint(event.pos):
                self.action(action)
                return True
        renderer = self.dashboard.renderer
        if renderer.right.collidepoint(event.pos) and self.engine.mode != "classic":
            point = renderer.metric(renderer.right,event.pos)
            grid = self.engine.robot.grid
            col,row = grid.cell(*point)
            if grid.classify()[row,col] != grid.FREE:
                raise ValueError("Selecione uma célula livre conhecida.")
            x,y = metric_to_operator(*point)
            col,row = grid.cell(*operator_to_metric(x,y))
            if grid.classify()[row,col] != grid.FREE:
                raise ValueError("O centro da célula de 15 cm ainda não está livre no mapa.")
            self.values = {"x":str(x),"y":str(y)}
            return True
        if renderer.left.collidepoint(event.pos) and (self.place or self.add_block):
            x,y = renderer.metric(renderer.left,event.pos)
            if self.place:
                self.engine.place_robot(Pose(x,y,self.angle))
                self.place = False
                self.dashboard.message = "Robô colocado. Nova origem local: (0,0), theta = 0."
            else:
                world = self.engine.world
                block = Block(f"object-{len(world.blocks)+1}-{self.engine.steps}",COLORS[self.color_index],SHAPES[self.shape_index],x,y,
                              width=0.1 if SHAPES[self.shape_index] == "rectangle" else 0.07)
                if block.collides(self.engine.physics.pose.x,self.engine.physics.pose.y,self.engine.config.radius):
                    raise ValueError("Bloco sobrepõe o robô atual.")
                world.add_block(block)
            return True
        self.focus = None
        return False

    def input_key(self,event):
        if self.focus is None:
            return False
        value = self.values[self.focus]
        if event.key == pygame.K_BACKSPACE:
            self.values[self.focus] = value[:-1]
        elif event.key in (pygame.K_RETURN,pygame.K_TAB):
            if event.key == pygame.K_TAB:
                self.focus = "y" if self.focus == "x" else "x"
            else:
                self.destination()
                self.focus = None
        elif event.unicode in "-0123456789" and event.unicode and len(value)<5:
            self.values[self.focus] += event.unicode
        return True

    def key(self,key):
        modes = {pygame.K_F1:"classic",pygame.K_F2:"unknown",pygame.K_F3:"mission"}
        if key in modes:
            self.action(("mode",modes[key]))
        elif key == pygame.K_g:
            self.action(("start",None))
        elif key == pygame.K_u:
            self.action(("cancel",None))
        elif key == pygame.K_o:
            self.action(("place",None))
        elif key == pygame.K_j:
            self.engine.place_robot(self.engine.physics.pose)
        elif key in (pygame.K_LEFTBRACKET,pygame.K_RIGHTBRACKET):
            self.angle += (-1 if key == pygame.K_LEFTBRACKET else 1)*math.pi/12
        elif key == pygame.K_n:
            self.add_block,self.place = not self.add_block,False
            self.dashboard.message = "Clique na arena para adicionar bloco com a cor/forma selecionadas."
        elif key == pygame.K_F4:
            current = self.engine.scenario
            index = (MISSION_SCENARIOS.index(current)+1)%len(MISSION_SCENARIOS) if current in MISSION_SCENARIOS else 0
            self.engine.select_scenario(MISSION_SCENARIOS[index])
            self.engine.set_mode("unknown")
        else:
            return False
        return True
