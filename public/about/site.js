const one = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];
const toggle = one(".toggle");
const closeMenu = () => toggle.setAttribute("aria-expanded", "false");
toggle.onclick = () => {
  const open = toggle.getAttribute("aria-expanded") !== "true";
  toggle.setAttribute("aria-expanded", open);
  if (open) one("#nav a").focus({ preventScroll: true });
};
document.addEventListener("click", (e) => {
  if (!toggle.contains(e.target)) closeMenu();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
    closeMenu();
    toggle.focus();
  }
});
one("header").addEventListener("focusout", (e) => {
  if (e.relatedTarget && !one("header").contains(e.relatedTarget)) closeMenu();
});

const views = all(".view");
const shots = all(".screen img");
const viewer = one("#viewer");
let active = 0;
views.forEach((button, i) => {
  button.onclick = () => {
    active = i;
    views.forEach((item, j) => {
      item.setAttribute("aria-pressed", i === j);
      shots[j].hidden = i !== j;
    });
  };
});
one("#screens").onclick = () => {
  const image = shots[active].cloneNode();
  image.loading = "eager";
  one(".pan").replaceChildren(image);
  one(".viewer-head strong").textContent =
    views[active].querySelector("strong").textContent;
  viewer.showModal();
  one(".pan").scrollTo(0, 0);
};
for (const dialog of all("dialog")) {
  dialog.querySelector("button").onclick = () => dialog.close();
  dialog.onclick = (event) => {
    if (event.target === dialog) {
      const rect = dialog.getBoundingClientRect();
      if (
        event.clientX < rect.left ||
        event.clientX > rect.right ||
        event.clientY < rect.top ||
        event.clientY > rect.bottom
      )
        dialog.close();
    }
  };
}
// A standalone presentation never asks for the visitor's credentials.
if (
  location.protocol === "file:" ||
  document.documentElement.hasAttribute("data-standalone")
) {
  for (const a of all(".login")) {
    a.setAttribute("href", "#offline");
    a.onclick = (e) => {
      e.preventDefault();
      one("#offline").showModal();
    };
  }
}

const steps = all(".step");
const actions = all("#next span");
let step = 0;
const position = () => {
  const digits = new Intl.NumberFormat(document.documentElement.lang);
  one(".position").textContent =
    digits.format(step + 1) + " / " + digits.format(steps.length);
};
one("#next").onclick = () => {
  step = (step + 1) % steps.length;
  steps.forEach((item, i) => {
    item.hidden = actions[i].hidden = i !== step;
  });
  position();
};

// Monthly / Annual pricing switcher (works in both EN and বাংলা).
const billButtons = all(".bill-btn");
const priceNodes = all("[data-m-en]");
let cycle = "monthly";
function renderPrices() {
  const lang = document.documentElement.lang === "bn" ? "bn" : "en";
  const prefix = cycle === "annual" ? "a" : "m";
  for (const el of priceNodes) {
    const val = el.dataset[prefix + (lang === "bn" ? "Bn" : "En")];
    if (val) el.textContent = val;
  }
  billButtons.forEach((btn) =>
    btn.setAttribute("aria-pressed", btn.dataset.cycle === cycle),
  );
}
billButtons.forEach((btn) => {
  btn.onclick = () => {
    cycle = btn.dataset.cycle;
    renderPrices();
  };
});

const translations = [
  ["[data-bn]", "textContent", "bn"],
  ["[data-label]", "ariaLabel", "label"],
  ["[data-alt]", "alt", "alt"],
].flatMap(([selector, property, key]) =>
  all(selector).map((element) => ({
    element,
    property,
    en: element[property],
    bn: element.dataset[key],
  })),
);
const language = one(".language span");
function translate(lang) {
  document.documentElement.lang = lang;
  for (const part of translations) part.element[part.property] = part[lang];
  language.lang = lang === "en" ? "bn" : "en";
  language.textContent = lang === "en" ? "বাংলা" : "English";
  document.title =
    lang === "bn"
      ? "MerchPilot · পোশাক মার্চেন্ডাইজিং ইআরপি"
      : "MerchPilot · Apparel merchandising ERP";
  position();
  renderPrices();
}
one(".language").onclick = () => {
  translate(language.lang);
  try {
    localStorage.setItem("merchpilot-language", document.documentElement.lang);
  } catch {}
};
try {
  if (localStorage.getItem("merchpilot-language") === "bn") translate("bn");
} catch {}
