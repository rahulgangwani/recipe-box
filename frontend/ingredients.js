import { api, localDate } from "./api.js";
import { addAutocomplete } from "./autocomplete.js";

const $ = (id) => document.getElementById(id);
const table = $("ingredient-table");
const message = $("ingredient-message");
const filters = $("ingredient-filters");
const dialog = $("ingredient-dialog");
const form = $("ingredient-form");
const field = form.elements;
const toast = $("toast");

const LOCATION_LABELS = { fridge: "Fridge", freezer: "Freezer", pantry: "Pantry" };
const GROUPS = [
  { status: "expired", title: "Expired" },
  { status: "soon", title: "Expiring soon" },
  { status: "fresh", title: "Not expired" },
];

// Units written as words, which need a plural: "2 gallons" but "2 lb".
const PLURALS = {
  cup: "cups", pint: "pints", quart: "quarts", gallon: "gallons", can: "cans",
  bottle: "bottles", jar: "jars", bag: "bags", box: "boxes", bunch: "bunches",
};

let items = [];
let foods = [];
let loadedOn = null;

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

/* ---------- List ---------- */

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

function formatDate(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return dateFormat.format(new Date(year, month - 1, day));
}

function describeDaysLeft(days) {
  if (days === 0) return "Expires today";
  if (days === 1) return "Expires tomorrow";
  if (days === -1) return "Expired yesterday";
  return days < 0 ? `Expired ${-days} days ago` : `${days} days left`;
}

function formatAmount({ quantity, unit }) {
  if (quantity === null) return "–";
  return `${quantity} ${(quantity > 1 && PLURALS[unit]) || unit}`.trim();
}

function cell(label, ...children) {
  const node = element("td", {}, ...children);
  node.dataset.label = label;
  return node;
}

function row(item) {
  const edit = element("button", { type: "button", textContent: "Edit" });
  edit.setAttribute("aria-label", `Edit ${item.name}`);
  edit.addEventListener("click", () => openForm(item));
  const remove = element("button", { type: "button", textContent: "Delete" });
  remove.setAttribute("aria-label", `Delete ${item.name}`);
  remove.addEventListener("click", () => deleteItem(item, remove));

  const name = element(
    "th",
    { scope: "row" },
    item.name,
    element("small", { textContent: item.category }),
  );
  return element(
    "tr",
    {},
    name,
    cell("Amount", formatAmount(item)),
    cell("Stored in", LOCATION_LABELS[item.location]),
    cell("Added", formatDate(item.added_on)),
    cell(
      "Expires",
      element("span", {}, `${formatDate(item.expires_on)}${item.estimated ? " (est.)" : ""}`),
      element("small", { className: "days", textContent: describeDaysLeft(item.days_left) }),
    ),
    element("td", { className: "row-actions" }, edit, remove),
  );
}

function render() {
  const search = filters.elements.search.value.trim().toLowerCase();
  const location = filters.elements.location.value;
  const category = filters.elements.category.value;
  const shown = items.filter(
    (item) =>
      item.name.toLowerCase().includes(search) &&
      (!location || item.location === location) &&
      (!category || item.category === category),
  );

  for (const body of [...table.tBodies]) body.remove();
  for (const { status, title } of GROUPS) {
    const group = shown.filter((item) => item.status === status);
    if (!group.length) continue;
    const heading = element("th", {
      colSpan: 6,
      scope: "rowgroup",
      textContent: `${title} (${group.length})`,
    });
    const body = element("tbody", {}, element("tr", { className: "group" }, heading), ...group.map(row));
    body.dataset.status = status;
    table.append(body);
  }

  filters.hidden = !items.length;
  table.hidden = !shown.length;
  message.hidden = shown.length > 0;
  if (!items.length) {
    message.textContent = "No ingredients yet. Add what you have at home to keep track of when it expires.";
  } else if (!shown.length) {
    message.textContent = "No ingredients match these filters.";
  }
}

async function load() {
  items = await api("/ingredients");
  loadedOn = localDate();
  render();
}

function showLoadError(error) {
  const retry = element("button", { type: "button", textContent: "Try again" });
  retry.addEventListener("click", open);
  table.hidden = true;
  filters.hidden = true;
  message.hidden = false;
  message.replaceChildren(element("p", { textContent: error.message }), retry);
}

// After a change has been saved, a failed reload must not look like a failed save.
async function reload() {
  await load().catch(showLoadError);
  document.dispatchEvent(new Event("ingredients-changed"));
}

/* ---------- Messages with Undo ---------- */

let toastTimer;

function showToast(text, undo) {
  // Everything outside an open dialog is unclickable, so show the message inside it.
  (dialog.open ? dialog : document.body).append(toast);
  const button = toast.querySelector("button");
  toast.querySelector("span").textContent = text;
  button.hidden = !undo;
  button.onclick = async () => {
    toast.hidden = true;
    try {
      await undo();
    } catch (error) {
      showToast(error.message);
    }
    await reload();
  };
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (toast.hidden = true), 10000);
}

async function deleteItem(item, button) {
  button.disabled = true;
  try {
    await api(`/ingredients/${item.id}`, { method: "DELETE" });
  } catch (error) {
    button.disabled = false;
    showToast(error.message);
    return;
  }
  await reload();
  $("add-ingredient").focus();
  showToast(`Deleted ${item.name}.`, () => api("/ingredients", { method: "POST", body: item }));
}

/* ---------- Add and edit form ---------- */

let editing = null;
// Fields the user has set by hand, which estimates must not overwrite.
let touched = new Set();
let estimateTimer;
let latestEstimate = 0;

function clearErrors() {
  for (const node of form.querySelectorAll(".error")) node.textContent = "";
  for (const input of form.querySelectorAll("[aria-invalid]")) input.removeAttribute("aria-invalid");
}

function showError(error) {
  const slot = error.field && $(`e-${error.field}`);
  if (!slot) {
    $("e-form").textContent = error.message;
    return;
  }
  slot.textContent = error.message;
  field[error.field].setAttribute("aria-invalid", "true");
  field[error.field].focus();
}

function resetForm(item = null) {
  editing = item;
  touched = new Set();
  clearTimeout(estimateTimer);
  latestEstimate++;
  form.reset();
  clearErrors();
  $("h-name").textContent = "";
  $("h-expires_on").textContent = "Enter a name to get an estimated date.";
  field.added_on.max = localDate();
  field.added_on.value = localDate();
  field.category.value = "Other";
  if (item) {
    for (const name of ["name", "quantity", "unit", "location", "category", "added_on", "expires_on"]) {
      field[name].value = item[name] ?? "";
    }
    touched = new Set(["location", "category"]);
    if (!item.estimated) touched.add("expires_on");
    updateEstimate();
  }
}

function openForm(item = null) {
  resetForm(item);
  $("ingredient-dialog-title").textContent = item ? "Edit ingredient" : "Add ingredient";
  $("save-another").hidden = Boolean(item);
  toast.hidden = true;
  dialog.showModal();
  field.name.focus();
}

/** Open the form for a food another tab wants to add. */
export function addNamedIngredient(name) {
  openForm();
  field.name.value = name.charAt(0).toUpperCase() + name.slice(1);
  updateEstimate();
}

async function updateEstimate() {
  clearTimeout(estimateTimer);
  const request = ++latestEstimate;
  const name = field.name.value.trim();
  if (!name) {
    if (!touched.has("expires_on")) field.expires_on.value = "";
    $("h-name").textContent = "";
    $("h-expires_on").textContent = "Enter a name to get an estimated date.";
    return;
  }
  const query = new URLSearchParams({ name, added_on: field.added_on.value });
  if (touched.has("location")) query.set("location", field.location.value);
  let estimate;
  try {
    estimate = await api(`/ingredients/estimate?${query}`);
  } catch {
    return; // Only a convenience: saving reports any real problem.
  }
  if (request !== latestEstimate) return;

  if (!touched.has("location")) field.location.value = estimate.location;
  if (!touched.has("category")) field.category.value = estimate.category;
  if (!touched.has("expires_on")) {
    field.expires_on.value = estimate.expires_on ?? "";
    $("h-expires_on").textContent = estimate.expires_on
      ? "Estimated date. If the package shows a date, use that instead."
      : "No estimate for this food stored here. Enter the date from the package.";
  } else {
    $("h-expires_on").textContent = "Using the date you entered. Clear it to use an estimate.";
  }
  $("h-name").textContent =
    !editing && estimate.existing_id
      ? "Already on your list. Saving will replace its amount and dates."
      : "";
}

async function save({ another = false } = {}) {
  const buttons = [$("save-another"), form.querySelector("button[type=submit]")];
  if (buttons[0].disabled) return;
  clearErrors();
  if (field.quantity.validity.badInput) {
    showError({ field: "quantity", message: "Enter a number, or leave it blank." });
    return;
  }
  for (const button of buttons) button.disabled = true;
  try {
    await updateEstimate(); // The suggested location may still be catching up with typing.
    const body = {};
    for (const name of ["name", "quantity", "unit", "location", "added_on"]) body[name] = field[name].value;
    // Left out unless set by hand, so the server fills them in.
    for (const name of ["category", "expires_on"]) if (touched.has(name)) body[name] = field[name].value;

    if (editing) {
      const saved = await api(`/ingredients/${editing.id}`, { method: "PUT", body });
      dialog.close();
      showToast(`Saved ${saved.name}.`);
    } else {
      const { ingredient, previous } = await api("/ingredients", { method: "POST", body });
      if (another) {
        resetForm();
        field.name.focus();
      } else {
        dialog.close();
      }
      if (previous) {
        showToast(`Refreshed ${ingredient.name}, which was already on your list.`, () =>
          api(`/ingredients/${previous.id}`, { method: "PUT", body: previous }),
        );
      } else {
        showToast(`Added ${ingredient.name}.`);
      }
    }
    await reload();
  } catch (error) {
    showError(error);
  } finally {
    for (const button of buttons) button.disabled = false;
  }
}

/* ---------- Start-up ---------- */

function fillSelect(select, values, label = (value) => value) {
  for (const value of values) select.add(new Option(label(value), value));
}

async function loadOptions() {
  if (field.unit.options.length) return;
  const { units, locations, categories, ...options } = await api("/ingredients/options");
  foods = options.foods;
  fillSelect(field.unit, units, (unit) => unit || "(none)");
  for (const select of [field.location, filters.elements.location]) {
    fillSelect(select, locations, (location) => LOCATION_LABELS[location]);
  }
  for (const select of [field.category, filters.elements.category]) fillSelect(select, categories);
}

// Runs when the app opens, and again if it was left open into a new day.
async function open() {
  try {
    await loadOptions();
    await load();
  } catch (error) {
    showLoadError(error);
    return;
  }
  $("add-ingredient").disabled = false;
  const warning = $("expired-dialog");
  if (items.some((item) => item.status === "expired") && !dialog.open && !warning.open) {
    warning.returnValue = "";
    warning.showModal();
  }
}

export function startIngredients({ onViewExpired }) {
  $("add-ingredient").disabled = true;
  $("add-ingredient").addEventListener("click", () => openForm());
  $("ingredient-cancel").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => document.body.append(toast));
  addAutocomplete(field.name, $("name-suggestions"), () => [
    ...items.map((item) => ({ text: item.name, note: "On your list" })),
    ...foods.map((text) => ({ text })),
  ]);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    save();
  });
  $("save-another").addEventListener("click", () => save({ another: true }));
  form.addEventListener("input", ({ target }) => {
    if (target.name === "name") {
      clearTimeout(estimateTimer);
      estimateTimer = setTimeout(updateEstimate, 250);
      return;
    }
    if (["location", "category", "expires_on"].includes(target.name)) {
      if (target.value) touched.add(target.name);
      else touched.delete(target.name);
    }
    if (["location", "added_on", "expires_on"].includes(target.name)) {
      clearTimeout(estimateTimer);
      // Date fields report every keystroke, so wait until the user pauses or leaves.
      estimateTimer = setTimeout(updateEstimate, target.type === "date" ? 1000 : 0);
    }
  });
  filters.addEventListener("input", render);
  filters.addEventListener("submit", (event) => event.preventDefault());
  $("expired-dialog").addEventListener("close", ({ target }) => {
    if (target.returnValue !== "view") return;
    filters.reset();
    render();
    onViewExpired();
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && loadedOn && loadedOn !== localDate()) open();
  });
  open();
}
