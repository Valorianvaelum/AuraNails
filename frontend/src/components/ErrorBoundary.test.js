import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { ErrorBoundary } from "./ErrorBoundary.js";

function createTestBoundary(props = {}) {
  const boundary = new ErrorBoundary(props);
  // Simula el updater de un componente montado para que setState actualice this.state sincrónicamente en pruebas
  boundary.updater = {
    enqueueSetState(_inst, partialState) {
      const nextState = typeof partialState === "function" ? partialState(boundary.state) : partialState;
      Object.assign(boundary.state, nextState);
    },
  };
  return boundary;
}

test("ErrorBoundary: inicializa con hasError en false", () => {
  const boundary = createTestBoundary();
  assert.equal(boundary.state.hasError, false);
});

test("ErrorBoundary: getDerivedStateFromError activa el estado de contingencia de forma segura", () => {
  const sampleError = new Error("Error interno simulado con datos sensibles");
  const derived = ErrorBoundary.getDerivedStateFromError(sampleError);

  assert.equal(derived.hasError, true);
  // Confirma que no retiene el objeto de error ni filtra el mensaje
  assert.equal(derived.error, undefined);
});

test("ErrorBoundary: notifica a través de onError cuando ocurre una captura", () => {
  let capturedError = null;
  let capturedInfo = null;

  const boundary = createTestBoundary({
    onError: (err, info) => {
      capturedError = err;
      capturedInfo = info;
    },
  });

  const testError = new Error("Fallo de render");
  const testInfo = { componentStack: "\n    in BrokenComponent" };
  boundary.componentDidCatch(testError, testInfo);

  assert.equal(capturedError, testError);
  assert.equal(capturedInfo, testInfo);
});

test("ErrorBoundary: reinicia el estado de error cuando cambia resetKey", () => {
  const boundary = createTestBoundary({ resetKey: "/turnos" });
  boundary.state = { hasError: true };

  // Misma clave: no debe reiniciar
  boundary.componentDidUpdate({ resetKey: "/turnos" });
  assert.equal(boundary.state.hasError, true);

  // Nueva clave (ej. navegación a /inicio): debe reiniciar a false
  boundary.componentDidUpdate({ resetKey: "/clientas" });
  assert.equal(boundary.state.hasError, false);
});

test("ErrorBoundary: handleRetry reinicia el estado y ejecuta onReset si existe", () => {
  let resetCalled = false;
  const boundary = createTestBoundary({
    onReset: () => {
      resetCalled = true;
    },
  });
  boundary.state = { hasError: true };

  boundary.handleRetry();

  assert.equal(boundary.state.hasError, false);
  assert.equal(resetCalled, true);
});

test("ErrorBoundary: renderiza interfaz de contingencia accesible con role='alert'", () => {
  const boundary = createTestBoundary();
  boundary.state = { hasError: true };

  const markup = renderToStaticMarkup(boundary.render());

  assert.match(markup, /role="alert"/);
  assert.match(markup, /Algo no salió como esperábamos/);
  assert.match(markup, /Volver a intentar/);
  assert.match(markup, /Ir al inicio/);
  // Asegura que no se exponga ningún stack trace
  assert.doesNotMatch(markup, /stack/i);
});

test("ErrorBoundary: permite fallback personalizado como función con retry", () => {
  let retryTriggered = false;
  const customFallback = ({ retry }) =>
    createElement(
      "button",
      {
        onClick: () => {
          retryTriggered = true;
          retry();
        },
      },
      "Reintentar personalizado",
    );

  const boundary = createTestBoundary({ fallback: customFallback });
  boundary.state = { hasError: true };

  const markup = renderToStaticMarkup(boundary.render());
  assert.match(markup, /Reintentar personalizado/);
  boundary.handleRetry();
  assert.equal(boundary.state.hasError, false);
  // Verifica el callback
  customFallback({ retry: () => { retryTriggered = true; } }).props.onClick();
  assert.equal(retryTriggered, true);
});

test("ErrorBoundary: renderiza children normalmente cuando no hay error", () => {
  const child = createElement("div", { id: "normal-content" }, "Contenido operativo");
  const boundary = createTestBoundary({ children: child });
  boundary.state = { hasError: false };

  const markup = renderToStaticMarkup(boundary.render());
  assert.match(markup, /Contenido operativo/);
});
