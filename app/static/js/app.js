(() => {
  const root = document.documentElement;
  const savedTheme = localStorage.getItem("fileshare-theme");
  if (savedTheme) root.dataset.theme = savedTheme;

  const applyTheme = (theme) => {
    root.dataset.theme = theme;
    localStorage.setItem("fileshare-theme", theme);
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
      button.title = `Switch to ${dark ? "light" : "dark"} theme`;
      button.setAttribute("aria-label", button.title);
    });
  };
  applyTheme(root.dataset.theme || "system");

  document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const dark = root.dataset.theme === "dark" || (root.dataset.theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
      applyTheme(dark ? "light" : "dark");
    });
  });

  const closeSidebar = () => document.body.classList.remove("sidebar-open");
  document.querySelectorAll("[data-open-sidebar]").forEach((button) => button.addEventListener("click", () => document.body.classList.add("sidebar-open")));
  document.querySelectorAll("[data-close-sidebar]").forEach((button) => button.addEventListener("click", closeSidebar));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSidebar();
  });

  document.querySelectorAll("[data-dialog]").forEach((button) => {
    button.addEventListener("click", () => document.getElementById(button.dataset.dialog)?.showModal());
  });
  document.querySelectorAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog")?.close());
  });
  document.querySelectorAll("dialog").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) {
        const bounds = dialog.getBoundingClientRect();
        if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
      }
    });
  });

  document.querySelectorAll("[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  document.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const field = document.querySelector(button.dataset.copy);
      if (!field) return;
      try {
        await navigator.clipboard.writeText(field.value);
      } catch {
        field.focus();
        field.select();
        document.execCommand("copy");
      }
      const original = button.textContent.trim();
      button.textContent = "Copied";
      setTimeout(() => { button.textContent = original; }, 1600);
    });
  });

  document.querySelectorAll(".toast").forEach((toast) => {
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(-6px)";
      setTimeout(() => toast.remove(), 250);
    }, 6000);
  });
})();
