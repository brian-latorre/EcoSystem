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

  function getInitials(name) {
    const parts = String(name || "EC").trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return "EC";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }

  function createBrand(user) {
    const brand = document.createElement("a");
    brand.className = "eco-nav-brand";
    brand.href = ROLE_HOME[user.role] || "index.html";
    brand.innerHTML =
      '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
      '<rect x="2" y="2" width="20" height="20" rx="4" fill="#047857"></rect>' +
      '<path d="M7 8H17M7 12H14M7 16H17" stroke="#FFFFFF" stroke-width="2" stroke-linecap="square"></path>' +
      "</svg>";
    const label = document.createElement("span");
    label.textContent = "EcoSystem";
    const district = document.createElement("span");
    district.className = "eco-nav-district";
    district.textContent = "Rímac";
    brand.append(label, district);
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

  function createReportButton() {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "eco-nav-report";
    btn.setAttribute("data-eco-feedback-trigger", "true");
    btn.setAttribute("aria-label", "Reportar problema");
    btn.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"></path>' +
      '<line x1="4" y1="22" x2="4" y2="15"></line></svg>';
    const text = document.createElement("span");
    text.textContent = "Reportar problema";
    btn.appendChild(text);
    return btn;
  }

  function createSide(user) {
    const side = document.createElement("div");
    side.className = "eco-nav-side";

    side.appendChild(createReportButton());

    const chip = document.createElement("span");
    chip.className = "eco-nav-session";
    const avatar = document.createElement("span");
    avatar.className = "eco-nav-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = getInitials(user.full_name);

    const sessionText = document.createElement("span");
    sessionText.className = "eco-nav-session-text";
    sessionText.textContent = user.role === "CIUDADANO"
      ? user.full_name
      : user.full_name + " · " + user.role;
    chip.append(avatar, sessionText);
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

    const inner = document.createElement("div");
    inner.className = "eco-nav-inner";

    const left = document.createElement("div");
    left.className = "eco-nav-left";
    left.append(createBrand(user), createLinks(user));

    inner.append(left, createSide(user));
    nav.appendChild(inner);
    document.body.insertBefore(nav, document.body.firstChild);
  }

  function mountFeedbackWidget() {
    if (document.querySelector(".eco-fb-backdrop")) return;

    const sessionUser = readSession();
    const defaultRole =
      sessionUser && ["CIUDADANO", "CONDUCTOR", "OPERARIO"].includes(sessionUser.role)
        ? sessionUser.role
        : sessionUser && ["ADMIN", "COORDINADOR", "SUPERVISOR"].includes(sessionUser.role)
          ? "ADMIN"
          : "GENERAL";

    const backdrop = document.createElement("div");
    backdrop.className = "eco-fb-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-labelledby", "ecoFeedbackTitle");

    const modal = document.createElement("div");
    modal.className = "eco-fb-modal";

    const head = document.createElement("div");
    head.className = "eco-fb-head";
    const headText = document.createElement("div");
    const title = document.createElement("h2");
    title.id = "ecoFeedbackTitle";
    title.className = "eco-fb-title";
    title.textContent = "Reportar problema";
    const sub = document.createElement("p");
    sub.className = "eco-fb-sub";
    sub.textContent = "Cuéntanos si encontraste un fallo o tienes una sugerencia sobre la plataforma.";
    headText.append(title, sub);

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "eco-fb-close";
    closeBtn.setAttribute("aria-label", "Cerrar");
    closeBtn.textContent = "×";
    head.append(headText, closeBtn);

    const form = document.createElement("form");
    form.className = "eco-fb-form";

    const body = document.createElement("div");
    body.className = "eco-fb-body";

    function makeField(labelText, control) {
      const wrap = document.createElement("div");
      const lbl = document.createElement("label");
      lbl.className = "eco-fb-label";
      lbl.textContent = labelText;
      wrap.append(lbl, control);
      return wrap;
    }

    function makeSelect(options, selectedValue) {
      const sel = document.createElement("select");
      sel.className = "eco-fb-select";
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
    nameInput.className = "eco-fb-input";
    if (sessionUser && sessionUser.full_name) {
      nameInput.value = sessionUser.full_name;
    }

    const teamInput = document.createElement("input");
    teamInput.type = "text";
    teamInput.maxLength = 80;
    teamInput.placeholder = "Opcional (ej. Grupo 2)";
    teamInput.className = "eco-fb-input";

    const row1 = document.createElement("div");
    row1.className = "eco-fb-row";
    row1.append(makeField("Nombre", nameInput), makeField("Equipo", teamInput));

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
        ["BUG", "Fallo o error"],
        ["MEJORA_UX", "Sugerencia de mejora"],
        ["APRECIACION", "Comentario positivo"]
      ],
      "BUG"
    );

    const row2 = document.createElement("div");
    row2.className = "eco-fb-row";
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
    moduleInput.className = "eco-fb-input";

    const row3 = document.createElement("div");
    row3.className = "eco-fb-row";
    row3.append(makeField("Calificación", ratingSelect), makeField("Vista / módulo", moduleInput));

    const descInput = document.createElement("textarea");
    descInput.required = true;
    descInput.minLength = 5;
    descInput.maxLength = 500;
    descInput.placeholder = "Describe lo ocurrido o tu sugerencia...";
    descInput.className = "eco-fb-textarea";

    const msgBox = document.createElement("div");
    msgBox.className = "eco-fb-msg";

    body.append(row1, row2, row3, makeField("Detalle", descInput), msgBox);

    const footer = document.createElement("div");
    footer.className = "eco-fb-footer";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "eco-fb-cancel";
    cancelBtn.textContent = "Cancelar";
    const submitBtn = document.createElement("button");
    submitBtn.type = "submit";
    submitBtn.className = "eco-fb-submit";
    submitBtn.textContent = "Enviar reporte";
    footer.append(cancelBtn, submitBtn);

    form.append(body, footer);
    modal.append(head, form);
    backdrop.appendChild(modal);

    function openModal() {
      msgBox.className = "eco-fb-msg";
      msgBox.textContent = "";
      backdrop.classList.add("is-open");
    }

    function closeModal() {
      backdrop.classList.remove("is-open");
    }

    window.openEcoFeedbackModal = openModal;

    closeBtn.addEventListener("click", closeModal);
    cancelBtn.addEventListener("click", closeModal);
    backdrop.addEventListener("click", (ev) => {
      if (ev.target === backdrop) closeModal();
    });

    document.addEventListener("click", (ev) => {
      const trigger = ev.target && ev.target.closest ? ev.target.closest("[data-eco-feedback-trigger]") : null;
      if (trigger) {
        ev.preventDefault();
        openModal();
      }
    });

    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      submitBtn.disabled = true;
      submitBtn.textContent = "Enviando...";
      msgBox.className = "eco-fb-msg";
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
        msgBox.className = "eco-fb-msg is-ok";
        descInput.value = "";
        if (typeof window.loadFeedbackReports === "function") {
          window.loadFeedbackReports();
        } else if (typeof window.loadUatFeedback === "function") {
          window.loadUatFeedback();
        }
      } catch (err) {
        msgBox.textContent = "No se pudo enviar: " + err.message;
        msgBox.className = "eco-fb-msg is-err";
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Enviar reporte";
      }
    });

    document.body.appendChild(backdrop);

    if (!document.querySelector("[data-eco-feedback-trigger]")) {
      const floatBtn = document.createElement("button");
      floatBtn.type = "button";
      floatBtn.className = "eco-fb-float";
      floatBtn.setAttribute("data-eco-feedback-trigger", "true");
      floatBtn.innerHTML =
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
        '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"></path>' +
        '<line x1="4" y1="22" x2="4" y2="15"></line></svg>';
      const span = document.createElement("span");
      span.textContent = "Reportar problema";
      floatBtn.appendChild(span);
      document.body.appendChild(floatBtn);
    }
  }

  if (PUBLIC_PAGES.includes(current)) {
    mountFeedbackWidget();
    return;
  }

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
  mountFeedbackWidget();
})();
