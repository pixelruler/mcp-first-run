"use strict";
const copy = document.querySelector("#copy-setup");
const setup = document.querySelector("#setup-code");
if (copy && setup && navigator.clipboard) {
  copy.hidden = false;
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(setup.textContent);
      copy.textContent = "Copied setup";
    } catch {
      const selection = window.getSelection();
      if (selection) {
        const range = document.createRange();
        range.selectNodeContents(setup);
        selection.removeAllRanges();
        selection.addRange(range);
      }
      copy.textContent = "Selected setup";
    }
  });
}

