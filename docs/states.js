/* Dark Moon - componentes de estado reutilizaveis: carregando, vazio e falha.
   Vanilla JS, sem dependencias. Tipos via JSDoc (checaveis pelo TypeScript). */
;(function (global) {
  "use strict"

  /**
   * @typedef {"loading" | "empty" | "error"} StateKind
   */

  /**
   * @typedef {Object} StateAction
   * @property {string} label
   * @property {() => void} [onClick]
   * @property {string} [href]
   */

  /**
   * @typedef {Object} StateOptions
   * @property {string} [title]
   * @property {string} [message]
   * @property {string} [details]
   * @property {number} [rows] numero de linhas do esqueleto no estado de carregamento
   * @property {boolean} [inline] variante compacta (dentro de paineis e barras)
   * @property {StateAction} [action]
   * @property {StateAction} [secondaryAction]
   */

  /** @type {Record<string, string>} */
  const ICONS = {
    empty:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 4a8 8 0 1 0 5 11A7 7 0 0 1 18 4z"/></svg>',
    error:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 2.8 20h18.4L12 4z"/><path d="M12 10v4"/><path d="M12 17h.01"/></svg>',
  }

  /** @type {Record<StateKind, {title: string, message: string}>} */
  const DEFAULTS = {
    loading: { title: "Carregando", message: "Buscando os dados mais recentes…" },
    empty: { title: "Nada por aqui ainda", message: "Quando houver dados, eles aparecem aqui." },
    error: { title: "Algo deu errado", message: "Não foi possível carregar agora. Tente de novo." },
  }

  /**
   * @param {string} tag
   * @param {string} [className]
   * @param {string} [text]
   * @returns {HTMLElement}
   */
  function el(tag, className, text) {
    const node = document.createElement(tag)
    if (className) node.className = className
    if (text) node.textContent = text
    return node
  }

  /**
   * @param {StateAction} action
   * @returns {HTMLElement}
   */
  function actionEl(action) {
    if (action.href) {
      const link = document.createElement("a")
      link.className = "button ghost"
      link.href = action.href
      link.textContent = action.label
      return link
    }
    const button = document.createElement("button")
    button.type = "button"
    button.className = "button ghost"
    button.textContent = action.label
    if (action.onClick) button.addEventListener("click", action.onClick)
    return button
  }

  /**
   * Cria um componente de estado reutilizavel e responsivo.
   * @param {StateKind} kind
   * @param {StateOptions} [options]
   * @returns {HTMLElement}
   */
  function createState(kind, options) {
    const opts = options || {}
    const defaults = DEFAULTS[kind]
    if (!defaults) throw new Error("estado desconhecido: " + kind)

    const root = el("div", "state state--" + kind + (opts.inline ? " state--inline" : ""))
    root.setAttribute("role", kind === "error" ? "alert" : "status")
    root.setAttribute("aria-live", kind === "error" ? "assertive" : "polite")
    if (kind === "loading") root.setAttribute("aria-busy", "true")

    const media = el("span", "state-media")
    media.setAttribute("aria-hidden", "true")
    if (kind === "loading") media.appendChild(el("span", "state-spinner"))
    else media.innerHTML = ICONS[kind] || ""
    root.appendChild(media)

    const body = el("div", "state-body")
    body.appendChild(el("p", "state-title", opts.title || defaults.title))
    body.appendChild(el("p", "state-message", opts.message || defaults.message))

    if (kind === "loading") {
      const skeleton = el("div", "state-skeleton")
      skeleton.setAttribute("aria-hidden", "true")
      const rows = Math.max(1, Math.min(opts.rows || 3, 6))
      for (let i = 0; i < rows; i += 1) skeleton.appendChild(document.createElement("i"))
      body.appendChild(skeleton)
    }

    if (opts.details) body.appendChild(el("pre", "state-details", opts.details))

    if (opts.action || opts.secondaryAction) {
      const actions = el("div", "state-actions")
      if (opts.action) actions.appendChild(actionEl(opts.action))
      if (opts.secondaryAction) actions.appendChild(actionEl(opts.secondaryAction))
      body.appendChild(actions)
    }

    root.appendChild(body)
    return root
  }

  /** @param {StateOptions} [options] @returns {HTMLElement} */
  const createLoading = (options) => createState("loading", options)
  /** @param {StateOptions} [options] @returns {HTMLElement} */
  const createEmpty = (options) => createState("empty", options)
  /** @param {StateOptions} [options] @returns {HTMLElement} */
  const createError = (options) => createState("error", options)

  /**
   * Substitui o conteudo de um container pelo estado pedido.
   * @param {Element} container
   * @param {StateKind} kind
   * @param {StateOptions} [options]
   * @returns {HTMLElement}
   */
  function mount(container, kind, options) {
    const state = createState(kind, options)
    container.replaceChildren(state)
    return state
  }

  /** @param {Element} container */
  function clear(container) {
    container.replaceChildren()
  }

  global.DarkMoonStates = { createState, createLoading, createEmpty, createError, mount, clear }
})(window)
