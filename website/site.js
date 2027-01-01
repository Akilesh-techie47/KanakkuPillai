"use strict";

// Plain links remain usable when dialog support is unavailable.
const dialog = document.querySelector("#lightbox");
const image = document.querySelector("#dialog-image");
const caption = document.querySelector("#dialog-caption");
let opener = null;
if (dialog && typeof dialog.showModal === "function") {
  document.querySelectorAll(".screen-link").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      opener = link;
      const preview = link.querySelector("img");
      image.src = link.getAttribute("href");
      image.alt = preview.alt;
      caption.textContent = link.closest("figure").querySelector("figcaption").innerText;
      dialog.showModal();
    });
  });
  document.querySelector("#close-dialog").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    image.removeAttribute("src");
    image.alt = "";
    if (opener) opener.focus();
    opener = null;
  });
}
