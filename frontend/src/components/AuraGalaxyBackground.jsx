import { useEffect, useRef, useState } from "react";

import { AURA_GALAXY_FRAGMENT_SHADER, AURA_GALAXY_VERTEX_SHADER } from "../shaders/auraGalaxyShader.js";
import { selectGalaxyQualityProfile } from "../utils/galaxyQuality.js";

function getQualityProfile({ reducedMotion }) {
  return selectGalaxyQualityProfile({
    deviceMemory: window.navigator.deviceMemory || 8,
    devicePixelRatio: window.devicePixelRatio || 1,
    hardwareConcurrency: window.navigator.hardwareConcurrency || 8,
    height: window.innerHeight,
    reducedMotion,
    saveData: window.navigator.connection?.saveData === true,
    smallScreen: window.matchMedia("(max-width: 767px)").matches,
    width: window.innerWidth,
  });
}

function AuraGalaxyBackground() {
  const rootRef = useRef(null);
  const canvasHostRef = useRef(null);
  const [rendererVersion, setRendererVersion] = useState(0);

  useEffect(() => {
    const root = rootRef.current;
    const canvasHost = canvasHostRef.current;
    if (!root || !canvasHost) return undefined;

    const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let disposed = false;
    let animationFrame = 0;
    let resizeFrame = 0;
    let lastFrameTime = 0;
    let renderer;
    let gl;
    let program;
    let mesh;
    let canvas;
    let handleContextLost;
    let handleContextRestored;
    let profile = getQualityProfile({ reducedMotion: reducedMotionQuery.matches });

    const stopAnimation = () => {
      if (animationFrame) {
        window.cancelAnimationFrame(animationFrame);
        animationFrame = 0;
      }
    };

    const hideWebGL = () => {
      root.classList.remove("is-webgl-ready");
      root.dataset.galaxyRenderer = "css";
    };

    const resize = () => {
      if (!renderer || !program) return;

      profile = getQualityProfile({ reducedMotion: reducedMotionQuery.matches });
      renderer.dpr = profile.dpr;
      renderer.setSize(window.innerWidth, window.innerHeight);
      program.uniforms.uResolution.value.set(window.innerWidth, window.innerHeight);
      program.uniforms.uQuality.value = profile.quality;
      root.dataset.galaxyDpr = profile.dpr.toFixed(2);
      root.dataset.galaxyFps = String(profile.fps);
      root.dataset.galaxyRenderPixels = String(
        Math.round(window.innerWidth * window.innerHeight * profile.dpr * profile.dpr),
      );
    };

    const scheduleResize = () => {
      if (resizeFrame) return;
      resizeFrame = window.requestAnimationFrame(() => {
        resizeFrame = 0;
        resize();
      });
    };

    const renderFrame = (now) => {
      if (disposed || !renderer || !program || !mesh || document.hidden) {
        animationFrame = 0;
        return;
      }

      const frameInterval = profile.fps > 0 ? 1000 / profile.fps : Infinity;
      if (now - lastFrameTime >= frameInterval) {
        const deltaSeconds = Math.min((now - lastFrameTime) / 1000, 0.05);
        lastFrameTime = now;

        program.uniforms.uTime.value += deltaSeconds;
        renderer.render({ scene: mesh });
      }

      animationFrame = window.requestAnimationFrame(renderFrame);
    };

    const startAnimation = () => {
      if (animationFrame || profile.fps === 0 || document.hidden) return;
      lastFrameTime = window.performance.now();
      animationFrame = window.requestAnimationFrame(renderFrame);
    };

    const handleVisibilityChange = () => {
      if (document.hidden) stopAnimation();
      else startAnimation();
    };

    const restartRenderer = () => setRendererVersion((version) => version + 1);

    const initialize = async () => {
      if (reducedMotionQuery.matches) {
        hideWebGL();
        return;
      }

      try {
        const { Mesh, Program, Renderer, Triangle, Vec2 } = await import("ogl");
        if (disposed) return;

        renderer = new Renderer({
          alpha: true,
          antialias: false,
          depth: false,
          dpr: profile.dpr,
          powerPreference: profile.lowPower ? "low-power" : "high-performance",
          premultipliedAlpha: false,
          stencil: false,
        });
        gl = renderer.gl;
        canvas = gl.canvas;
        canvas.className = "aura-galaxy__canvas";
        canvas.setAttribute("aria-hidden", "true");
        gl.clearColor(0, 0, 0, 0);

        const geometry = new Triangle(gl);
        program = new Program(gl, {
          cullFace: null,
          depthTest: false,
          depthWrite: false,
          fragment: AURA_GALAXY_FRAGMENT_SHADER,
          transparent: false,
          uniforms: {
            uQuality: { value: profile.quality },
            uResolution: { value: new Vec2(window.innerWidth, window.innerHeight) },
            uTime: { value: 0 },
          },
          vertex: AURA_GALAXY_VERTEX_SHADER,
        });
        if (!gl.getProgramParameter(program.program, gl.LINK_STATUS)) {
          throw new Error("No se pudo compilar el shader de Aura Galaxy.");
        }

        mesh = new Mesh(gl, { geometry, program });

        handleContextLost = (event) => {
          event.preventDefault();
          stopAnimation();
          hideWebGL();
        };
        handleContextRestored = restartRenderer;
        canvas.addEventListener("webglcontextlost", handleContextLost);
        canvas.addEventListener("webglcontextrestored", handleContextRestored, { once: true });
        canvasHost.replaceChildren(canvas);

        resize();
        renderer.render({ scene: mesh });

        window.requestAnimationFrame(() => {
          if (disposed) return;
          root.classList.add("is-webgl-ready");
          root.dataset.galaxyRenderer = "webgl";
        });

        startAnimation();
      } catch (error) {
        hideWebGL();
        if (import.meta.env.DEV) root.dataset.galaxyError = error instanceof Error ? error.name : "unknown";
      }
    };

    window.addEventListener("resize", scheduleResize, { passive: true });
    document.addEventListener("visibilitychange", handleVisibilityChange);
    reducedMotionQuery.addEventListener("change", restartRenderer);

    initialize();

    return () => {
      disposed = true;
      stopAnimation();
      window.removeEventListener("resize", scheduleResize);
      if (resizeFrame) window.cancelAnimationFrame(resizeFrame);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      reducedMotionQuery.removeEventListener("change", restartRenderer);
      root.classList.remove("is-webgl-ready");
      delete root.dataset.galaxyRenderer;
      delete root.dataset.galaxyError;
      delete root.dataset.galaxyDpr;
      delete root.dataset.galaxyFps;
      delete root.dataset.galaxyRenderPixels;
      if (canvas) {
        if (handleContextLost) canvas.removeEventListener("webglcontextlost", handleContextLost);
        if (handleContextRestored) canvas.removeEventListener("webglcontextrestored", handleContextRestored);
        gl?.getExtension("WEBGL_lose_context")?.loseContext();
        if (canvas.parentNode === canvasHost) canvasHost.removeChild(canvas);
      }
      renderer = null;
      gl = null;
      program = null;
      mesh = null;
    };
  }, [rendererVersion]);

  return (
    <div className="aura-galaxy" ref={rootRef} aria-hidden="true">
      <div className="aura-galaxy__fallback">
        <div className="aura-galaxy__stars" />
        <div className="aura-galaxy__nebula aura-galaxy__nebula--violet" />
        <div className="aura-galaxy__nebula aura-galaxy__nebula--rose" />
        <div className="aura-galaxy__nebula aura-galaxy__nebula--blue" />
        <div className="aura-galaxy__glow" />
      </div>
      <div className="aura-galaxy__webgl" ref={canvasHostRef} />
      <div className="aura-galaxy__veil" />
    </div>
  );
}

export default AuraGalaxyBackground;
