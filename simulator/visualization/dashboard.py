"""Eventos e comandos do operador. A apresentação fica em workbench.py."""

import pygame

from robotics.models import Velocity
from simulation.scenarios import SCENARIOS
from simulation.world import Obstacle, World
from visualization.workbench import Workbench
from visualization.theme import DARK, LIGHT


class Dashboard(Workbench):
    def activate(self, action):
        if isinstance(action, tuple):
            kind, value = action
            if kind == "tab":
                self.active_tab, self.scroll = value, 0
                self.mission_panel.focus = None
                self.drag_camera = None
                self.layout()
            elif kind == "view":
                self.renderer.isometric = value
                self.layout()
                self.message = "Arraste para orbitar, use a roda para zoom e H para centralizar." if value else "Vista superior 2D. Edição e posicionamento disponíveis."
            elif kind == "mission_action":
                self.mission_panel.action(value)
            elif kind == "scenario":
                mode = "classic" if value in SCENARIOS else "unknown"
                self.engine.select_scenario(value)
                self.engine.set_mode(mode)
                self.message = "Cenário carregado. Simulação reiniciada."
            return
        if action == "theme":
            self.theme = LIGHT if self.theme.name == "dark" else DARK
            self.renderer.theme = self.theme
        elif action == "view":
            self.activate(("view",not self.renderer.isometric))
        elif action == "remove":
            self.remove_mode = not self.remove_mode
            self.edit_kind = None
            self.mission_panel.place = self.mission_panel.add_block = False
            self.renderer.isometric = False
            self.message = "Clique no ambiente para remover. Clique em Remover novamente para sair."
        elif action == "select":
            self.edit_kind, self.remove_mode = None, False
            self.mission_panel.place = self.mission_panel.add_block = False
            self.message = "Edição encerrada."
        elif action == "focus_camera":
            self.renderer.scene.focus(self.engine.physics.pose,self.engine.world.size,self.renderer.left)
        else:
            self.key(action)

    def horizontal_scroll(self):
        # A largura mínima preserva controles legíveis em janelas muito estreitas.
        return 0


    def content_position(self, position):
        return position[0],position[1]+(self.scroll if position[1]>=self.sticky_height else 0)


    def key(self, key):
        e = self.engine
        if key == pygame.K_ESCAPE:
            if self.edit_kind or self.remove_mode or self.mission_panel.place or self.mission_panel.add_block:
                self.activate("select")
                return
            self.running = False
            return
        if key in (pygame.K_b, pygame.K_c, pygame.K_o, pygame.K_n):
            self.remove_mode = False
            self.edit_kind = None
            self.mission_panel.place = self.mission_panel.add_block = False
            self.renderer.isometric = False
            self.layout()
        if self.mission_panel.key(key):
            return
        if key == pygame.K_e:
            e.start()
            e.paused = False
            self.message = "Exploração iniciada. O mapa é construído pelas leituras dos sensores."
        elif key == pygame.K_SPACE:
            e.paused = not e.paused
        elif key == pygame.K_r:
            e.reset()
        elif key == pygame.K_m:
            e.toggle_manual()
            self.message = "Use as setas para conduzir. A segurança pode bloquear a translação." if e.manual_mode else "Navegação autônoma retomada."
        elif key == pygame.K_d:
            self.activate("view")
        elif key == pygame.K_h:
            self.renderer.scene.reset()
        elif key == pygame.K_v:
            self.show_sensors = not self.show_sensors
        elif key == pygame.K_p:
            self.show_planning = not self.show_planning
        elif key in (pygame.K_1, pygame.K_2, pygame.K_3):
            self.activate(("scenario",SCENARIOS[key-pygame.K_1]))
        elif key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            e.speed = min(8, e.speed * 2)
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            e.speed = max(0.25, e.speed / 2)
        elif key in (pygame.K_b, pygame.K_c):
            self.edit_kind = "rectangle" if key == pygame.K_b else "circle"
            self.message = "Clique no ambiente verdadeiro para inserir o obstáculo."
        elif key == pygame.K_s:
            e.robot.grid.save(self.output / "map.json")
            self.message = f"Mapa exportado: {self.output / 'map.json'}"
        elif key == pygame.K_t:
            e.export_csv(self.output / "telemetry.csv")
            self.message = f"Telemetria exportada: {self.output / 'telemetry.csv'}"
        elif key == pygame.K_F5:
            e.world.save(self.output / "scenario.json")
            self.message = f"Cenário salvo: {self.output / 'scenario.json'}"
        elif key == pygame.K_F9:
            e.load_world(World.load(self.output / "scenario.json", e.config.radius))
            self.message = "Cenário carregado; simulação reiniciada."


    def click(self, event):
        # API pública recebe coordenadas do conteúdo, como renderer.point().
        if event.button in (4, 5):
            self.scroll = max(0, min(
                self.scroll + (-80 if event.button == 4 else 80),
                self.surface.get_height() - self.window.get_height(),
            ))
            return
        for rect, label, key in self.buttons:
            if event.button == 1 and rect.collidepoint(event.pos):
                self.mission_panel.focus = None
                self.activate(key)
                return
        if self.active_tab not in ("overview","mission","environment"):
            return
        # A projeção não usa point/metric para seleção espacial.
        # Bloqueie antes de MissionPanel.click(), que também posiciona objetos.
        if self.renderer.isometric and self.renderer.left.collidepoint(event.pos):
            self.message = (
                "Vista isométrica somente para inspeção. "
                "Use o botão Vista superior 2D para editar ou posicionar."
            )
            return
        if self.mission_panel.click(event):
            return
        rect = self.renderer.left
        if not rect.collidepoint(event.pos):
            return
        x, y = self.renderer.metric(rect, event.pos)
        if event.button == 3 or event.button == 1 and self.remove_mode:
            self.engine.world.remove_at(x, y)
            self.message = "Obstáculo removido. O mapa depende de novas observações."
        elif event.button == 1 and self.edit_kind:
            obstacle = (
                Obstacle("circle", x, y, radius=0.07)
                if self.edit_kind == "circle"
                else Obstacle("rectangle", x - 0.07, y - 0.05, 0.14, 0.10)
            )
            self.engine.world.add(obstacle, self.engine.physics.pose)
            self.message = "Obstáculo inserido. O mapa depende dos sensores."


    def save_screenshot(self, path):
        pygame.image.save(self.surface, str(path))

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.VIDEORESIZE:
            self.window = pygame.display.set_mode((max(420,event.w),max(320,event.h)),pygame.RESIZABLE)
            self.layout()
        elif event.type in (pygame.WINDOWFOCUSLOST,pygame.WINDOWLEAVE):
            self.drag_camera = None
            self.engine.manual_command = Velocity()
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE and self.mission_panel.focus:
                self.mission_panel.focus = None
            elif not self.mission_panel.input_key(event):
                self.key(event.key)
        elif event.type == pygame.MOUSEWHEEL:
            position = self.content_position(pygame.mouse.get_pos())
            if self.renderer.isometric and self.truth_rect.w and self.renderer.left.collidepoint(position):
                self.renderer.scene.zoom_by(event.y)
            else:
                self.scroll = max(0,min(self.scroll-event.y*72,self.max_scroll))
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.pos[1] >= self.window.get_height()-40:
                return
            position = self.content_position(event.pos)
            if self.renderer.isometric and self.truth_rect.w and self.renderer.left.collidepoint(position) and event.button in (1,2):
                self.mission_panel.focus = None
                self.drag_camera = event.button
            else:
                self.click(pygame.event.Event(event.type,pos=position,button=event.button))
        elif event.type == pygame.MOUSEBUTTONUP:
            self.drag_camera = None
        elif event.type == pygame.MOUSEMOTION and self.drag_camera:
            dx,dy = event.rel
            if self.drag_camera==1:
                self.renderer.scene.orbit(dx,dy)
            else:
                self.renderer.scene.pan += pygame.Vector2(dx,dy)


    def run(self):
        clock = pygame.time.Clock()
        self.running = True
        try:
            while self.running:
                elapsed = min(clock.tick(60) / 1000, 0.1)
                for event in pygame.event.get():
                    try:
                        self.handle_event(event)
                    except (ValueError, OSError) as exc:
                        self.message = str(exc)
                if not self.running:
                    break
                keys = pygame.key.get_pressed()
                if self.engine.manual_mode:
                    focused = self.mission_panel.focus is not None
                    self.engine.manual_command = Velocity() if focused or not pygame.key.get_focused() else Velocity(
                        (keys[pygame.K_UP] - keys[pygame.K_DOWN]) * 0.12,
                        (keys[pygame.K_LEFT] - keys[pygame.K_RIGHT]) * 1.4,
                    )
                self.engine.advance(elapsed)
                self.draw()
        finally:
            self.close()


    def close(self):
        pygame.quit()
