(() => {
  const form = document.getElementById("upload-form");
  if (!form) return;
  const input = document.getElementById("file-input");
  const dropzone = document.getElementById("dropzone");
  const list = document.getElementById("upload-list");
  const progress = document.getElementById("upload-progress");
  const progressBar = progress.querySelector("span");
  const status = document.getElementById("upload-status");
  const submit = document.getElementById("upload-submit");
  let selectedFiles = [];

  const formatSize = (bytes) => {
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const renderFiles = () => {
    list.replaceChildren();
    selectedFiles.forEach((file, index) => {
      const item = document.createElement("div");
      item.className = "upload-item";
      const badge = document.createElement("span");
      badge.className = "file-badge document";
      badge.textContent = (file.name.split(".").pop() || "FILE").slice(0, 5).toUpperCase();
      const info = document.createElement("div");
      info.className = "upload-item-info";
      const name = document.createElement("strong");
      name.textContent = file.name;
      const size = document.createElement("small");
      size.textContent = formatSize(file.size);
      info.append(name, size);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "icon-button";
      remove.setAttribute("aria-label", `Remove ${file.name}`);
      remove.textContent = "×";
      remove.addEventListener("click", () => {
        selectedFiles.splice(index, 1);
        renderFiles();
      });
      item.append(badge, info, remove);
      list.append(item);
    });
    submit.disabled = selectedFiles.length === 0;
    dropzone.querySelector(".dropzone-title").textContent = selectedFiles.length ? `${selectedFiles.length} file${selectedFiles.length === 1 ? "" : "s"} selected` : "Drag and drop your files here";
  };

  const addFiles = (files) => {
    const existing = new Set(selectedFiles.map((file) => `${file.name}-${file.size}-${file.lastModified}`));
    files.forEach((file) => {
      const key = `${file.name}-${file.size}-${file.lastModified}`;
      if (!existing.has(key)) selectedFiles.push(file);
    });
    renderFiles();
  };

  document.querySelectorAll("[data-choose-files]").forEach((button) => button.addEventListener("click", () => input.click()));
  input.addEventListener("change", () => addFiles(Array.from(input.files)));
  ["dragenter", "dragover"].forEach((eventName) => dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.add("dragging");
  }));
  ["dragleave", "drop"].forEach((eventName) => dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.remove("dragging");
  }));
  dropzone.addEventListener("drop", (event) => addFiles(Array.from(event.dataTransfer.files)));

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!selectedFiles.length) return;
    const maxFiles = Number(form.dataset.maxFiles);
    const maxSize = Number(form.dataset.maxFileMb) * 1024 * 1024;
    const invalid = selectedFiles.filter((file) => file.size > maxSize);
    if (invalid.length || selectedFiles.length > maxFiles) {
      status.className = "upload-result text-danger";
      status.textContent = invalid.length ? `${invalid[0].name} exceeds the per-file size limit.` : `Select no more than ${maxFiles} files at once.`;
      return;
    }

    const data = new FormData(form);
    selectedFiles.forEach((file) => data.append("files", file, file.name));
    const request = new XMLHttpRequest();
    request.open("POST", form.action);
    request.setRequestHeader("X-Requested-With", "XMLHttpRequest");
    request.setRequestHeader("X-CSRFToken", document.querySelector('meta[name="csrf-token"]').content);
    request.upload.addEventListener("progress", (progressEvent) => {
      if (progressEvent.lengthComputable) {
        const percent = Math.round((progressEvent.loaded / progressEvent.total) * 100);
        progressBar.style.width = `${percent}%`;
        status.textContent = `Uploading… ${percent}%`;
      }
    });
    request.addEventListener("load", () => {
      let response;
      try { response = JSON.parse(request.responseText); } catch { response = null; }
      if (request.status >= 200 && request.status < 300 && response?.success) {
        progressBar.style.width = "100%";
        status.className = "upload-result text-success";
        status.textContent = "Upload complete. Opening your files…";
        setTimeout(() => { window.location.assign(response.redirect); }, 500);
      } else {
        progressBar.style.width = "0%";
        status.className = "upload-result text-danger";
        status.textContent = response?.errors?.join(" ") || "The upload could not be completed. Please try again.";
        submit.disabled = false;
      }
    });
    request.addEventListener("error", () => {
      progressBar.style.width = "0%";
      status.className = "upload-result text-danger";
      status.textContent = "The connection was interrupted. Please try again.";
      submit.disabled = false;
    });
    submit.disabled = true;
    progress.classList.remove("hidden");
    status.className = "upload-result muted";
    status.textContent = "Preparing upload…";
    request.send(data);
  });

  renderFiles();
})();
