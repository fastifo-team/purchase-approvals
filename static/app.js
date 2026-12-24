/* Adds lines to the form and shows who will have to approve while the prices are being typed.
   Every page also works without this file. */
const form = document.querySelector("[data-purchase]");

if (form) {
  const lines = form.querySelector("[data-lines]");
  const path = form.querySelector("[data-path]");
  const add = form.querySelector("[data-add]");
  let timer = 0;
  let latest = 0;

  const refresh = () => {
    const typed = [...lines.querySelectorAll("input")]
      .filter((input) => input.name !== "label")
      .map((input) => `${input.name}=${encodeURIComponent(input.value)}`);
    const mine = ++latest;
    fetch(`/path?${typed.join("&")}`)
      .then((answer) => (answer.ok ? answer.text() : ""))
      .then((html) => {
        if (html && mine === latest) path.innerHTML = html; // an older answer never replaces a newer one
      })
      .catch(() => {}); // no network: the path will be shown after sending
  };

  lines.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(refresh, 250);
  });

  add.hidden = false;
  add.addEventListener("click", () => {
    const row = lines.lastElementChild.cloneNode(true);
    row.querySelectorAll("input").forEach((input) => {
      input.value = input.name === "quantity" ? "1" : "";
    });
    lines.append(row);
    row.querySelector("input").focus();
  });
}

document.querySelectorAll("[data-print]").forEach((button) => {
  button.hidden = false;
  button.addEventListener("click", () => window.print());
});

document.addEventListener("click", (event) => {
  document.querySelectorAll("details.who[open]").forEach((menu) => {
    if (!menu.contains(event.target)) menu.open = false;
  });
});
