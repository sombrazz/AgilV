"""Formulário de missão com campos rotulados e progresso do controlador."""
import pygame

from perception.observations import COLORS, SHAPES
from robotics.frames import operator_to_metric, metric_to_operator
from visualization.theme import COLOR_LABELS, SHAPE_LABELS


class MissionForm:
    def required_height(self, width):
        return 654 if width<900 else 362

    def update_preview(self):
        try:
            self.dashboard.renderer.preview_destination = (
                operator_to_metric(*self.destination()) if self.engine.mode!="classic" else None)
        except ValueError:
            self.dashboard.renderer.preview_destination = None

    def draw(self):
        # Local import avoids a cycle between presentation modules.
        from visualization.workbench import STATES, REASONS
        d,e,r = self.dashboard,self.engine,self.dashboard.mission_rect
        t = d.theme
        self.widgets = []
        d.card(r,"Missão de entrega","Encontre um objeto pela câmera e leve-o até uma célula de destino.")
        narrow = r.w<900
        cw = r.w-40 if narrow else (r.w-64)//2
        x,y = r.x+20,r.y+82
        d.text("01  OBJETO-ALVO",x,y,t.muted,d.micro)
        half = (cw-12)//2
        self.button(pygame.Rect(x,y+25,half,38),"Cor: "+COLOR_LABELS[COLORS[self.color_index]],("color",None))
        self.button(pygame.Rect(x+half+12,y+25,half,38),SHAPE_LABELS[SHAPES[self.shape_index]],("shape",None))
        y += 84
        d.text("02  DESTINO · CÉLULAS DE 15 CM",x,y,t.muted,d.micro)
        for i,axis in enumerate(("x","y")):
            bx = x+i*(half+12)
            d.text(axis.upper(),bx,y+28,t.muted,d.small)
            self.button(pygame.Rect(bx+24,y+22,half-24,38),self.values[axis]+(" |" if self.focus==axis else ""),
                        ("input",axis),self.focus==axis)
        d.fit_text("Digite X/Y ou clique em uma célula livre no mapa abaixo.",
                   pygame.Rect(x,y+68,cw,22),t.muted,d.micro)
        self.button(pygame.Rect(x,y+101,half,38),"Iniciar missão · G",("start",None),True)
        self.button(pygame.Rect(x+half+12,y+101,half,38),"Cancelar e parar · U",("cancel",None))
        x2,y2 = (x,r.y+376) if narrow else (r.x+cw+44,r.y+82)
        mission = e.robot.mission
        d.text("03  ACOMPANHAMENTO",x2,y2,t.muted,d.micro)
        d.text(STATES.get(mission.state.value,mission.state.value),x2,y2+26,font=d.heading)
        reason = REASONS.get(mission.reason.split(":")[0],mission.reason)
        d.wrapped(reason,x2,y2+56,cw,t.muted)
        stages = ["Buscar","Planejar","Aproximar","Empurrar","Verificar"]
        phase = {"SEARCHING_OBJECT":0,"EXPLORING":0,"OBJECT_DETECTED":1,"CHECKING_DESTINATION":1,
                 "PLANNING_PUSHES":1,"REPLANNING":1,"APPROACHING_OBJECT":2,"ALIGNING_FOR_PUSH":2,
                 "EXECUTING_PUSH":3,"REPOSITIONING":2,"VERIFYING_OBJECT_POSITION":4,
                 "MISSION_COMPLETED":5}.get(mission.state.value,-1)
        sy = y2+119
        for i,label in enumerate(stages):
            sx = x2+i*cw//5
            pygame.draw.rect(d.surface,t.text if i<=phase else t.border,(sx,sy,cw//5-6,3),border_radius=1)
            d.fit_text(label,pygame.Rect(sx,sy+12,cw//5-6,20),t.text if i==phase else t.muted,d.micro)
        target = mission.target
        confidence = f"{target.confidence:.0%}" if target else "—"
        block = str(metric_to_operator(*target.estimated_position)) if target else "não observado"
        details = [f"Objetos observados: {len(e.robot.objects.objects)}  ·  Confiança: {confidence}",
                   f"Bloco: {block}  ·  Empurrões confirmados: {mission.pushes_done}",
                   f"Plano: {min(mission.action_index,len(mission.actions))}/{len(mission.actions)}  ·  Replanejamentos: {mission.replans}"]
        for i,line in enumerate(details):
            d.fit_text(line,pygame.Rect(x2,sy+50+i*24,cw,22),t.muted,d.small)
        self.update_preview()
