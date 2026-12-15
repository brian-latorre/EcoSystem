(function () {
  const PUBLIC_PAGES = ["index.html", "acceso-personal.html"];

  const ROLE_HOME = {
    CIUDADANO: "ciudadano.html",
    CONDUCTOR: "conductor.html",
    OPERARIO: "operario.html",
    ADMIN: "admin.html",
    COORDINADOR: "admin.html",
    SUPERVISOR: "admin.html"
  };

  const PAGES = [
    { file: "ciudadano.html", label: "Mapa y Reciclaje", roles: ["CIUDADANO"] },
    { file: "denuncias.html", label: "Denuncias", roles: ["CIUDADANO"] },
    { file: "conductor.html", label: "Hoja de Ruta", roles: ["CONDUCTOR"] },
    { file: "operario.html", label: "Planta", roles: ["OPERARIO"] },
    { file: "admin.html", label: "Panel Municipal", roles: ["ADMIN", "COORDINADOR", "SUPERVISOR"] }
  ];

  const current = window.location.pathname.split("/").pop() || "index.html";
  const baseUrl = window.location.protocol === "file:" ? "http://127.0.0.1:8000" : "";

  function readSession() {
    try {
      return JSON.parse(localStorage.getItem("ecosystem_user") || "null");
    } catch (error) {
      return null;
    }
  }

  function loginUrlFor(page) {
    const citizenPages = ["ciudadano.html", "denuncias.html"];
    return citizenPages.includes(page) ? "index.html" : "acceso-personal.html";
  }

  function redirectToLogin(page) {
    const target = loginUrlFor(page) + "?next=" + encodeURIComponent(current);
    window.location.replace(target);
  }

  function isAllowed(pageFile, role) {
    const entry = PAGES.find((p) => p.file === pageFile);
    return Boolean(entry && entry.roles.includes(role));
  }

  function createBrand(user) {
    const brand = document.createElement("a");
    brand.className = "eco-nav-brand";
    brand.href = ROLE_HOME[user.role] || "index.html";
    brand.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M5 19c0-8 5-13 14-14 0 9-5 14-14 14z"></path>' +
      '<path d="M5 19c2-4 5-7 9-9"></path></svg>';
    const label = document.createElement("span");
    label.textContent = "EcoSystem";
    brand.appendChild(label);
    return brand;
  }

  function createLinks(user) {
    const wrapper = document.createElement("div");
    wrapper.className = "eco-nav-links";
    PAGES.filter((page) => page.roles.includes(user.role)).forEach((page) => {
      const link = document.createElement("a");
      link.className = "eco-nav-link" + (page.file === current ? " is-active" : "");
      link.href = page.file;
      link.textContent = page.label;
      wrapper.appendChild(link);
    });
    return wrapper;
  }

  function createSide(user) {
    const side = document.createElement("div");
    side.className = "eco-nav-side";

    const chip = document.createElement("span");
    chip.className = "eco-nav-session";
    chip.textContent = user.role === "CIUDADANO"
      ? user.full_name
      : user.full_name + " · " + user.role;
    side.appendChild(chip);

    const logout = document.createElement("button");
    logout.type = "button";
    logout.className = "eco-nav-action";
    logout.textContent = "Cerrar sesión";
    logout.addEventListener("click", () => {
      const exitUrl = user.role === "CIUDADANO" ? "index.html" : "acceso-personal.html";
      localStorage.removeItem("ecosystem_user");
      window.location.href = exitUrl;
    });
    side.appendChild(logout);

    return side;
  }

  function mountNav(user) {
    if (document.querySelector(".eco-nav")) return;
    const nav = document.createElement("nav");
    nav.className = "eco-nav";
    nav.setAttribute("aria-label", "Navegación principal");
    nav.appendChild(createBrand(user));
    nav.appendChild(createLinks(user));
    nav.appendChild(createSide(user));
    document.body.insertBefore(nav, document.body.firstChild);
  }

  function mountFeedbackWidget() {
    if (document.querySelector(".eco-uat-trigger")) return;

    const sessionUser = readSession();
    const defaultRole =
      sessionUser && ["CIUDADANO", "CONDUCTOR", "OPERARIO"].includes(sessionUser.role)
        ? sessionUser.role
        : sessionUser && ["ADMIN", "COORDINADOR", "SUPERVISOR"].includes(sessionUser.role)
          ? "ADMIN"
          : "GENERAL";

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "eco-uat-trigger";
    trigger.setAttribute("aria-label", "Reportar incidencia o apreciación UAT");
    trigger.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>';
    const triggerText = document.createElement("span");
    triggerText.textContent = "Reportar incidencia";
    trigger.appendChild(triggerText);

    const backdrop = document.createElement("div");
    backdrop.className = "eco-uat-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-labelledby", "ecoUatTitle");

    const modal = document.createElement("div");
    modal.className = "eco-uat-modal";

    const head = document.createElement("div");
    head.className = "eco-uat-head";
    const headText = document.createElement("div");
    const title = document.createElement("h2");
    title.id = "ecoUatTitle";
    title.className = "eco-uat-title";
    title.textContent = "Reportar incidencia o apreciación";
    const sub = document.createElement("p");
    sub.className = "eco-uat-sub";
    sub.textContent = "Registro UAT en vivo para evaluación del sistema.";
    headText.append(title, sub);

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "eco-uat-close";
    closeBtn.textContent = "Cerrar";
    head.append(headText, closeBtn);

    const form = document.createElement("form");
    form.className = "eco-uat-form";

    function makeField(labelText, control) {
      const wrap = document.createElement("div");
      const lbl = document.createElement("label");
      lbl.className = "eco-uat-label";
      lbl.textContent = labelText;
      wrap.append(lbl, control);
      return wrap;
    }

    function makeSelect(options, selectedValue) {
      const sel = document.createElement("select");
      sel.className = "eco-uat-select";
      options.forEach(([val, text]) => {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = text;
        if (val === selectedValue) opt.selected = true;
        sel.appendChild(opt);
      });
      return sel;
    }

    const nameInput = document.createElement("input");
    nameInput.type = "text";
    nameInput.required = true;
    nameInput.minLength = 2;
    nameInput.maxLength = 100;
    nameInput.placeholder = "Tu nombre";
    nameInput.className = "eco-uat-input";
    if (sessionUser && sessionUser.full_name) {
      nameInput.value = sessionUser.full_name;
    }

    const teamInput = document.createElement("input");
    teamInput.type = "text";
    teamInput.maxLength = 80;
    teamInput.placeholder = "Opcional (ej. Grupo 2)";
    teamInput.className = "eco-uat-input";

    const row1 = document.createElement("div");
    row1.className = "eco-uat-row";
    row1.append(makeField("Evaluador", nameInput), makeField("Equipo", teamInput));

    const roleSelect = makeSelect(
      [
        ["GENERAL", "General"],
        ["CIUDADANO", "Ciudadano"],
        ["CONDUCTOR", "Conductor"],
        ["OPERARIO", "Operario"],
        ["ADMIN", "Administrador"]
      ],
      defaultRole
    );

    const catSelect = makeSelect(
      [
        ["BUG", "Bug / Fallo"],
        ["MEJORA_UX", "Mejora UX"],
        ["APRECIACION", "Apreciación"]
      ],
      "BUG"
    );

    const row2 = document.createElement("div");
    row2.className = "eco-uat-row";
    row2.append(makeField("Rol probado", roleSelect), makeField("Categoría", catSelect));

    const ratingSelect = makeSelect(
      [
        ["5", "5 - Muy bueno"],
        ["4", "4 - Bueno"],
        ["3", "3 - Regular"],
        ["2", "2 - Con fallos"],
        ["1", "1 - Crítico"]
      ],
      "5"
    );

    const moduleInput = document.createElement("input");
    moduleInput.type = "text";
    moduleInput.required = true;
    moduleInput.minLength = 2;
    moduleInput.maxLength = 60;
    moduleInput.value = current.replace(".html", "") || "general";
    moduleInput.className = "eco-uat-input";

    const row3 = document.createElement("div");
    row3.className = "eco-uat-row";
    row3.append(makeField("Calificación", ratingSelect), makeField("Módulo / Vista", moduleInput));

    const descInput = document.createElement("textarea");
    descInput.required = true;
    descInput.minLength = 5;
    descInput.maxLength = 500;
    descInput.placeholder = "Describe qué probaste, el resultado esperado o la incidencia observada...";
    descInput.className = "eco-uat-textarea";

    const msgBox = document.createElement("div");
    msgBox.className = "eco-uat-msg";

    const actions = document.createElement("div");
    actions.className = "eco-uat-actions";
    const submitBtn = document.createElement("button");
    submitBtn.type = "submit";
    submitBtn.className = "eco-uat-submit";
    submitBtn.textContent = "Enviar reporte";
    actions.appendChild(submitBtn);

    form.append(row1, row2, row3, makeField("Detalle", descInput), msgBox, actions);
    modal.append(head, form);
    backdrop.appendChild(modal);

    function openModal() {
      msgBox.className = "eco-uat-msg";
      msgBox.textContent = "";
      backdrop.classList.add("is-open");
    }

    function closeModal() {
      backdrop.classList.remove("is-open");
    }

    trigger.addEventListener("click", openModal);
    closeBtn.addEventListener("click", closeModal);
    backdrop.addEventListener("click", (ev) => {
      if (ev.target === backdrop) closeModal();
    });

    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      submitBtn.disabled = true;
      submitBtn.textContent = "Enviando...";
      msgBox.className = "eco-uat-msg";
      try {
        const res = await fetch(baseUrl + "/api/v1/feedback", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            evaluator_name: nameInput.value,
            evaluator_team: teamInput.value || null,
            role_tested: roleSelect.value,
            category: catSelect.value,
            rating: parseInt(ratingSelect.value, 10),
            module_affected: moduleInput.value,
            description: descInput.value
          })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          const detail = Array.isArray(data.detail)
            ? data.detail.map((d) => d.msg).join(", ")
            : data.detail || "HTTP " + res.status;
          throw new Error(detail);
        }
        msgBox.textContent = "Reporte #" + data.id + " registrado correctamente.";
        msgBox.className = "eco-uat-msg is-ok";
        descInput.value = "";
        if (typeof window.loadUatFeedback === "function") {
          window.loadUatFeedback();
        }
      } catch (err) {
        msgBox.textContent = "No se pudo enviar: " + err.message;
        msgBox.className = "eco-uat-msg is-err";
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Enviar reporte";
      }
    });

    document.body.append(trigger, backdrop);
  }

  mountFeedbackWidget();

  if (PUBLIC_PAGES.includes(current)) return;

  const user = readSession();
  if (!user || !user.access_token) {
    redirectToLogin(current);
    return;
  }

  if (!isAllowed(current, user.role)) {
    window.location.replace(ROLE_HOME[user.role] || "index.html");
    return;
  }

  fetch(baseUrl + "/api/v1/auth/me", {
    headers: { Authorization: "Bearer " + user.access_token }
  })
    .then((res) => {
      if (res.status === 401) {
        localStorage.removeItem("ecosystem_user");
        redirectToLogin(current);
      }
    })
    .catch(() => {});

  mountNav(user);
})();
