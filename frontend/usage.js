import { api } from "./api.js";

const $ = (id) => document.getElementById(id);
const dialog = $("credit-dialog");
const form = $("credit-form");

const PURPOSES = { pdf: "PDF recipe", link: "Recipe link", photo: "Food photo", text: "Pasted recipe", suggest: "Recipe search" };
const MODELS = { "claude-sonnet-5-6": "Sonnet 5.6", "claude-opus-5-6": "Opus 5.6" };
const WARN_AT = 80;

let usage = null;

function dollars(amount) {
  return amount > 0 && amount < 0.01 ? "under $0.01" : `$${amount.toFixed(2)}`;
}

function render() {
  const { credit, used, percent, recent } = usage;
  const shown = percent > 0 && percent < 0.1 ? "under 0.1" : String(Math.round(percent * 10) / 10);
  const bar = $("credit-bar");
  const level = percent >= 100 ? "over" : percent >= WARN_AT ? "near" : "ok";
  $("credit-meter").dataset.level = level;
  $("credit-fill").style.width = `${Math.min(percent, 100)}%`;
  bar.setAttribute("aria-valuenow", String(Math.min(percent, 100)));
  bar.setAttribute("aria-valuetext", `${dollars(used)} of ${dollars(credit)} used, ${shown}%`);
  $("credit-text").textContent = `AI credit: ${dollars(used)} of ${dollars(credit)} (${shown}%)`;
  $("credit-note").textContent = {
    over: "Credit used up",
    near: "Almost used up",
    ok: recent.length ? `Last request: ${dollars(recent[0].cost)}` : "No requests yet",
  }[level];

  const time = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
  $("credit-recent").replaceChildren(
    ...recent.map((item) => {
      const row = document.createElement("tr");
      for (const text of [
        time.format(new Date(item.made_at)),
        PURPOSES[item.purpose] ?? item.purpose,
        MODELS[item.model] ?? item.model,
        `$${item.cost.toFixed(4)}`,
      ]) {
        row.append(Object.assign(document.createElement("td"), { textContent: text }));
      }
      return row;
    }),
  );
  $("credit-history").hidden = !recent.length;
  $("credit-meter").hidden = false;
}

export async function refreshUsage() {
  try {
    usage = await api("/usage");
  } catch {
    return; // The server status next to the bar already reports connection trouble.
  }
  render();
}

export function startUsage() {
  $("credit-edit").addEventListener("click", () => {
    form.reset();
    form.elements.credit.value = usage.credit;
    $("e-credit").textContent = "";
    form.elements.credit.removeAttribute("aria-invalid");
    dialog.showModal();
  });
  $("credit-cancel").addEventListener("click", () => dialog.close());
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const { credit, restart } = form.elements;
    try {
      usage = await api("/usage/credit", {
        method: "PUT",
        body: { credit: credit.value, restart: restart.checked },
      });
    } catch (error) {
      $("e-credit").textContent = error.message;
      credit.setAttribute("aria-invalid", "true");
      credit.focus();
      return;
    }
    render();
    dialog.close();
  });
  refreshUsage();
}
