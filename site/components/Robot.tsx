"use client";
import Script from "next/script";
import { useEffect, useRef, useState } from "react";
import type { Lang } from "./simulation";
type Model = {
  progress(n: number): void;
  explode(n: number): void;
  destroy(): void;
};
export type RobotHandle = { progress(n: number): void };
declare global {
  interface Window {
    AgilvModel?: { mount(el: HTMLElement): Model };
    THREE?: typeof import("three");
  }
}

export function Robot({
  inspection = false,
  lang,
  handle,
  className = "",
  onReady,
}: {
  inspection?: boolean;
  lang: Lang;
  handle?: React.RefObject<RobotHandle | null>;
  className?: string;
  onReady?: () => void;
}) {
  const el = useRef<HTMLDivElement>(null),
    model = useRef<Model | null>(null),
    readyCallback = useRef(onReady);
  readyCallback.current = onReady;
  const [ready, setReady] = useState(false),
    [expanded, setExpanded] = useState(false);
  useEffect(() => {
    if (!ready || !el.current) return;
    let active = true,
      clean: (() => void) | undefined;
    async function start() {
      try {
        window.THREE = await import("three");
      } catch {}
      if (!active || !window.AgilvModel || !el.current) return;
      const m = window.AgilvModel.mount(el.current);
      model.current = m;
      if (handle) handle.current = { progress: (n) => m.progress(n) };
      readyCallback.current?.();
      const controlled = !!handle || inspection;
      const reduce = window.matchMedia(
        "(prefers-reduced-motion: reduce)",
      ).matches;
      const update = () => {
        if (!reduce && !controlled)
          m.progress(Math.min(1, window.scrollY / window.innerHeight));
      };
      update();
      if (!controlled) window.addEventListener("scroll", update, { passive: true });
      clean = () => {
        window.removeEventListener("scroll", update);
        m.destroy();
        model.current = null;
        if (handle) handle.current = null;
      };
    }
    void start();
    return () => {
      active = false;
      clean?.();
    };
  }, [ready, inspection, handle]);
  const en = lang === "en";
  return (
    <div
      className={"studio" + (inspection ? " inspect" : "") + (className ? " " + className : "")}
    >
      <Script
        src="/modelo.js"
        strategy="afterInteractive"
        onReady={() => setReady(true)}
      />
      <div className="floor" />
      <div className="modelMount" ref={el} />
      {inspection && (
        <button
          className="explode"
          aria-pressed={expanded}
          onClick={() => {
            model.current?.explode(expanded ? 0 : 1);
            setExpanded(!expanded);
          }}
        >
          {expanded
            ? en
              ? "Assemble"
              : "Montar"
            : en
              ? "Exploded view"
              : "Vista explodida"}
        </button>
      )}
      <div className="rotateHint">
        <span aria-hidden="true">⟳</span>{" "}
        {en ? "Drag to rotate" : "Arraste para girar"}
      </div>
    </div>
  );
}
