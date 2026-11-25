"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { Robot, type RobotHandle } from "./Robot";
import type { Lang } from "./simulation";

type Chapter = {
  num: string;
  tag: string;
  title: [string, string];
  body: string;
  stats: [string, string][];
};
type Copy = {
  eyebrow: string;
  title: [string, string];
  cta: string;
  cue: string;
  sideLeft: string;
  sideRight: string;
  hudCamera: string;
  hudChapter: string;
  hudIntro: string;
  loading: string;
  chapters: Chapter[];
  band: string[];
  finaleTag: string;
  finaleTitle: [string, string];
  finaleBody: string;
  finaleCta: string;
  finaleLink: string;
  states: string;
  model: string;
};

const copy: Record<Lang, Copy> = {
  pt: {
    eyebrow: "AgilV · Plataforma autônoma",
    title: ["Autonomia", "em movimento."],
    cta: "Acompanhar a missão",
    cue: "Role para inspecionar",
    sideLeft: "Robótica experimental\nProtótipo conceitual · 2026",
    sideRight: "Exploração · Mapeamento\nVisão · Coleta",
    hudCamera: "Câmera",
    hudChapter: "Capítulo",
    hudIntro: "Introdução",
    loading: "Preparando a vista",
    model: "AgilV · modelo conceitual",
    chapters: [
      {
        num: "01",
        tag: "Percepção",
        title: ["Três sensores.", "O espaço em volta."],
        body: "Ultrassons leem a distância à frente e nas laterais. Cada leitura alimenta o mapa que o robô constrói.",
        stats: [
          ["03", "ultrassons"],
          ["15 cm", "por célula"],
          ["01", "garra"],
        ],
      },
      {
        num: "02",
        tag: "Navegação",
        title: ["O mapa nasce", "do movimento."],
        body: "A origem é o único ponto conhecido. Daí em diante, cada célula descoberta abre o próximo caminho.",
        stats: [
          ["0,0", "origem local"],
          ["02", "esteiras"],
          ["15 cm", "grade"],
        ],
      },
      {
        num: "03",
        tag: "Visão",
        title: ["O alvo", "entra em foco."],
        body: "A câmera procura o bloco enquanto o simulador demonstra a missão. A inferência é local, sem depender da nuvem.",
        stats: [
          ["Local", "inferência"],
          ["Simulador", "missão"],
          ["01", "alvo"],
        ],
      },
    ],
    band: ["Explorar", "Mapear", "Encontrar", "Entregar"],
    finaleTag: "Simulação",
    finaleTitle: ["A missão", "começa na origem."],
    finaleBody:
      "Acompanhe o AGV enquanto ele descobre passagens e desenha o mapa da arena virtual a partir das leituras de seus sensores.",
    finaleCta: "Abrir simulação",
    finaleLink: "Conhecer a engenharia",
    states: "Medir → Mapear → Percorrer",
  },
  en: {
    eyebrow: "AgilV · Autonomous platform",
    title: ["Autonomy", "in motion."],
    cta: "Follow the mission",
    cue: "Scroll to inspect",
    sideLeft: "Experimental robotics\nConceptual prototype · 2026",
    sideRight: "Exploration · Mapping\nVision · Pickup",
    hudCamera: "Camera",
    hudChapter: "Chapter",
    hudIntro: "Introduction",
    loading: "Preparing the view",
    model: "AgilV · conceptual model",
    chapters: [
      {
        num: "01",
        tag: "Perception",
        title: ["Three sensors.", "The space around."],
        body: "Ultrasonic sensors read the distance ahead and to the sides. Every reading feeds the map the robot builds.",
        stats: [
          ["03", "sonars"],
          ["15 cm", "per cell"],
          ["01", "claw"],
        ],
      },
      {
        num: "02",
        tag: "Navigation",
        title: ["The map begins", "with movement."],
        body: "The origin is the only known point. From there, every discovered cell opens the next path.",
        stats: [
          ["0,0", "local origin"],
          ["02", "tracks"],
          ["15 cm", "grid"],
        ],
      },
      {
        num: "03",
        tag: "Vision",
        title: ["The target", "comes into focus."],
        body: "The camera looks for the block while the simulator plays out the mission. Inference runs locally, without the cloud.",
        stats: [
          ["Local", "inference"],
          ["Simulator", "mission"],
          ["01", "target"],
        ],
      },
    ],
    band: ["Explore", "Map", "Find", "Deliver"],
    finaleTag: "Simulation",
    finaleTitle: ["The mission", "starts at origin."],
    finaleBody:
      "Follow the AGV as it discovers passages and maps the virtual arena from its sensor readings.",
    finaleCta: "Open simulation",
    finaleLink: "See the engineering",
    states: "Measure → Map → Navigate",
  },
};

export default function Home({ lang }: { lang: Lang }) {
  const t = copy[lang];
  const home = useRef<HTMLDivElement>(null);
  const robot = useRef<RobotHandle | null>(null);
  const hud = useRef<HTMLDivElement>(null);
  const hudAngle = useRef<HTMLElement>(null);
  const hudView = useRef<HTMLElement>(null);
  const rail = useRef<HTMLDivElement>(null);
  const mounted = useRef(true);
  const [loaded, setLoaded] = useState(false);

  const handleReady = useCallback(() => {
    window.setTimeout(() => {
      if (mounted.current) setLoaded(true);
    }, 850);
  }, []);

  useEffect(() => {
    mounted.current = true;
    const fallback = window.setTimeout(() => setLoaded(true), 2800);
    return () => {
      mounted.current = false;
      window.clearTimeout(fallback);
    };
  }, []);

  useEffect(() => {
    if (!loaded || !home.current) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const context = gsap.context(() => {
      gsap.fromTo(
        ".heroCopy > *",
        { y: 26, autoAlpha: 0 },
        {
          y: 0,
          autoAlpha: 1,
          duration: 1.1,
          stagger: 0.1,
          ease: "power3.out",
          delay: 0.1,
        },
      );
      gsap.fromTo(
        ".heroSide, .cue",
        { autoAlpha: 0 },
        { autoAlpha: 1, duration: 1.2, delay: 0.4 },
      );
      gsap.fromTo(
        ".heroBottom > .cta",
        { y: 18, autoAlpha: 0 },
        { y: 0, autoAlpha: 1, duration: 1, delay: 0.3, ease: "power3.out" },
      );
    }, home);
    return () => context.revert();
  }, [loaded]);

  useEffect(() => {
    if (!home.current) return;
    gsap.registerPlugin(ScrollTrigger);
    const context = gsap.context(() => {
      const media = gsap.matchMedia();
      media.add("(prefers-reduced-motion: no-preference)", () => {
        const setAngle = (progress: number) => {
          if (!hudAngle.current) return;
          const degrees = Math.round(progress * 72);
          const height = Math.round(progress * 12);
          hudAngle.current.textContent = `${String(degrees).padStart(
            3,
            "0",
          )}° / ${String(height).padStart(2, "0")}°`;
        };
        const progressTrigger = ScrollTrigger.create({
          trigger: home.current,
          start: "top top",
          end: "bottom bottom",
          onUpdate: (self) => {
            robot.current?.progress(Math.min(1, self.progress * 1.35));
            setAngle(self.progress);
          },
          onRefresh: (self) => {
            robot.current?.progress(Math.min(1, self.progress * 1.35));
            setAngle(self.progress);
          },
        });

        gsap.utils.toArray<HTMLElement>(".rise").forEach((element) => {
          gsap.fromTo(
            element,
            { y: 28, autoAlpha: 0 },
            {
              y: 0,
              autoAlpha: 1,
              duration: 0.95,
              ease: "power3.out",
              scrollTrigger: {
                trigger: element,
                start: "top 90%",
                once: true,
              },
            },
          );
        });

        gsap.fromTo(
          ".bandText",
          { xPercent: 3 },
          {
            xPercent: -26,
            ease: "none",
            scrollTrigger: {
              trigger: ".band",
              start: "top bottom",
              end: "bottom top",
              scrub: true,
            },
          },
        );

        const sections = gsap.utils.toArray<HTMLElement>(".capSection");
        sections.forEach((section, index) => {
          const direction = section.classList.contains("right") ? -1 : 1;
          ScrollTrigger.create({
            trigger: section,
            start: "top 58%",
            end: "bottom 42%",
            onToggle: (self) => {
              if (!self.isActive) return;
              gsap.to(".homeRobot", {
                x: `${(window.innerWidth <= 860 ? 2 : 4.5) * direction}vw`,
                duration: 1.3,
                ease: "power3.out",
                overwrite: "auto",
              });
              if (hudView.current)
                hudView.current.textContent = `${t.chapters[index].num} · ${
                  t.chapters[index].tag
                }`;
              rail.current
                ?.querySelectorAll("i")
                .forEach((dash, i) =>
                  dash.classList.toggle("a", i === index + 1),
                );
            },
          });
        });

        ScrollTrigger.create({
          trigger: ".finale",
          start: "top 65%",
          onEnter: () => {
            gsap.to(".homeRobot", {
              x: 0,
              duration: 1.4,
              ease: "power3.out",
              overwrite: "auto",
            });
            if (hudView.current)
              hudView.current.textContent = `04 · ${t.finaleTag}`;
            rail.current
              ?.querySelectorAll("i")
              .forEach((dash, i) => dash.classList.toggle("a", i === 4));
          },
        });

        ScrollTrigger.create({
          trigger: ".hero",
          start: "bottom 62%",
          onEnter: () => hud.current?.classList.add("show"),
          onLeaveBack: () => {
            hud.current?.classList.remove("show");
            if (hudView.current)
              hudView.current.textContent = `00 · ${t.hudIntro}`;
            rail.current
              ?.querySelectorAll("i")
              .forEach((dash, i) => dash.classList.toggle("a", i === 0));
            gsap.to(".homeRobot", {
              x: 0,
              duration: 1.2,
              ease: "power3.out",
              overwrite: "auto",
            });
          },
        });

        return () => {
          progressTrigger.kill();
        };
      });
    }, home);
    return () => context.revert();
  }, [t]);

  const loader = (
    <div
      className={"homeLoader" + (loaded ? " done" : "")}
      aria-hidden="true"
    >
      <div className="loaderLine">
        <i />
      </div>
      <span>{t.loading}</span>
    </div>
  );

  return (
    <div className={"home" + (loaded ? " loaded" : "")} ref={home}>
      {loader}
      <div className="homeStage">
        <div className="homeRobot">
          <Robot
            lang={lang}
            handle={robot}
            className="homeRobotStudio"
            onReady={handleReady}
          />
        </div>
      </div>
      <div className="homeHud" ref={hud} aria-hidden="true">
        <div>
          {t.hudCamera} <b ref={hudAngle}>000° / 00°</b>
        </div>
        <div>
          {t.hudChapter} <b ref={hudView}>00 · {t.hudIntro}</b>
        </div>
      </div>
      <div className="homeRail" ref={rail} aria-hidden="true">
        {Array.from({ length: 5 }, (_, i) => (
          <i key={i} className={i === 0 ? "a" : undefined} />
        ))}
      </div>
      <main className="homeMain">
        <section className="hero">
          <p className="heroSide left">
            {t.sideLeft.split("\n").map((line) => (
              <span key={line}>{line}</span>
            ))}
          </p>
          <p className="heroSide right">
            {t.sideRight.split("\n").map((line) => (
              <span key={line}>{line}</span>
            ))}
          </p>
          <div className="heroBottom">
            <div className="heroCopy">
              <p className="eyebrow">
                <i aria-hidden="true" /> {t.eyebrow}
              </p>
              <h1>
                {t.title[0]} <em>{t.title[1]}</em>
              </h1>
            </div>
            <a className="cta" href="/demo/">
              {t.cta}
              <span aria-hidden="true">↗</span>
            </a>
          </div>
          <div className="cue">
            {t.cue}
            <i aria-hidden="true" />
          </div>
        </section>

        {t.chapters.map((chapter, index) => (
          <section
            key={chapter.num}
            className={"capSection" + (index % 2 ? " right" : "")}
            id={
              ["percepcao", "navegacao", "visao"][index] ??
              `capitulo-${index}`
            }
          >
            <article className="capCard">
              <p className="capK rise">
                {chapter.num} / 03 · {chapter.tag}
              </p>
              <h2 className="rise">
                {chapter.title[0]}
                <br />
                <em>{chapter.title[1]}</em>
              </h2>
              <p className="capBody rise">{chapter.body}</p>
              <dl className="capStats rise">
                {chapter.stats.map(([value, label]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            </article>
          </section>
        ))}

        <div className="band" aria-hidden="true">
          <div className="bandText">
            {[...t.band, ...t.band, ...t.band].map((word, index) => (
              <span key={word + index} className={index === 1 ? "accent" : ""}>
                {word}
                <b>·</b>
              </span>
            ))}
          </div>
        </div>

        <section className="finale">
          <div className="pageWidth finaleInner">
            <p className="eyebrow rise">
              <i aria-hidden="true" /> {t.finaleTag}
            </p>
            <h2 className="rise">
              {t.finaleTitle[0]}
              <br />
              <em>{t.finaleTitle[1]}</em>
            </h2>
            <div className="finaleRow rise">
              <p>{t.finaleBody}</p>
              <a className="cta" href="/demo/">
                {t.finaleCta}
                <span aria-hidden="true">↗</span>
              </a>
            </div>
            <div className="finaleMeta rise">
              <span>{t.states}</span>
              <a className="textLink" href="/tecnologia/">
                {t.finaleLink}
              </a>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
