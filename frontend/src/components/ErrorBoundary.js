import { Component, createElement } from "react";

/**
 * ErrorBoundary que captura errores inesperados durante el renderizado de componentes React.
 *
 * Alcance y limitaciones:
 * - Captura: errores lanzados durante renderizado, métodos de ciclo de vida y constructores
 *   de todo el subárbol hijo.
 * - NO captura: controladores de eventos asíncronos (onClick, onChange), promesas o llamadas
 *   HTTP asíncronas no vinculadas al render, código dentro de setTimeout/rAF, ni errores en el
 *   propio ErrorBoundary. Esos casos son manejados por try/catch en el cliente API y formularios.
 */
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
    this.handleRetry = this.handleRetry.bind(this);
    this.handleGoHome = this.handleGoHome.bind(this);
    this.reset = this.reset.bind(this);
  }

  static getDerivedStateFromError() {
    // Activa la interfaz de contingencia sin almacenar detalles internos en el estado
    return { hasError: true };
  }

  componentDidCatch(error, errorInfo) {
    if (this.props.onError) {
      this.props.onError(error, errorInfo);
    }
  }

  componentDidUpdate(prevProps) {
    // Si la ruta o clave de reinicio cambia, limpia el estado de error
    if (
      this.state.hasError &&
      this.props.resetKey !== undefined &&
      prevProps.resetKey !== this.props.resetKey
    ) {
      this.reset();
    }
  }

  reset() {
    if (this.props.onReset) {
      this.props.onReset();
    }
    this.setState({ hasError: false });
  }

  handleRetry() {
    this.reset();
  }

  handleGoHome() {
    this.reset();
    if (typeof window !== "undefined" && window.location?.pathname !== "/inicio") {
      window.location.href = "/inicio";
    }
  }

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) {
        return typeof this.props.fallback === "function"
          ? this.props.fallback({ retry: this.handleRetry })
          : this.props.fallback;
      }

      return createElement(
        "main",
        { className: "aura-error-screen", role: "alert", "aria-live": "assertive" },
        createElement(
          "div",
          { className: "aura-error-card" },
          createElement(
            "div",
            { className: "aura-error-icon", "aria-hidden": "true" },
            createElement("span", { className: "aura-error-badge" }, "!"),
          ),
          createElement(
            "div",
            { className: "aura-error-content" },
            createElement("h1", { className: "aura-error-title" }, "Algo no salió como esperábamos"),
            createElement(
              "p",
              { className: "aura-error-description" },
              "La aplicación encontró un problema inesperado al cargar esta sección. Tus datos guardados están seguros.",
            ),
          ),
          createElement(
            "div",
            { className: "aura-error-actions" },
            createElement(
              "button",
              {
                type: "button",
                className: "aura-button aura-button-primary",
                onClick: this.handleRetry,
                autoFocus: true,
              },
              "Volver a intentar",
            ),
            createElement(
              "button",
              {
                type: "button",
                className: "aura-button aura-button-secondary",
                onClick: this.handleGoHome,
              },
              "Ir al inicio",
            ),
          ),
        ),
      );
    }

    return this.props.children;
  }
}

export default ErrorBoundary;
