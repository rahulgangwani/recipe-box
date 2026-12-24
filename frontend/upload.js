import { api } from "./api.js";
import { refreshUsage } from "./usage.js";

const $ = (id) => document.getElementById(id);
const chooser = $("upload-form");
const review = $("review-form");
const done = $("upload-done");
const field = review.elements;

const MACROS = [
  { name: "calories", label: "Calories", unit: "kcal" },
  { name: "fat_g", label: "Fat", unit: "g" },
  { name: "protein_g", label: "Protein", unit: "g" },
  { name: "carbs_g", label: "Carbs", unit: "g" },
  { name: "fiber_g", label: "Fiber", unit: "g" },
];
const SIMPLE_FIELDS = [
  "name", "description", "servings", "prep_minutes", "cook_minutes", "total_minutes",
  "difficulty", "source_url", "notes",
];
const REVIEW_HINTS = {
  pdf: "Check this against your PDF before saving.",
  link: "Check this against the web page before saving.",
  text: "Check this against the text you pasted before saving.",
  photo: "The AI worked this out from a photo, so the ingredients and amounts are its best guess. Correct anything that's wrong.",
};

let source = null;
let picture = null; // A Blob, or null for no picture.
let estimated = new Set();
let automatic = new Set(); // Categories that follow the numbers until the user changes them.
let automaticTimer = null;
let latestAutomatic = 0;

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function show(section) {
  for (const node of [chooser, review, done]) node.hidden = node !== section;
}

function clearErrors(form) {
  for (const node of form.querySelectorAll(".error")) node.textContent = "";
  for (const input of form.querySelectorAll("[aria-invalid]")) input.removeAttribute("aria-invalid");
}

function showError(form, prefix, error) {
  const slot = error.field && $(`${prefix}-${error.field}`);
  (slot || $(`${prefix}-form`)).textContent = error.message;
  const input = error.field && form.elements[error.field];
  if (input instanceof HTMLElement) {
    input.setAttribute("aria-invalid", "true");
    input.focus();
  } else {
    (slot || $(`${prefix}-form`)).scrollIntoView({ block: "center" });
  }
}

/* ---------- Step 1: choose a source ---------- */

function selectSource(value) {
  chooser.elements.source.value = value;
  for (const panel of chooser.querySelectorAll("[data-source]")) {
    panel.hidden = panel.dataset.source !== value;
  }
  clearErrors(chooser);
}

async function readRecipe(event) {
  event.preventDefault();
  clearErrors(chooser);
  const chosen = chooser.elements.source.value;
  const body = new FormData();
  body.set("source", chosen);
  if (chosen === "link") body.set("url", chooser.elements.url.value);
  if (chosen === "text") body.set("text", chooser.elements.text.value);
  const file = { pdf: $("u-pdf"), photo: $("u-photo") }[chosen]?.files[0];
  if (file) body.set("file", file);

  const fieldset = $("upload-fields");
  fieldset.disabled = true;
  $("upload-status").hidden = false;
  try {
    const result = await api("/recipes/read", { method: "POST", body });
    await startReview(result);
  } catch (error) {
    fieldset.disabled = false;
    if (error.data?.suggest === "text") {
      selectSource("text");
      $("eu-form").textContent = error.message;
      chooser.elements.text.focus();
    } else {
      showError(chooser, "eu", error.field === "file" ? Object.assign(error, { field: chosen }) : error);
    }
  } finally {
    fieldset.disabled = false;
    $("upload-status").hidden = true;
    refreshUsage(); // Failed readings can cost money too.
  }
}

/* ---------- Step 2: review ---------- */

function setPicture(blob) {
  picture = blob;
  const image = $("review-picture");
  if (image.src) URL.revokeObjectURL(image.src);
  image.hidden = !blob;
  if (blob) image.src = URL.createObjectURL(blob);
  else image.removeAttribute("src");
  $("remove-picture").hidden = !blob;
  $("picture-label").textContent = blob ? "Change picture" : "Add a picture";
}

function removeButton(row, label, list) {
  const button = element("button", { type: "button", className: "remove", textContent: "Remove" });
  button.setAttribute("aria-label", `Remove ${label}`);
  button.addEventListener("click", () => {
    const next = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    (next?.querySelector("input, textarea") || list.nextElementSibling).focus();
  });
  return button;
}

function labelled(label, input) {
  return element("label", {}, element("span", { textContent: label }), input);
}

function addIngredient(item = {}) {
  const row = element("li", { className: "ingredient-row" });
  const input = (name, props) => {
    const node = element("input", { type: "text", autocomplete: "off", ...props, value: item[name] ?? "" });
    node.dataset.key = name;
    return node;
  };
  row.append(
    labelled("Amount", input("quantity", { type: "number", min: "0", step: "any", inputMode: "decimal" })),
    labelled("Unit", input("unit", { maxLength: 40 })),
    labelled("Ingredient", input("name", { maxLength: 200 })),
    labelled("Note", input("note", { maxLength: 300 })),
    removeButton(row, item.name || "ingredient", $("review-ingredients")),
  );
  $("review-ingredients").append(row);
  return row;
}

function addStep(text = "") {
  const row = element("li", { className: "step-row" });
  const box = element("textarea", { rows: 3, value: text, maxLength: 5000 });
  box.setAttribute("aria-label", "Step");
  row.append(box, removeButton(row, "step", $("review-steps")));
  $("review-steps").append(row);
  return row;
}

function updateTotals() {
  const servings = Number(field.servings.value);
  const parts = MACROS.map(({ name, label, unit }) => {
    const value = Number(field[name].value) * servings;
    return `${label} ${Math.round(value).toLocaleString()} ${unit}`;
  });
  $("macro-total").textContent = servings > 0
    ? `Whole recipe (${servings} ${servings === 1 ? "serving" : "servings"}): ${parts.join(", ")}`
    : "";
  for (const { name } of MACROS) $(`est-${name}`).hidden = !estimated.has(name);
  $("macro-hint").textContent = estimated.size
    ? "Numbers marked “estimated” were worked out by AI from the ingredients. The rest come from the recipe."
    : "";
}

/* Categories */

const categoryBoxes = () => [...$("category-groups").querySelectorAll("input")];

function addCategory(row, name, checked) {
  const box = element("input", { type: "checkbox", value: name, checked });
  box.addEventListener("change", () => automatic.delete(name));
  row.append(element("label", { className: "chip" }, box, element("span", { textContent: name })));
}

function showCategories({ groups, automatic: names }, chosen) {
  automatic = new Set(names);
  $("category-groups").replaceChildren(
    ...groups.map(({ name, categories }, i) => {
      const row = element("div", { className: "chips" });
      for (const category of categories) addCategory(row, category, chosen.includes(category));
      const group = element("fieldset", {}, element("legend", { textContent: name }), row);
      group.hidden = !categories.length;
      if (i === groups.length - 1) row.id = "own-categories";
      return group;
    }),
  );
}

function addOwnCategory() {
  const input = $("new-category");
  const name = input.value.trim().replace(/\s+/g, " ");
  if (!name) return;
  const existing = categoryBoxes().find((box) => box.value.toLowerCase() === name.toLowerCase());
  if (existing) {
    existing.checked = true;
    automatic.delete(existing.value);
  } else {
    addCategory($("own-categories"), name, true);
    $("own-categories").parentElement.hidden = false;
  }
  input.value = "";
  input.focus();
}

function numbersChanged() {
  clearTimeout(automaticTimer);
  automaticTimer = setTimeout(updateAutomatic, 300);
}

async function updateAutomatic() {
  clearTimeout(automaticTimer);
  automaticTimer = null;
  const request = ++latestAutomatic;
  const names = [...MACROS.map(({ name }) => name), "total_minutes"];
  const query = new URLSearchParams(names.map((name) => [name, field[name].value]));
  let fits;
  try {
    fits = await api(`/recipes/automatic-categories?${query}`);
  } catch {
    return; // Only a convenience: the user can still tick them by hand.
  }
  if (request !== latestAutomatic) return;
  for (const box of categoryBoxes()) {
    if (automatic.has(box.value)) box.checked = fits.includes(box.value);
  }
}

function showDuplicates(duplicates) {
  const box = $("duplicate-box");
  box.hidden = !duplicates.length;
  const choices = duplicates.map(({ id, name, added_on }) => ({
    value: String(id),
    text: `Replace “${name}”, added ${added_on}`,
  }));
  if (duplicates.length) choices.push({ value: "keep", text: "Keep both" });
  $("duplicate-choices").replaceChildren(
    ...choices.map(({ value, text }) =>
      element("label", {}, element("input", { type: "radio", name: "on_duplicate", value }), text),
    ),
  );
}

async function startReview({ recipe, image, duplicates, category_options }) {
  source = recipe.source;
  estimated = new Set(recipe.estimated);
  review.reset();
  clearErrors(review);
  $("review-hint").textContent = REVIEW_HINTS[source];
  for (const name of SIMPLE_FIELDS) field[name].value = recipe[name] ?? "";
  for (const { name } of MACROS) field[name].value = recipe.macros[name];
  $("review-ingredients").replaceChildren();
  $("review-steps").replaceChildren();
  recipe.ingredients.forEach(addIngredient);
  recipe.steps.forEach((step) => addStep(step));
  setPicture(image ? await (await fetch(image)).blob() : null);
  clearTimeout(automaticTimer);
  automaticTimer = null;
  latestAutomatic++;
  showCategories(category_options, recipe.categories);
  showDuplicates(duplicates);
  updateTotals();
  show(review);
  $("review-title").focus();
}

function collect() {
  const recipe = { source, macros: {}, estimated: [...estimated] };
  for (const name of SIMPLE_FIELDS) recipe[name] = field[name].value;
  for (const { name } of MACROS) recipe.macros[name] = field[name].value;
  recipe.ingredients = [...$("review-ingredients").children]
    .map((row) =>
      Object.fromEntries([...row.querySelectorAll("input")].map((input) => [input.dataset.key, input.value])),
    )
    .filter((item) => Object.values(item).some((value) => value.trim()));
  recipe.categories = categoryBoxes().filter((box) => box.checked).map((box) => box.value);
  recipe.steps = [...$("review-steps").querySelectorAll("textarea")].map((box) => box.value);
  return recipe;
}

async function saveRecipe(event) {
  event.preventDefault();
  clearErrors(review);
  const broken = [...review.querySelectorAll("input")].find((input) => input.validity.badInput);
  if (broken) {
    $("er-form").textContent = "One of the numbers can't be read. Check the highlighted box.";
    broken.setAttribute("aria-invalid", "true");
    broken.focus();
    return;
  }
  addOwnCategory(); // In case one was typed but not added.
  if (automaticTimer) await updateAutomatic();
  const body = new FormData();
  body.set("recipe", JSON.stringify(collect()));
  if (picture) body.set("image", picture, "picture");
  const decision = review.querySelector("[name=on_duplicate]:checked");
  if (decision) body.set("on_duplicate", decision.value);

  const button = $("save-recipe");
  button.disabled = true;
  try {
    const saved = await api("/recipes", { method: "POST", body });
    $("saved-name").textContent = `Saved ${saved.name}`;
    $("saved-path").textContent = `Recipes/${saved.json_path}`;
    leaveReview(done);
    $("saved-name").focus();
  } catch (error) {
    if (error.data?.duplicates) showDuplicates(error.data.duplicates);
    showError(review, "er", error);
  } finally {
    button.disabled = false;
  }
}

function leaveReview(next) {
  setPicture(null);
  chooser.reset();
  selectSource("pdf");
  show(next);
}

/* ---------- Start-up ---------- */

export function startUpload() {
  for (const { name, label, unit } of MACROS) {
    const tag = element("span", { className: "tag", id: `est-${name}`, textContent: "estimated" });
    const input = element("input", { type: "number", name, id: `r-${name}`, min: "0", step: "any", inputMode: "decimal" });
    input.setAttribute("aria-describedby", `est-${name} er-${name}`);
    input.addEventListener("input", () => {
      estimated.delete(name); // It's the user's number now.
      updateTotals();
      numbersChanged();
    });
    $("macro-fields").append(
      element(
        "div",
        { className: "field" },
        element("label", { htmlFor: input.id, textContent: `${label} (${unit})` }),
        input,
        tag,
        element("p", { className: "error", id: `er-${name}` }),
      ),
    );
  }

  chooser.addEventListener("submit", readRecipe);
  chooser.addEventListener("change", ({ target }) => {
    if (target.name === "source") selectSource(target.value);
  });
  review.addEventListener("submit", saveRecipe);
  // Enter in a one-line box shouldn't save a long form that's still being checked.
  review.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !event.target.matches("input")) return;
    event.preventDefault();
    if (event.target.id === "new-category") addOwnCategory();
  });
  field.servings.addEventListener("input", updateTotals);
  field.total_minutes.addEventListener("input", numbersChanged);
  $("add-category").addEventListener("click", addOwnCategory);
  $("add-ingredient-row").addEventListener("click", () => addIngredient().querySelector("input").focus());
  $("add-step-row").addEventListener("click", () => addStep().querySelector("textarea").focus());
  $("r-picture").addEventListener("change", ({ target }) => {
    if (target.files[0]) setPicture(target.files[0]);
    target.value = "";
  });
  $("remove-picture").addEventListener("click", () => {
    setPicture(null);
    $("r-picture").focus();
  });
  $("discard-recipe").addEventListener("click", () => {
    if (confirm("Discard this recipe? It hasn't been saved.")) leaveReview(chooser);
  });
  $("upload-another").addEventListener("click", () => show(chooser));
  window.addEventListener("beforeunload", (event) => {
    if (!review.hidden) event.preventDefault();
  });
  selectSource("pdf");
}
