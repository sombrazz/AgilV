"use client";
import { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import Home from "./Home";
import { Robot } from "./Robot";
import type { Lang } from "./simulation";
const Dashboard = dynamic(() => import("./Dashboard"));

export type Route =
  | "home"
  | "tecnologia"
  | "demo"
  | "docs"
  | "sobre"
  | "dashboard"
  | "setup";

const labels = {
  pt: {
    tecnologia: "Tecnologia",
    demo: "Simulação",
    docs: "Documentação",
    sobre: "Projeto",
    dashboard: "Painel",
    setup: "Setup do Pi",
    nav: "Navegação principal",
    skip: "Pular navegação",
    menu: "Abrir menu",
    close: "Fechar menu",
    lang: "Switch to English",
    footerTag: "Robótica experimental",
    footerMeta: "Protótipo conceitual · 2026",
    footerNav: "Navegação do rodapé",
    project: "O projeto",
    engineering: "Engenharia",
    docsTag: "AgilV / Docs",
    docsTitle: "Manual de bordo.",
    docsIntro:
      "Hardware, percepção, missão e operação do protótipo. O que está implementado, o que é simulado e o que segue em validação.",
    techTitle: "Por dentro do AgilV.",
    techLede:
      "Duas esteiras, três ultrassons e uma origem. O restante do mapa é construído em movimento.",
    projectTitle: "Robótica em campo.",
    projectLede:
      "O AgilV é um projeto educacional de robótica móvel. A equipe reúne tração por esteiras, sensores de baixo custo e um Raspberry Pi 4 para investigar como um veículo encontra e transporta um bloco.",
    projectBody:
      "A arena virtual permite repetir a missão e observar cada decisão. No protótipo físico, a condução manual e a coleta assistida permitem validar cada componente em bancada. O site não é o firmware: ele apresenta, documenta e simula o que a equipe está construindo.",
    inspect: "Inspeção 3D",
    inspectNote: "Modelo conceitual · arraste para girar",
    docsLink: "Abrir documentação",
    dashboardTag: "Estação de operação",
  },
  en: {
    tecnologia: "Technology",
    demo: "Simulation",
    docs: "Documentation",
    sobre: "Project",
    dashboard: "Dashboard",
    setup: "Pi setup",
    nav: "Main navigation",
    skip: "Skip navigation",
    menu: "Open menu",
    close: "Close menu",
    lang: "Mudar para português",
    footerTag: "Experimental robotics",
    footerMeta: "Conceptual prototype · 2026",
    footerNav: "Footer navigation",
    project: "The project",
    engineering: "Engineering",
    docsTag: "AgilV / Docs",
    docsTitle: "Ship's manual.",
    docsIntro:
      "Hardware, perception, mission and operation of the prototype. What is implemented, what is simulated and what remains under validation.",
    techTitle: "Inside AgilV.",
    techLede:
      "Two tracks, three sonars and an origin. The rest of the map is built in motion.",
    projectTitle: "Robotics in practice.",
    projectLede:
      "AgilV is an educational mobile robotics project. The team combines tracked drive, low-cost sensors and a Raspberry Pi 4 to explore how a vehicle can find and carry a block.",
    projectBody:
      "The virtual arena lets the team repeat missions and observe each decision. On the physical prototype, manual driving and assisted pickup enable bench validation. This site is not the firmware: it presents, documents and simulates what the team is building.",
    inspect: "3D inspection",
    inspectNote: "Conceptual model · drag to rotate",
    docsLink: "Open documentation",
    dashboardTag: "Operator station",
  },
} as const;

const techChapters = [
  {
    num: "01",
    pt: {
      tag: "Hardware",
      title: "Duas esteiras. Uma garra.",
      body: "Dois motores DC movem as esteiras através da ponte L298N. Dois servos abrem e fecham a garra com posições calibradas.",
      stats: [
        ["02", "motores TT"],
        ["02", "servos"],
      ],
    },
    en: {
      tag: "Hardware",
      title: "Two tracks. One claw.",
      body: "Two DC motors drive the tracks through the L298N bridge. Two servos open and close the claw at calibrated positions.",
      stats: [
        ["02", "TT motors"],
        ["02", "servos"],
      ],
    },
  },
  {
    num: "02",
    pt: {
      tag: "Percepção",
      title: "Três leituras do espaço.",
      body: "O ultrassom dianteiro fica dentro da garra; os laterais medem folgas. Encoders contam o deslocamento e a IMU acompanha o giro.",
      stats: [
        ["03", "ultrassons"],
        ["01", "encoder"],
      ],
    },
    en: {
      tag: "Perception",
      title: "Three readings of space.",
      body: "The front sonar sits inside the claw; the side units measure clearance. Encoders count travel and the IMU tracks rotation.",
      stats: [
        ["03", "sonars"],
        ["01", "encoder"],
      ],
    },
  },
  {
    num: "03",
    pt: {
      tag: "Navegação",
      title: "Uma origem. Nenhum mapa.",
      body: "A posição nasce em (0,0). A grade de 15 cm cresce com as leituras e sustenta a escolha do próximo caminho enquanto o robô explora.",
      stats: [
        ["0,0", "origem"],
        ["15 cm", "por célula"],
      ],
    },
    en: {
      tag: "Navigation",
      title: "One origin. No map.",
      body: "Position begins at (0,0). The 15 cm grid grows with each reading and supports the next path choice as the robot explores.",
      stats: [
        ["0,0", "origin"],
        ["15 cm", "per cell"],
      ],
    },
  },
  {
    num: "04",
    pt: {
      tag: "Visão e missão",
      title: "Procurar, encontrar, entregar.",
      body: "O projeto de visão usa pesos locais para reconhecer o bloco. O modo Assistido entrega no tabuleiro conhecido. O modo Missão explora e mapeia uma área desconhecida.",
      stats: [
        ["Local", "inferência"],
        ["Simulador", "missão"],
      ],
    },
    en: {
      tag: "Vision and mission",
      title: "Seek, find, deliver.",
      body: "The vision project uses local weights to recognise the block. Assisted mode delivers on the known board. Mission mode explores and maps an unknown area.",
      stats: [
        ["Local", "inference"],
        ["Simulator", "mission"],
      ],
    },
  },
];

const projectFacts = [
  { pt: ["Base", "Raspberry Pi 4"], en: ["Base", "Raspberry Pi 4"] },
  { pt: ["Tração", "02 esteiras"], en: ["Drive", "02 tracks"] },
  {
    pt: ["Sensores", "Ultrassom · IMU · Encoder"],
    en: ["Sensors", "Sonar · IMU · Encoder"],
  },
  { pt: ["Visão", "Inferência local"], en: ["Vision", "Local inference"] },
  {
    pt: ["Interface", "Site + simulador"],
    en: ["Interface", "Site + simulator"],
  },
  {
    pt: ["Status", "Protótipo em validação"],
    en: ["Status", "Prototype under validation"],
  },
];

export default function Site({
  route,
  docs,
}: {
  route: Route;
  docs?: React.ReactNode;
}) {
  const [lang, setLang] = useState<Lang>("pt"),
    [menu, setMenu] = useState(false),
    [solid, setSolid] = useState(route !== "home");
  const en = lang === "en",
    l = labels[lang],
    tr = (pt: string, eng: string) => (en ? eng : pt);

  useEffect(() => {
    try {
      if (localStorage.getItem("agilv.lang") === "en") setLang("en");
    } catch {}
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang === "pt" ? "pt-BR" : "en";
  }, [lang]);
  useEffect(() => {
    if (route !== "home") {
      setSolid(true);
      return;
    }
    const onScroll = () => setSolid(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [route]);
  useEffect(() => {
    if (!menu) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenu(false);
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previous;
      window.removeEventListener("keydown", onKey);
    };
  }, [menu]);

  const swapLang = () => {
    const next = en ? "pt" : "en";
    setLang(next);
    try {
      localStorage.setItem("agilv.lang", next);
    } catch {}
  };
  const navItems = [
    { href: "/tecnologia/", label: l.tecnologia, key: "tecnologia" },
    { href: "/demo/", label: l.demo, key: "demo" },
    { href: "/docs/", label: l.docs, key: "docs" },
    { href: "/sobre/", label: l.sobre, key: "sobre" },
  ];
  const brand = (
    <>
      <i aria-hidden="true">
        <b />
        <b />
        <b />
      </i>
      Agil<span>V</span>
    </>
  );

  return (
    <div className={"site route-" + route + (menu ? " menu-is-open" : "")}>
      <a className="skip" href="#content">
        {l.skip}
      </a>
      <div className="grain" aria-hidden="true" />
      <header className={"navWrap" + (solid ? " isSolid" : "")}>
        <nav className="nav" aria-label={l.nav}>
          <a className="brand" href="/" aria-label="AgilV — home">
            {brand}
          </a>
          <div className="navLinks">
            {navItems.map((item) => (
              <a
                key={item.key}
                href={item.href}
                aria-current={route === item.key ? "page" : undefined}
              >
                {item.label}
              </a>
            ))}
          </div>
          <div className="navTools">
            <button
              className="language"
              aria-label={l.lang}
              onClick={swapLang}
            >
              <span className={en ? "" : "on"}>PT</span>
              <i aria-hidden="true">/</i>
              <span className={en ? "on" : ""}>EN</span>
            </button>
            <a className="navPanel" href={route === "dashboard" ? "/setup/" : "/dashboard/"}>
              {route === "dashboard" ? l.setup : l.dashboard}
              <span aria-hidden="true">↗</span>
            </a>
            <button
              className="hamburger"
              aria-expanded={menu}
              aria-label={menu ? l.close : l.menu}
              onClick={() => setMenu(!menu)}
            >
              <span />
              <span />
            </button>
          </div>
        </nav>
      </header>
      {menu && (
        <div className="mobileMenu">
          <nav className="mobileLinks" aria-label={l.nav}>
            {navItems.map((item, index) => (
              <a
                key={item.key}
                href={item.href}
                aria-current={route === item.key ? "page" : undefined}
              >
                <span>0{index + 1}</span>
                {item.label}
              </a>
            ))}
            <a href="/dashboard/">
              <span>05</span>
              {l.dashboard}
            </a>
            <a href="/setup/">
              <span>06</span>
              {l.setup}
            </a>
          </nav>
          <div className="mobileFoot">
            <button className="language" onClick={swapLang} aria-label={l.lang}>
              <span className={en ? "" : "on"}>PT</span>
              <i aria-hidden="true">/</i>
              <span className={en ? "on" : ""}>EN</span>
            </button>
            <p>{l.footerMeta}</p>
          </div>
        </div>
      )}
      <div id="content" />
      {route === "home" ? (
        <Home lang={lang} />
      ) : (
        <div className="innerPage">
          {route === "dashboard" || route === "demo" ? (
            <Dashboard lang={lang} demo={route === "demo"} />
          ) : route === "tecnologia" ? (
            <main className="pageWidth article">
              <header className="articleHead">
                <p className="eyebrow">
                  <i aria-hidden="true" /> {l.engineering} · 01—04
                </p>
                <h1>
                  {tr("Por dentro", "Inside")}
                  <br />
                  <em>{tr("do AgilV.", "AgilV.")}</em>
                </h1>
                <p className="lede">{l.techLede}</p>
              </header>
              <div className="techLayout">
                <div className="techVisual">
                  <Robot inspection lang={lang} />
                  <p className="visualCaption">
                    <span>{l.inspect}</span>
                    {l.inspectNote}
                  </p>
                </div>
                <div className="techChapters">
                  {techChapters.map((chapter) => {
                    const c = chapter[lang];
                    return (
                      <section key={chapter.num}>
                        <span className="chapterNum">{chapter.num}</span>
                        <div>
                          <p className="chapterTag">{c.tag}</p>
                          <h2>{c.title}</h2>
                          <p className="chapterBody">{c.body}</p>
                          <dl className="chapterStats">
                            {c.stats.map(([value, label]) => (
                              <div key={label}>
                                <dt>{label}</dt>
                                <dd>{value}</dd>
                              </div>
                            ))}
                          </dl>
                        </div>
                      </section>
                    );
                  })}
                </div>
              </div>
            </main>
          ) : route === "docs" ? (
            <main className="pageWidth article">
              <header className="articleHead">
                <p className="eyebrow">
                  <i aria-hidden="true" /> {l.docsTag}
                </p>
                <h1>
                  {tr("Manual", "Ship's")}
                  <br />
                  <em>{tr("de bordo.", "manual.")}</em>
                </h1>
                <p className="lede">{l.docsIntro}</p>
              </header>
              <div className="docs" data-lang={lang}>
                {docs}
              </div>
            </main>
          ) : (
            <main className="pageWidth article project">
              <header className="articleHead">
                <p className="eyebrow">
                  <i aria-hidden="true" /> {l.project} · AgilV
                </p>
                <h1>
                  {tr("Robótica", "Robotics")}
                  <br />
                  <em>{tr("em campo.", "in practice.")}</em>
                </h1>
              </header>
              <div className="projectBody">
                <div className="projectMark">
                  Agil<span>V</span>
                  <p>{l.footerMeta}</p>
                </div>
                <div className="projectText">
                  <p className="lede">{l.projectLede}</p>
                  <p>{l.projectBody}</p>
                  <dl className="projectFacts">
                    {projectFacts.map((fact) => {
                      const [label, value] = fact[lang];
                      return (
                        <div key={label}>
                          <dt>{label}</dt>
                          <dd>{value}</dd>
                        </div>
                      );
                    })}
                  </dl>
                  <a className="textLink" href="/docs/">
                    {l.docsLink}
                  </a>
                </div>
              </div>
            </main>
          )}
        </div>
      )}
      <footer className="siteFooter">
        <div className="pageWidth">
          <div className="footTop">
            <a className="footMark" href="/">
              Agil<span>V</span>
            </a>
            <p>
              {l.footerTag}
              <br />
              <span>{l.footerMeta}</span>
            </p>
          </div>
          <div className="footBottom">
            <span>© 2026 AgilV</span>
            <nav aria-label={l.footerNav}>
              {navItems.map((item) => (
                <a key={item.key} href={item.href}>
                  {item.label}
                </a>
              ))}
              <a href="/dashboard/">{l.dashboard}</a>
              <a href="/setup/">{l.setup}</a>
            </nav>
            <button className="footLang" onClick={swapLang} aria-label={l.lang}>
              PT<span>/</span>EN
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}
